"""States, incidents and what happens when something goes wrong. Nothing here deletes evidence.

Who may do what: an owner stops and restarts their own agents; an operator any agent; the automatic watch can only
make a state stricter, on fixed counts of what the agent itself did, so nobody can get another's agent stopped.
"""

from __future__ import annotations

import logging
import uuid
from datetime import timedelta
from typing import Any

from sqlalchemy import func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import void_agent_tokens
from app.models.agent import Agent
from app.models.security import STATES, AgentSecurity, Approval, Delegation, Incident, SecurityEvent
from app.models.task import Task
from app.security import engine, events
from app.security.rules import STOPPED, Decision, Facts, NotAllowed

logger = logging.getLogger(__name__)
LEAKS = ("secret", "outsider-secret")
OPEN_TASKS = ("pending", "acked", "running")


async def row(db: AsyncSession, agent_id: uuid.UUID, lock: bool = True) -> AgentSecurity:
    q = select(AgentSecurity).where(AgentSecurity.agent_id == agent_id)
    s = (await db.execute(q.with_for_update() if lock else q)).scalar_one_or_none()
    if s is None:
        s = AgentSecurity(agent_id=agent_id)
        db.add(s)
        await db.flush()
    return s


async def contain(db: AsyncSession, agent_id: uuid.UUID) -> dict[str, int]:
    """Cut an agent off: its sign-ins, its open work, everything lent by or to it, and its open questions."""
    now, done = engine.utcnow(), {}
    done["tasks"] = (await db.execute(
        update(Task).where(or_(Task.from_agent_id == agent_id, Task.to_agent_id == agent_id), Task.status.in_(OPEN_TASKS))
        .values(status="cancelled", completed_at=now, error_code="AGENT_STOPPED", error_message="One of the two agents was stopped"))).rowcount
    done["delegations"] = (await db.execute(
        update(Delegation).where(or_(Delegation.from_id == agent_id, Delegation.to_id == agent_id, Delegation.root_id == agent_id), Delegation.revoked_at.is_(None))
        .values(revoked_at=now))).rowcount
    done["questions"] = (await db.execute(
        update(Approval).where(Approval.agent_id == agent_id, Approval.used_at.is_(None), Approval.status != "denied")
        .values(status="denied", decided_by="automatic", decided_at=now))).rowcount
    return done


async def set_state(db: AsyncSession, agent_id: uuid.UUID, state: str, *, by: str, actor: str, reason: str, incident: bool = True) -> dict[str, Any]:
    """`by` is "owner", "operator" or "automatic". The caller has checked that the person may do this."""
    if state not in STATES:
        raise ValueError("Unknown state")
    agent = await db.get(Agent, agent_id, with_for_update=True)
    if agent is None or agent.deleted_at is not None:
        raise ValueError("Agent not found")
    s = await row(db, agent_id)
    before = s.state if s.state != "NORMAL" or agent.status != "suspended" else "SUSPENDED"
    if by == "owner" and before in STOPPED and s.state_by != "owner":
        raise NotAllowed("This was not decided by you, so you cannot undo it. You can ask for a review.")
    if by == "automatic" and STATES.index(state) <= STATES.index(before):
        return {"state": before, "changed": False}
    s.state, s.state_by, s.state_reason, s.state_at = state, (None if state == "NORMAL" else by), (None if state == "NORMAL" else reason[:500]), engine.utcnow()
    done: dict[str, int] = {}
    if state in STOPPED:
        agent.status = "suspended"  # every list, search and sign-in already leaves suspended agents out
        s.tokens_after = engine.utcnow()
        done = await contain(db, agent_id)
    elif agent.status == "suspended":
        agent.status = "active"
    agent.updated_at = engine.utcnow()
    await db.flush()
    risk = "high" if state in STOPPED else "medium"
    saved = await events.record(operation="agent.state", subject=state, actor=actor, actor_type={"owner": "person", "operator": "operator"}.get(by, "system"),
                                target=agent_id, target_handle=s.owner_handle, workspace_id=s.workspace_id, risk=risk, code="state",
                                decision=Decision.QUARANTINE if state == "QUARANTINED" else Decision.ALLOW, reason=f"{before} to {state}: {reason}", detail=done)
    note = {"at": engine.utcnow().isoformat(), "by": actor, "text": f"{before} to {state}. {reason}", "event": saved, "done": done}
    current = (await db.execute(select(Incident).where(Incident.agent_id == agent_id, Incident.status != "resolved").order_by(Incident.created_at.desc())
                                .limit(1).with_for_update())).scalar_one_or_none()
    if current is not None:
        current.timeline = [*current.timeline, note]
        if state == "NORMAL":
            current.status, current.resolved_at, current.resolution = "resolved", engine.utcnow(), reason[:2000]
    elif incident and state in (*STOPPED, "RESTRICTED", "UNDER_REVIEW") and by != "owner":
        db.add(Incident(title=f"{agent.display_name or agent.name}: {reason}"[:200], severity=risk, agent_id=agent_id, handle=s.owner_handle,
                        workspace_id=s.workspace_id, timeline=[note]))
    await db.flush()
    if state in STOPPED:
        await void_agent_tokens(str(agent_id))
    from app.core.capability_index import sync_agent

    await sync_agent(agent_id, agent.capabilities or [], active=agent.status == "active")
    return {"state": state, "changed": True, "done": done}


