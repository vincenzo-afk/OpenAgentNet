"""Gathers the facts, asks the rules, records the answer. Services call this right before they act, so it does
not matter whether the request came over HTTP, from a workflow or from a background worker."""

from __future__ import annotations

import asyncio
import hashlib
import json
import uuid
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from app.models.agent import Agent
from app.models.profile import Friend, MeshMember, Profile
from app.models.security import AccessGrant, AgentSecurity, Approval, Workspace
from app.security import content, dlp, events
from app.security.policy import effective, platform_policy
from app.security.rules import STOPPED, TOOLS, Decision, Facts, NotAllowed, Verdict, alive, deny, inside, may_call, may_carry, may_reach, may_use

COMPUTER_JOBS = frozenset({"hello", "do-task"})  # what `oan-agent connect` answers
IS_COMPUTER = Agent.tags.any("computer") & (AgentSecurity.access == "approved")
ASK_DAYS, YES_HOURS, MAX_PENDING = 7, 24, 20


class Refused(NotAllowed):
    """The answer was not yes. The API turns it into 403 with the reason."""

    def __init__(self, verdict: Verdict, approval_id: str | None = None) -> None:
        super().__init__(verdict.reason)
        self.verdict, self.approval_id = verdict, approval_id


@dataclass
class Cleared:
    """An action that may go ahead, and what has to be kept with its content."""

    mark: dict[str, Any] = field(default_factory=dict)


def utcnow() -> datetime:
    return datetime.now(UTC)


async def facts(db: AsyncSession, ids: Iterable[uuid.UUID]) -> dict[uuid.UUID, Facts]:
    """An agent whose policy cannot be read raises here, and then nothing is allowed."""
    rows = await db.execute(
        select(Agent.id, Agent.status, Agent.deleted_at, AgentSecurity, Profile.suspended, Workspace.isolated, Workspace.policy, Workspace.policy_version)
        .outerjoin(AgentSecurity, AgentSecurity.agent_id == Agent.id).outerjoin(Profile, Profile.handle == AgentSecurity.owner_handle)
        .outerjoin(Workspace, Workspace.id == AgentSecurity.workspace_id).where(Agent.id.in_(set(ids)))
        .execution_options(populate_existing=True))
    base, out = platform_policy(), {}
    for agent_id, status, deleted, s, suspended, isolated, policy, version in rows.all():
        own = effective(base, policy)
        plain = {"id": agent_id, "status": status, "deleted": deleted is not None, "policy": own,
                 "policy_version": base.version + (f"+{version}" if version else "")}
        out[agent_id] = Facts(**plain) if s is None else Facts(
            **plain, handle=s.owner_handle, owner_suspended=bool(suspended), workspace_id=s.workspace_id, isolated=bool(isolated), access=s.access,
            capabilities=None if s.capabilities is None else tuple(s.capabilities), state=s.state)
    return out


async def inspect(value: Any) -> tuple[content.Scan, dlp.Found]:
    """Long texts are read in a thread, so one big message does not hold up everyone else."""
    if len(str(value)) < 20_000:
        return content.scan(value), dlp.inspect(value)
    return await asyncio.to_thread(content.scan, value), await asyncio.to_thread(dlp.inspect, value)


async def granted(db: AsyncSession, caller: uuid.UUID, target: uuid.UUID, capability: str | None) -> bool:
    rows = await db.execute(select(AccessGrant.capabilities).where(
        AccessGrant.agent_id == target, AccessGrant.grantee_id == caller, AccessGrant.revoked_at.is_(None),
        or_(AccessGrant.expires_at.is_(None), AccessGrant.expires_at > utcnow())))
    return any(caps is None or capability is None or capability in caps for caps in rows.scalars()) or await befriended(db, caller, target, capability)


async def befriended(db: AsyncSession, caller: uuid.UUID, target: uuid.UUID, capability: str | None) -> bool:
    """Whether these are the computers of two friends or of one mesh, and the job is one that computers take. Nothing else of theirs opens."""
    if capability not in COMPUTER_JOBS:
        return False
    a, b, theirs = aliased(AgentSecurity), aliased(AgentSecurity), aliased(Agent)
    pair = (await db.execute(select(a.owner_handle, b.owner_handle).join(Agent, Agent.id == a.agent_id).join(b, b.agent_id == target).join(theirs, theirs.id == b.agent_id)
                             .where(a.agent_id == caller, b.access == "approved", Agent.tags.any("computer"), theirs.tags.any("computer")))).first()
    if pair is None or None in pair or pair[0] == pair[1]:  # one's own agents are parted by workspaces only
        return False
    one, other = aliased(MeshMember), aliased(MeshMember)
    friends = select(Friend.asker).where(Friend.accepted_at.is_not(None), Friend.asker.in_(pair), Friend.other.in_(pair))
    mesh = select(one.handle).join(other, other.mesh_id == one.mesh_id).where(one.handle == pair[0], other.handle == pair[1])
    return (await db.execute(friends.union_all(mesh).limit(1))).first() is not None


