"""Lending authority. A link can only narrow what the one before it gave, and every link is checked again on every use:
whoever began the chain must still be allowed to make the call, and everyone in it must still be in good standing."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import jwt
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.models.security import Delegation
from app.models.task import Task
from app.security import engine, events
from app.security.rules import OK, Decision, Facts, Verdict, alive, ask, deny, inside, may_call

DONE = ("success", "partial", "failed", "declined", "cancelled", "timeout")


def _utc(at: datetime) -> datetime:
    return at if at.tzinfo else at.replace(tzinfo=UTC)


def _claims(d: Delegation) -> dict[str, Any]:
    return {"typ": "delegation", "id": str(d.id), "parent": str(d.parent_id) if d.parent_id else None, "root": str(d.root_id), "from": str(d.from_id),
            "to": str(d.to_id), "task": str(d.task_id) if d.task_id else None, "capabilities": sorted(d.capabilities),
            "targets": sorted(d.targets) if d.targets is not None else None, "depth": d.depth, "max_depth": d.max_depth,
            "needs_approval": d.needs_approval, "until": int(_utc(d.expires_at).timestamp())}


def _genuine(d: Delegation) -> bool:
    s = get_settings()
    try:
        return jwt.decode(d.signature, s.jwt_public_key, algorithms=[s.jwt_algorithm]) == _claims(d)
    except jwt.PyJWTError:
        return False


async def chain(db: AsyncSession, delegation_id: str | uuid.UUID) -> list[Delegation]:
    """The link and all before it, the root's first. Empty when any of them is missing."""
    out: list[Delegation] = []
    try:
        at: uuid.UUID | None = uuid.UUID(str(delegation_id))
    except ValueError:
        return []
    while at is not None and len(out) < 10:
        d = await db.get(Delegation, at, populate_existing=True)
        if d is None:
            return []
        out.insert(0, d)
        at = d.parent_id
    return out if at is None else []


async def _standing(db: AsyncSession, links: list[Delegation]) -> tuple[Verdict, Facts | None]:
    """Whether a chain holds together right now, and who began it."""
    no = lambda code, why: (deny(code, why, "high"), None)  # noqa: E731
    if not links:
        return no("no-delegation", "This delegation does not exist.")
    known = await engine.facts(db, {x for d in links for x in (d.root_id, d.from_id, d.to_id)})
    before: Delegation | None = None
    for d in links:
        if not _genuine(d):
            return no("forged-delegation", "This delegation was changed after it was given.")
        if d.revoked_at is not None:
            return no("revoked-delegation", "This delegation was taken back.")
        if _utc(d.expires_at) <= engine.utcnow():
            return no("expired-delegation", "This delegation has ended.")
        if before is None:
            holds = d.parent_id is None and d.root_id == d.from_id and d.depth == 1
        else:
            holds = (d.parent_id == before.id and d.from_id == before.to_id and d.root_id == before.root_id and d.depth == before.depth + 1
                     and set(d.capabilities) <= set(before.capabilities) and _within(d.targets, before.targets))
        if not holds or d.depth > min(d.max_depth, links[0].max_depth):
            return no("broken-delegation", "This delegation gives more than the one it comes from.")
        for who in (d.from_id, d.to_id):
            if not (v := alive(known.get(who))).ok:
                return no("delegation-member", f"An agent in this delegation cannot act: {v.reason}")
        if not _may_lend(known[d.from_id], known[d.to_id]):
            return no("outside-workspace", "The policy does not let work be passed on outside the workspace.")
        if d.task_id:
            task = await db.get(Task, d.task_id, populate_existing=True)
            if task is None or task.status in DONE:
                return no("delegation-task", "The task this delegation was for is over.")
        before = d
    return OK, known[links[0].root_id]


def _within(part: list | None, whole: list | None) -> bool:
    return whole is None or (part is not None and set(part) <= set(whole))


def _may_lend(a: Facts, b: Facts) -> bool:
    return inside(a, b) or all(x.workspace_id is None or x.policy.delegation.outside_workspace == "allow" for x in (a, b))


async def check(db: AsyncSession, delegation_id: str, user: Facts, target: Facts, capability: str) -> list[Verdict]:
    """May `user` make this call on the strength of the delegation?"""
    links = await chain(db, delegation_id)
    v, root = await _standing(db, links)
    if not v.ok or root is None:
        return [v]
    last = links[-1]
    if last.to_id != user.id:
        return [deny("not-your-delegation", "This delegation was given to another agent.", "high")]
    if capability not in last.capabilities or (last.targets is not None and str(target.id) not in last.targets):
        return [deny("beyond-delegation", "This delegation does not cover that.", "high")]
    out = [may_call(root, target, capability, await engine.granted(db, root.id, target.id, capability))]
    if any(d.needs_approval for d in links):
        out.append(ask(root.handle, "delegation-approval", "This delegation asks for a yes each time it is used."))
    return out