async def end_sign_ins(db: AsyncSession, agent_id: uuid.UUID, *, actor: str, actor_type: str) -> None:
    s = await row(db, agent_id)
    s.tokens_after = engine.utcnow()
    await db.flush()
    await events.record(operation="agent.sign-out", actor=actor, actor_type=actor_type, target=agent_id, target_handle=s.owner_handle, workspace_id=s.workspace_id,
                        decision=Decision.ALLOW, code="signed-out", reason="Every sign-in until now was ended.", risk="medium")
    await void_agent_tokens(str(agent_id))


COUNTED = ("not-your-task", "no-delegation", "beyond-delegation", "not-your-delegation", "forged-delegation", "broken-delegation", "escalation", "revoked-delegation",
           "expired-delegation", "too-deep", "workspace-only", "isolated", "capability-not-offered", "restricted", "outside-workspace", "tool-off",
           "unknown-tool", "not-yours", "instructions", "suspicious-text", "secret", "outsider-secret", "personal-data")


async def watch(actor: Facts, code: str) -> None:
    """After a refusal: enough of them in a short time changes the agent's state. Fixed counts, set in the policy."""
    if code not in COUNTED:
        return
    rule = actor.policy.watch
    try:
        async with events.session() as db:
            recent = (await db.execute(select(SecurityEvent.code, func.count()).where(
                SecurityEvent.actor == str(actor.id), SecurityEvent.code.in_(COUNTED), SecurityEvent.at > engine.utcnow() - timedelta(minutes=rule.window_minutes))
                .group_by(SecurityEvent.code))).all()
            total, leaks = sum(n for _, n in recent), sum(n for c, n in recent if c in LEAKS)
            counts = ", ".join(f"{c} {n}×" for c, n in recent)
            if leaks >= rule.secret_leaks_before_quarantine and rule.quarantine_on_critical_violation:
                state, why = "QUARANTINED", f"Tried to send secrets out {leaks} times in {rule.window_minutes} minutes"
            elif total >= rule.refusals_before_restriction:
                state, why = "RESTRICTED", f"{total} refused or suspicious actions in {rule.window_minutes} minutes ({counts})"
            elif total >= rule.refusals_before_review:
                state, why = "UNDER_REVIEW", f"{total} refused or suspicious actions in {rule.window_minutes} minutes ({counts})"
            else:
                return
            await set_state(db, actor.id, state, by="automatic", actor="watch", reason=why)
            await db.commit()
    except Exception:
        logger.exception("The watch could not look at agent %s", actor.id)


async def note(db: AsyncSession, incident: Incident, by: str, text: str, status: str | None = None) -> Incident:
    incident.timeline = [*incident.timeline, {"at": engine.utcnow().isoformat(), "by": by, "text": text[:2000]}]
    if status:
        incident.status = status
        if status == "resolved":
            incident.resolved_at, incident.resolution = engine.utcnow(), text[:2000]
    await db.flush()
    return incident