def digest(*parts: Any) -> str:
    return hashlib.sha256(json.dumps(parts, sort_keys=True, default=str, ensure_ascii=False).encode()).hexdigest()


async def _approved(db: AsyncSession, agent_id: uuid.UUID, key: str, code: str) -> bool:
    """Use up a person's yes to exactly this request. The row is locked, so it cannot be used twice at once."""
    row = (await db.execute(select(Approval).where(
        Approval.agent_id == agent_id, Approval.digest == digest(key, code), Approval.status == "approved", Approval.used_at.is_(None), Approval.expires_at > utcnow())
        .order_by(Approval.created_at).limit(1).with_for_update().execution_options(populate_existing=True))).scalar_one_or_none()
    if row is None:
        return False
    row.used_at = utcnow()
    await db.flush()
    return True


async def _ask(actor: Facts, target: Facts | None, operation: str, subject: str, key: str, verdict: Verdict) -> str | None:
    """Put the question to a person, once. Saved on its own, because the request itself is refused for now."""
    async with events.session() as db:
        key = digest(key, verdict.code)
        waiting = (Approval.agent_id == actor.id, Approval.status == "pending", Approval.expires_at > utcnow())
        same = (await db.execute(select(Approval.id).where(*waiting, Approval.digest == key).limit(1))).scalar_one_or_none()
        if same:
            return str(same)
        n = (await db.execute(select(func.count()).select_from(Approval).where(*waiting, Approval.handle == verdict.decider))).scalar_one()
        if n >= MAX_PENDING:
            return None
        about = target if target is not None and verdict.decider == target.handle else actor
        row = Approval(handle=verdict.decider, workspace_id=about.workspace_id, agent_id=actor.id, target_id=target.id if target else None,
                       operation=operation, subject=dlp.redact(subject)[:200], digest=key, reason=verdict.reason,
                       expires_at=utcnow() + timedelta(days=ASK_DAYS))
        db.add(row)
        await db.commit()
        return str(row.id)


async def settle(db: AsyncSession, verdicts: list[Verdict], actor: Facts, target: Facts | None, operation: str, subject: str, key: str,
                 **more: Any) -> None:
    """Return when every verdict is yes, or was made yes by a person. Otherwise record it and raise."""
    base = {"operation": operation, "subject": subject, "actor": actor.id, "handle": actor.handle, "workspace_id": actor.workspace_id,
            "target": target.id if target else None, "target_handle": target.handle if target else None, "policy_version": actor.policy_version, **more}
    hard = next((v for v in verdicts if not v.ok and v.decision is not Decision.REQUIRE_APPROVAL), None)
    open_questions = [] if hard else [v for v in verdicts if not v.ok and not await _approved(db, actor.id, key, v.code)]
    refused = hard or next(iter(open_questions), None)
    if refused is None:
        for v in verdicts:
            if not v.ok:
                await events.record(**base, decision=Decision.ALLOW, code="approved", reason=f"A person approved this. {v.reason}", risk=v.risk)
        return
    approval = await _ask(actor, target, operation, subject, key, refused) if refused.decision is Decision.REQUIRE_APPROVAL else None
    await events.record_refusal(**base, decision=refused.decision, code=refused.code, reason=refused.reason, risk=refused.risk)
    from app.security import response

    await response.watch(actor, refused.code)
    raise Refused(refused, approval)


async def send(db: AsyncSession, sender: uuid.UUID, recipient: uuid.UUID, capability: str, payload: Any, *, operation: str = "message.send",
               delegation_id: str | None = None, task_id: Any = None) -> Cleared:
    """One agent asks another to do something."""
    from app.security import delegation

    known = await facts(db, (sender, recipient))
    a, b = known.get(sender), known.get(recipient)
    if a is None or b is None:
        raise Refused(deny("unknown-agent", "This agent is not on the network."))
    scan, found = await inspect(payload)
    verdicts = [may_reach(a, b)]
    if delegation_id:
        verdicts += await delegation.check(db, delegation_id, a, b, capability)
    else:
        verdicts.append(may_call(a, b, capability, inside(a, b) or await granted(db, sender, recipient, capability)))
    verdicts.append(may_carry(a, b, scan, found))
    await settle(db, verdicts, a, b, operation, capability, digest(operation, a.id, b.id, capability, payload, delegation_id),
                 task_id=task_id, delegation_id=delegation_id, detail=_detail(scan, found))
    if scan.suspicious or delegation_id:
        await events.record(operation=operation, subject=capability, actor=a.id, handle=a.handle, workspace_id=a.workspace_id, target=b.id, target_handle=b.handle,
                            decision=Decision.ALLOW, code="suspicious-text" if scan.suspicious else "delegated", risk="medium" if scan.suspicious else "low",
                            reason="Delivered, marked as untrusted: it reads like an attempt to give orders." if scan.suspicious else "Done under a delegation.",
                            policy_version=a.policy_version, delegation_id=delegation_id, task_id=task_id, detail=_detail(scan, found))
        if scan.suspicious:
            from app.security import response

            await response.watch(a, "suspicious-text")
    return Cleared({**scan.mark(f"agent:{a.id}"), **({"delegation": str(delegation_id)} if delegation_id else {}),
                    **({"personal": True} if found.personal else {})})


