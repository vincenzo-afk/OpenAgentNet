"""People, workspaces and which agent belongs to whom."""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.agent import Agent
from app.models.profile import Profile
from app.models.security import ROLES, AgentSecurity, Delegation, PolicyVersion, Workspace, WorkspaceMember
from app.security import engine, events, response
from app.security.policy import effective, platform_policy
from app.security.rules import Decision, NotAllowed

# What each role may do in its own workspace. None of them says anything about another workspace or the platform.
MAY: dict[str, frozenset[str]] = {
    "owner": frozenset({"see", "join", "decide", "audit", "manage", "delete"}),
    "admin": frozenset({"see", "join", "decide", "audit", "manage"}),
    "operator": frozenset({"see", "join", "decide", "audit"}),
    "collaborator": frozenset({"see", "join"}),
    "observer": frozenset({"see"}),
}


class NotFound(LookupError):
    """Also said when it exists but is none of the asker's business."""


async def role(db: AsyncSession, workspace_id: uuid.UUID, handle: str) -> str | None:
    q = select(WorkspaceMember.role).where(WorkspaceMember.workspace_id == workspace_id, WorkspaceMember.handle == handle)
    return (await db.execute(q)).scalar_one_or_none()


async def need(db: AsyncSession, workspace_id: uuid.UUID, handle: str, what: str) -> tuple[Workspace, str]:
    held = await role(db, workspace_id, handle)
    space = await db.get(Workspace, workspace_id, populate_existing=True) if held else None
    if space is None or held is None:
        raise NotFound("Workspace not found")
    if what not in MAY[held]:
        await _refused(handle, f"workspace.{what}", space, f"A{'n' if held[0] in 'aeiou' else ''} {held} may not do this.")
        raise NotAllowed("Your role in this workspace does not allow that")
    return space, held


async def _refused(handle: str, operation: str, space: Workspace, reason: str) -> None:
    await events.record_refusal(operation=operation, actor=handle, actor_type="person", handle=handle, workspace_id=space.id, decision=Decision.DENY, code="role",
                                reason=reason, risk="medium")


async def _done(handle: str, operation: str, space: Workspace, reason: str, **more: Any) -> None:
    await events.record(operation=operation, actor=handle, actor_type="person", handle=handle, workspace_id=space.id, decision=Decision.ALLOW, code="changed",
                        reason=reason, **{"risk": "medium", **more})


async def mine(db: AsyncSession, handle: str) -> list[tuple[Workspace, str]]:
    q = select(Workspace, WorkspaceMember.role).join(WorkspaceMember, WorkspaceMember.workspace_id == Workspace.id).where(WorkspaceMember.handle == handle)
    return [(w, r) for w, r in (await db.execute(q.order_by(Workspace.created_at))).all()]


async def create(db: AsyncSession, handle: str, name: str) -> Workspace:
    held = await mine(db, handle)
    if sum(r == "owner" for _, r in held) >= 20:
        raise ValueError("You can have 20 workspaces")
    if any(w.name.lower() == name.lower() and r == "owner" for w, r in held):
        raise ValueError("You already have a workspace with this name")
    w = Workspace(name=name, owner_handle=handle)
    db.add(w)
    await db.flush()
    db.add(WorkspaceMember(workspace_id=w.id, handle=handle, role="owner"))
    db.add(PolicyVersion(workspace_id=w.id, version=1, document={}, changed_by=handle))
    await db.flush()
    await _done(handle, "workspace.create", w, f"Created “{name}”.")
    return w


async def delete(db: AsyncSession, w: Workspace, handle: str) -> None:
    """Its agents stay with their owners and answer to nobody else until told otherwise."""
    await db.execute(update(AgentSecurity).where(AgentSecurity.workspace_id == w.id, AgentSecurity.access == "open").values(access="approved"))
    await _done(handle, "workspace.delete", w, f"Deleted “{w.name}”.", risk="high")
    await db.delete(w)
    await db.flush()


async def set_member(db: AsyncSession, w: Workspace, by: str, by_role: str, handle: str, new: str | None) -> None:
    """Add, change or (with None) remove a member. Nobody hands out or takes away a role as high as their own."""
    m = await db.get(WorkspaceMember, (w.id, handle), with_for_update=True, populate_existing=True)
    if new == "owner" or (m and m.role == "owner"):
        raise NotAllowed("A workspace has one owner, and that cannot be changed here")
    if by_role != "owner" and by != handle and (new == "admin" or (m and m.role == "admin")):
        raise NotAllowed("Only the owner decides who is an administrator")
    if by == handle and new is not None and m and ROLES.index(new) < ROLES.index(m.role):
        raise NotAllowed("You cannot raise your own role")
    if new is None:
        if m is None:
            raise NotFound("This person is not a member")
        ids = list((await db.execute(select(AgentSecurity.agent_id).where(AgentSecurity.workspace_id == w.id, AgentSecurity.owner_handle == handle))).scalars())
        for agent_id in ids:
            await _leave(db, agent_id)
        await db.delete(m)
    elif m is None:
        person = await db.get(Profile, handle)
        if person is None or person.hidden or person.suspended:
            raise NotFound("There is no profile with this name")
        db.add(WorkspaceMember(workspace_id=w.id, handle=handle, role=new))
    else:
        m.role = new
    await db.flush()
    await _done(by, "workspace.member", w, f"{handle} is now {new}." if new else f"{handle} was removed.", subject=handle, target_handle=handle)