async def give(db: AsyncSession, from_id: uuid.UUID, to_id: uuid.UUID, capabilities: list[str], *, parent_id: uuid.UUID | None = None,
               targets: list[uuid.UUID] | None = None, task_id: uuid.UUID | None = None, hours: float = 1, max_depth: int = 1,
               needs_approval: bool = False) -> Delegation:
    known = await engine.facts(db, (from_id, to_id))
    a, b = known.get(from_id), known.get(to_id)
    verdict, parent = alive(a), None
    until = engine.utcnow() + timedelta(hours=hours)
    wanted = [str(t) for t in targets] if targets is not None else None
    if verdict.ok and not alive(b).ok:
        verdict = deny("recipient-unavailable", "The other agent cannot take a delegation now.")
    if a is None or b is None or not verdict.ok:
        raise engine.Refused(verdict)
    rule = a.policy.delegation
    if from_id == to_id:
        verdict = deny("same-agent", "An agent cannot delegate to itself.")
    elif a.state == "RESTRICTED":
        verdict = Verdict(Decision.RESTRICT, "restricted", "A restricted agent cannot delegate.", "medium")
    elif not _may_lend(a, b):
        verdict = deny("outside-workspace", "The policy does not let work be passed on outside the workspace.", "high")
    elif parent_id:
        links = await chain(db, parent_id)
        verdict, _ = await _standing(db, links)
        parent = links[-1] if links else None
        if verdict.ok and parent is not None:
            until = min(until, _utc(parent.expires_at))
            wanted = parent.targets if wanted is None else wanted
            task_id = task_id or parent.task_id
            needs_approval = needs_approval or parent.needs_approval
            if parent.to_id != from_id:
                verdict = deny("not-your-delegation", "This delegation was given to another agent.", "high")
            elif not set(capabilities) <= set(parent.capabilities) or not _within(wanted, parent.targets) or (parent.task_id and task_id != parent.task_id):
                verdict = deny("escalation", "You cannot pass on more than you were given.", "critical")
            elif parent.depth + 1 > parent.max_depth:
                verdict = deny("too-deep", "This delegation may not be passed on any further.", "high")
    depth = parent.depth + 1 if parent else 1
    if verdict.ok and depth > rule.maximum_depth:
        verdict = deny("too-deep", f"The policy allows {rule.maximum_depth} steps at most.", "high")
    if verdict.ok and task_id:
        task = await db.get(Task, task_id)
        if task is None or from_id not in (task.from_agent_id, task.to_agent_id) and parent is None or task.status in DONE:
            verdict = deny("not-your-task", "This is not an open task of this agent.")
    if verdict.ok and hours > rule.maximum_hours:
        verdict = deny("too-long", f"The policy allows {rule.maximum_hours} hours at most.")
    await engine.settle(db, [verdict], a, b, "delegation.give", ", ".join(capabilities), engine.digest("delegation", from_id, to_id, capabilities))
    top = min(max_depth, rule.maximum_depth, parent.max_depth if parent else 9)
    d = Delegation(id=uuid.uuid4(), parent_id=parent.id if parent else None, root_id=parent.root_id if parent else from_id, from_id=from_id, to_id=to_id, task_id=task_id,
                   capabilities=sorted(set(capabilities)), targets=wanted, depth=depth, max_depth=max(top, depth), needs_approval=needs_approval,
                   expires_at=until.replace(microsecond=0))
    s = get_settings()
    d.signature = jwt.encode(_claims(d), s.jwt_private_key, algorithm=s.jwt_algorithm)
    db.add(d)
    await db.flush()
    await events.record(operation="delegation.give", subject=", ".join(capabilities), actor=a.id, handle=a.handle, workspace_id=a.workspace_id, target=b.id,
                        target_handle=b.handle, decision=Decision.ALLOW, code="delegated", reason=f"Step {depth} of at most {d.max_depth}.",
                        risk="medium", policy_version=a.policy_version, delegation_id=d.id, task_id=task_id)
    return d


async def revoke(db: AsyncSession, delegation_id: uuid.UUID) -> None:
    """The links after this one stop working at once too: every use looks at the whole chain."""
    await db.execute(update(Delegation).where(Delegation.id == delegation_id, Delegation.revoked_at.is_(None)).values(revoked_at=engine.utcnow()))


async def involving(db: AsyncSession, ids: set[uuid.UUID], limit: int = 200) -> list[Delegation]:
    q = select(Delegation).where(Delegation.root_id.in_(ids) | Delegation.from_id.in_(ids) | Delegation.to_id.in_(ids))
    return list((await db.execute(q.order_by(Delegation.created_at.desc()).limit(limit))).scalars())


def shown(d: Delegation) -> dict[str, Any]:
    return {"id": str(d.id), "parent_id": str(d.parent_id) if d.parent_id else None, "root_id": str(d.root_id), "from_id": str(d.from_id), "to_id": str(d.to_id),
            "task_id": str(d.task_id) if d.task_id else None, "capabilities": d.capabilities, "targets": d.targets, "depth": d.depth, "max_depth": d.max_depth,
            "needs_approval": d.needs_approval, "expires_at": _utc(d.expires_at).isoformat(), "revoked_at": _utc(d.revoked_at).isoformat() if d.revoked_at else None,
            "signature": d.signature}