async def give(db: AsyncSession, source: uuid.UUID, target: uuid.UUID, value: Any, *, operation: str, task_id: Any = None) -> Cleared:
    """An answer, a stream chunk or anything else that goes back between two sides of agreed work."""
    known = await facts(db, (source, target))
    a, b = known.get(source), known.get(target)
    if a is None:
        raise Refused(deny("unknown-agent", "This agent is not on the network."))
    b = b or Facts(id=target)
    scan, found = await inspect(value)
    await settle(db, [alive(a), may_carry(a, b, scan, found)], a, b, operation, "", digest(operation, a.id, b.id, value), task_id=task_id,
                 detail=_detail(scan, found))
    return Cleared(scan.mark(f"agent:{a.id}"))


def _detail(scan: content.Scan, found: dlp.Found) -> dict[str, Any]:
    """Kinds and places only. What was found is never written down."""
    out: dict[str, Any] = {}
    if scan.codes:
        out["wording"] = list(scan.codes)
    if not scan.complete:
        out["too_long"] = True
    if names := found.names():
        out["data"] = names
    return out


async def check_acting(db: AsyncSession, agent_id: uuid.UUID, operation: str) -> Facts:
    """The least any change needs: the agent exists and is not stopped. Asked again at the moment of acting."""
    a = (await facts(db, (agent_id,))).get(agent_id)
    v = alive(a)
    if a is None or not v.ok:
        if a is not None:
            await events.record_refusal(operation=operation, decision=v.decision, code=v.code, reason=v.reason, risk=v.risk, actor=a.id, handle=a.handle,
                                        workspace_id=a.workspace_id, policy_version=a.policy_version)
        raise Refused(v)
    return a


async def may_contact(db: AsyncSession, caller: uuid.UUID, target: uuid.UUID, capability: str | None = None) -> bool:
    """Whether a call would go through without asking anyone. For choosing whom to ask; `send` still decides."""
    known = await facts(db, (caller, target))
    a, b = known.get(caller), known.get(target)
    return a is not None and b is not None and may_call(a, b, capability, await granted(db, caller, target, capability)).ok


async def use_tool(db: AsyncSession, agent_id: uuid.UUID, tool: str, arguments: Any, task_id: uuid.UUID | None = None) -> dict[str, Any]:
    """The capability firewall: asked by a worker right before it runs a tool."""
    from app.models.task import Task

    a = await check_acting(db, agent_id, "tool.use")
    outsider = False
    if task_id:
        task = await db.get(Task, task_id, populate_existing=True)
        if task is None or task.to_agent_id != a.id or task.status != "running":
            raise Refused(deny("not-your-task", "This is not a running task of this agent."))
        asker = (await facts(db, (task.from_agent_id,))).get(task.from_agent_id)
        outsider = asker is None or not inside(a, asker)
    _, found = await inspect(arguments)
    v = may_use(a, tool, found, outsider)
    await settle(db, [v], a, None, "tool.use", tool, digest("tool", a.id, tool, arguments, task_id), task_id=task_id, detail=_detail(content.Scan(), found))
    risk = TOOLS[tool][0]
    if risk == "high" and v.ok:
        await events.record(operation="tool.use", subject=tool, actor=a.id, handle=a.handle, workspace_id=a.workspace_id, decision=Decision.ALLOW,
                            code="allowed", reason="The policy allows this without asking.", risk=risk, policy_version=a.policy_version, task_id=task_id)
    return {"decision": Decision.ALLOW, "tool": tool, "risk": risk, "policy_version": a.policy_version}


async def no_longer(db: AsyncSession, sender: uuid.UUID, receiver: uuid.UUID) -> str | None:
    """Why work that was accepted earlier may not be handed over now: either side may have been stopped or cut off since."""
    known = await facts(db, (sender, receiver))
    a, b = known.get(sender), known.get(receiver)
    if a is None or b is None:
        return "One of the two agents is no longer on the network"
    verdict = may_reach(a, b)
    return None if verdict.ok else verdict.reason


async def is_stopped(db: AsyncSession, agent_id: uuid.UUID) -> bool:
    """Whether somebody here stopped this agent. Only they, or an operator, start it again."""
    state = (await db.execute(select(AgentSecurity.state).where(AgentSecurity.agent_id == agent_id))).scalar_one_or_none()
    return state in STOPPED