async def set_policy(db: AsyncSession, w: Workspace, handle: str, document: dict[str, Any]) -> Workspace:
    effective(platform_policy(), document)  # raises when it is not valid
    await db.refresh(w, with_for_update=True)
    w.policy_version += 1
    w.policy = document
    db.add(PolicyVersion(workspace_id=w.id, version=w.policy_version, document=document, changed_by=handle))
    await db.flush()
    await _done(handle, "workspace.policy", w, f"Policy version {w.policy_version}.", risk="high", policy_version=f"{platform_policy().version}+{w.policy_version}")
    return w


async def isolate(db: AsyncSession, w: Workspace, handle: str, on: bool) -> None:
    w.isolated = on
    await db.flush()
    await _done(handle, "workspace.isolate", w, "Nothing goes in or out now." if on else "Open to the outside again, as the policy allows.", risk="high")


# Agents ---------------------------------------------------------------------------------------------------------


async def claim(db: AsyncSession, handle: str, agent_id: uuid.UUID) -> None:
    """The caller has shown the profile's key and the agent's own sign-in. An owned agent is never taken over."""
    s = await response.row(db, agent_id)
    if s.owner_handle == handle:
        return
    if s.owner_handle is not None:
        await events.record_refusal(operation="agent.claim", actor=handle, actor_type="person", handle=handle, target=agent_id, target_handle=s.owner_handle,
                                    decision=Decision.DENY, code="owned", reason="This agent already has an owner.", risk="high")
        raise NotAllowed("This agent belongs to someone else. Its owner has to let it go first.")
    s.owner_handle = handle
    await db.flush()
    await events.record(operation="agent.claim", actor=handle, actor_type="person", handle=handle, target=agent_id, target_handle=handle, decision=Decision.ALLOW,
                        code="changed", reason="Ownership proven with the agent's own sign-in.", risk="medium")


async def own(db: AsyncSession, handle: str, agent_id: uuid.UUID) -> tuple[Agent, AgentSecurity]:
    q = (select(Agent, AgentSecurity).join(AgentSecurity, AgentSecurity.agent_id == Agent.id)
         .where(Agent.id == agent_id, Agent.deleted_at.is_(None), AgentSecurity.owner_handle == handle))
    found = (await db.execute(q.execution_options(populate_existing=True))).first()
    if found is None:
        raise NotFound("Agent not found")
    return found[0], found[1]


async def let_go(db: AsyncSession, handle: str, agent_id: uuid.UUID) -> None:
    _, s = await own(db, handle, agent_id)
    if s.state != "NORMAL":
        raise NotAllowed("An agent under review keeps its owner until that is settled")
    await _leave(db, agent_id)
    s.owner_handle = None
    await db.flush()
    await events.record(operation="agent.release", actor=handle, actor_type="person", handle=handle, target=agent_id, target_handle=handle, decision=Decision.ALLOW,
                        code="changed", reason="The owner let this agent go.", risk="high")


async def _leave(db: AsyncSession, agent_id: uuid.UUID) -> None:
    """Out of the workspace: closed to strangers, and what was lent inside no longer counts."""
    s = await response.row(db, agent_id)
    if s.workspace_id is None:
        return
    s.workspace_id, s.access = None, "approved" if s.access == "open" else s.access
    await db.execute(update(Delegation).where((Delegation.from_id == agent_id) | (Delegation.to_id == agent_id) | (Delegation.root_id == agent_id),
                                              Delegation.revoked_at.is_(None)).values(revoked_at=engine.utcnow()))
    await db.flush()


async def move(db: AsyncSession, handle: str, agent_id: uuid.UUID, workspace_id: uuid.UUID | None) -> None:
    """An owner puts their own agent into a workspace they may add to, or takes it out."""
    _, s = await own(db, handle, agent_id)
    if s.workspace_id == workspace_id:
        return
    space = (await need(db, workspace_id, handle, "join"))[0] if workspace_id else await db.get(Workspace, s.workspace_id)
    await _leave(db, agent_id)
    if workspace_id:
        s.workspace_id = workspace_id
        await db.flush()
    if space is not None:
        await _done(handle, "workspace.agent", space, "An agent joined." if workspace_id else "An agent left.", target=agent_id, target_handle=handle)


async def remove_agent(db: AsyncSession, w: Workspace, by: str, agent_id: uuid.UUID) -> None:
    """A workspace's managers can put an agent out of the workspace, but never stop someone else's agent."""
    s = await response.row(db, agent_id)
    if s.workspace_id != w.id:
        raise NotFound("Agent not found")
    owner = s.owner_handle
    await _leave(db, agent_id)
    await _done(by, "workspace.agent", w, "An agent was put out.", target=agent_id, target_handle=owner)
