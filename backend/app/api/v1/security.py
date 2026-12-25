"""Security for the people who own agents, for the agents themselves, and for operators.

People sign in with their profile key, agents with their token. An agent can ask, but never answer its own question.
"""

from __future__ import annotations

import csv
import io
import json
import smtplib
import uuid
from datetime import UTC, datetime, timedelta
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.profiles import Me
from app.core.dependencies import get_current_subject, get_db_session, require_scope
from app.core.identifiers import parse_agent_id
from app.intel.accounts import EmailUnavailable
from app.models.agent import Agent, ApiKey
from app.models.memory import MemoryObject
from app.models.profile import Profile
from app.models.security import (
    AccessGrant,
    AgentSecurity,
    Approval,
    Delegation,
    Incident,
    MemoryVersion,
    PolicyVersion,
    SecurityAlert,
    SecurityChain,
    SecurityEvent,
    Workspace,
    WorkspaceMember,
)
from app.security import alerts, content, delegation, dlp, engine, events, response, workspaces
from app.security import memory as memories
from app.security.policy import effective, platform_policy
from app.security.rules import STOPPED, TOOLS, Decision

router = APIRouter(prefix="/security", tags=["security"])
open_router = APIRouter(prefix="/security", tags=["security"])  # needs no database, so the local preview has it too
Db = Annotated[AsyncSession, Depends(get_db_session, scope="function")]
Operator = Annotated[dict, Depends(require_scope("admin"))]
Handle = Annotated[str, Field(min_length=1, max_length=60)]
Capability = Annotated[str, Field(min_length=1, max_length=120)]


class Body(BaseModel):
    model_config = ConfigDict(extra="forbid")


def _agent(payload: Annotated[dict, Depends(get_current_subject)]) -> uuid.UUID:
    agent_id = parse_agent_id(payload.get("agent_id"))
    if agent_id is None:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Sign in as an agent")
    return agent_id


AsAgent = Annotated[uuid.UUID, Depends(_agent)]


def answer(_: Request, exc: Exception) -> Response:
    """Refusals become a plain answer with the reason; what is none of the asker's business does not exist."""
    out: dict[str, Any] = {"detail": str(exc)}
    code = 403
    if isinstance(exc, engine.Refused):
        out |= {"decision": exc.verdict.decision, "code": exc.verdict.code, **({"approval_id": exc.approval_id} if exc.approval_id else {})}
    elif isinstance(exc, workspaces.NotFound):
        code = 404
    return Response(json.dumps(out), code, media_type="application/json")


def _iso(at: datetime | None) -> str | None:
    return None if at is None else (at if at.tzinfo else at.replace(tzinfo=UTC)).isoformat()


# Open to everyone ------------------------------------------------------------------------------------------------


class Text(Body):
    text: str = Field(max_length=200_000)


@open_router.post("/check")
def check(body: Text) -> dict[str, Any]:
    """What the two content checks say about a text. Nothing is stored, and the text does not go anywhere."""
    scan, found = content.scan(body.text), dlp.inspect(body.text)
    return {"suspicious": scan.suspicious, "wording": list(scan.codes), "secrets": sorted({k for k, _ in found.secrets}),
            "personal": sorted({k for k, _ in found.personal}), "complete": scan.complete and found.complete and found.personal_complete}


@open_router.get("/policy")
def policy() -> dict[str, Any]:
    """The platform's rules, which no workspace can loosen, and how tools are classed."""
    p = platform_policy()
    return {"version": p.version, "policy": p.model_dump(), "tools": {k: {"risk": r, "rule": rule} for k, (r, rule) in TOOLS.items()},
            "roles": {k: sorted(v) for k, v in workspaces.MAY.items()}}


# For the person --------------------------------------------------------------------------------------------------


async def _agents(db: AsyncSession, handle: str) -> list[tuple[Agent, AgentSecurity]]:
    q = (select(Agent, AgentSecurity).join(AgentSecurity, AgentSecurity.agent_id == Agent.id)
         .where(AgentSecurity.owner_handle == handle, Agent.deleted_at.is_(None)).order_by(Agent.created_at.desc()))
    return [(a, s) for a, s in (await db.execute(q)).all()]


def _shown(a: Agent, s: AgentSecurity) -> dict[str, Any]:
    return {"agent_id": str(a.id), "name": a.display_name or a.name, "status": a.status, "state": s.state, "state_by": s.state_by, "state_reason": s.state_reason,
            "state_at": _iso(s.state_at), "workspace_id": str(s.workspace_id) if s.workspace_id else None, "access": s.access, "discoverable": s.discoverable,
            "capabilities": s.capabilities, "offers": [c.get("name") for c in a.capabilities or [] if isinstance(c, dict)],
            "last_seen_at": _iso(a.last_seen_at), "signed_out_at": _iso(s.tokens_after)}


async def _visible(db: AsyncSession, handle: str) -> Any:
    """Events a person may read: about them or their agents, and those of workspaces where they may look."""
    spaces = [str(w.id) for w, r in await workspaces.mine(db, handle) if "audit" in workspaces.MAY[r]]
    return or_(SecurityEvent.handle == handle, SecurityEvent.target_handle == handle, SecurityEvent.workspace_id.in_(spaces))


async def _count(db: AsyncSession, model: Any, *where: Any) -> int:
    return (await db.execute(select(func.count()).select_from(model).where(*where))).scalar_one()


@router.get("/overview")
async def overview(me: Me, db: Db) -> dict[str, Any]:
    mine, day = await _agents(db, me["handle"]), engine.utcnow() - timedelta(days=1)
    seen, spaces = await _visible(db, me["handle"]), await workspaces.mine(db, me["handle"])
    keys = (await db.execute(select(ApiKey.agent_id, func.min(ApiKey.created_at)).where(
        ApiKey.agent_id.in_([a.id for a, _ in mine]), ApiKey.is_active.is_(True)).group_by(ApiKey.agent_id))).all()
    old = {str(i) for i, at in keys if (at if at.tzinfo else at.replace(tzinfo=UTC)) < engine.utcnow() - timedelta(days=180)}
    return {
        "agents": len(mine), "connected": sum(bool(a.last_seen_at) and (engine.utcnow() - a.last_seen_at.replace(tzinfo=a.last_seen_at.tzinfo or UTC)).total_seconds() < 300 for a, _ in mine),
        "stopped": sum(s.state in STOPPED for _, s in mine), "watched": sum(s.state in ("UNDER_REVIEW", "RESTRICTED") for _, s in mine),
        "open_to_everyone": sum(s.access == "open" and not s.workspace_id for _, s in mine),
        "refused_today": await _count(db, SecurityEvent, seen, SecurityEvent.at > day, SecurityEvent.decision != Decision.ALLOW),
        "suspicious_today": await _count(db, SecurityEvent, seen, SecurityEvent.at > day, SecurityEvent.code.in_(("suspicious-text", "instructions", "unusual"))),
        "waiting": await _count(db, Approval, await alerts.deciding(db, me["handle"]), Approval.status == "pending", Approval.expires_at > engine.utcnow()),
        "memories_waiting": await _count(db, MemoryObject, MemoryObject.owner_agent_id.in_([a.id for a, _ in mine]), MemoryObject.trust == "pending"),
        "incidents": await _count(db, Incident, await alerts.concerning(db, me["handle"]), Incident.status != "resolved"),
        "workspaces": [{"id": str(w.id), "name": w.name, "role": r, "isolated": w.isolated} for w, r in spaces],
        "old_keys": sorted(old), "policy_version": platform_policy().version,
    }


@router.get("/agents")
async def agents(me: Me, db: Db) -> dict[str, Any]:
    return {"items": [_shown(a, s) for a, s in await _agents(db, me["handle"])]}


@router.get("/agents/{agent_id}")
async def agent(agent_id: uuid.UUID, me: Me, db: Db) -> dict[str, Any]:
    a, s = await workspaces.own(db, me["handle"], agent_id)
    keys = await _count(db, ApiKey, ApiKey.agent_id == a.id, ApiKey.is_active.is_(True))
    grants = (await db.execute(select(AccessGrant).where(AccessGrant.agent_id == a.id, AccessGrant.revoked_at.is_(None)).order_by(AccessGrant.created_at.desc()))).scalars()
    recent = (await db.execute(select(SecurityEvent).where(or_(SecurityEvent.actor == str(a.id), SecurityEvent.target == str(a.id)))
                               .order_by(SecurityEvent.at.desc()).limit(20))).scalars()
    return {**_shown(a, s), "owner": s.owner_handle, "did": a.did, "identity": "The network checked the agent's signature when it joined", "active_keys": keys,
            "grants": [_grant(g) for g in grants], "delegations": [delegation.shown(d) for d in await delegation.involving(db, {a.id}, 50)],
            "events": [_event(e) for e in recent]}


class AgentChange(Body):
    access: Literal["open", "approved", "workspace"] | None = None
    discoverable: bool | None = None
    capabilities: list[Capability] | None = Field(None, max_length=100)
    workspace_id: uuid.UUID | None = None


@router.patch("/agents/{agent_id}")
async def change_agent(agent_id: uuid.UUID, body: AgentChange, me: Me, db: Db) -> dict[str, Any]:
    a, s = await workspaces.own(db, me["handle"], agent_id)
    given = body.model_dump(exclude_unset=True)
    if "workspace_id" in given:
        await workspaces.move(db, me["handle"], agent_id, given.pop("workspace_id"))
    if given.get("access") == "workspace" and s.workspace_id is None:
        raise HTTPException(status.HTTP_409_CONFLICT, "Put the agent into a workspace first")
    for k, v in given.items():
        if v is not None or k == "capabilities":  # no list means everything it offers
            setattr(s, k, v)
    await db.flush()
    if given:
        await events.record(operation="agent.settings", subject=", ".join(given), actor=me["handle"], actor_type="person", handle=me["handle"], target=a.id,
                            target_handle=me["handle"], workspace_id=s.workspace_id, decision=Decision.ALLOW, code="changed",
                            reason="; ".join(f"{k}: {'all' if v is None else v}" for k, v in given.items()), risk="medium")
    return _shown(a, s)


class Reason(Body):
    reason: str = Field(min_length=3, max_length=500)


class StateChange(Reason):
    state: Literal["NORMAL", "RESTRICTED", "QUARANTINED"]


@router.post("/agents/{agent_id}/state")
async def agent_state(agent_id: uuid.UUID, body: StateChange, me: Me, db: Db) -> dict[str, Any]:
    """Stop your own agent, keep it to its workspace, or let it go on."""
    await workspaces.own(db, me["handle"], agent_id)
    return await response.set_state(db, agent_id, body.state, by="owner", actor=me["handle"], reason=body.reason)


@router.post("/agents/{agent_id}/sign-out", status_code=status.HTTP_204_NO_CONTENT)
async def sign_out(agent_id: uuid.UUID, me: Me, db: Db) -> Response:
    await workspaces.own(db, me["handle"], agent_id)
    await response.end_sign_ins(db, agent_id, actor=me["handle"], actor_type="person")
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.delete("/agents/{agent_id}/owner", status_code=status.HTTP_204_NO_CONTENT)
async def let_go(agent_id: uuid.UUID, me: Me, db: Db) -> Response:
    await workspaces.let_go(db, me["handle"], agent_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


def _grant(g: AccessGrant) -> dict[str, Any]:
    return {"id": str(g.id), "agent_id": str(g.agent_id), "grantee_id": str(g.grantee_id), "capabilities": g.capabilities, "granted_by": g.granted_by,
            "expires_at": _iso(g.expires_at), "created_at": _iso(g.created_at)}


class GrantNew(Body):
    grantee_id: uuid.UUID
    capabilities: list[Capability] | None = Field(None, min_length=1, max_length=100)
    days: int | None = Field(None, ge=1, le=365)


@router.post("/agents/{agent_id}/grants", status_code=status.HTTP_201_CREATED)
async def grant(agent_id: uuid.UUID, body: GrantNew, me: Me, db: Db) -> dict[str, Any]:
    _, s = await workspaces.own(db, me["handle"], agent_id)
    if await db.get(Agent, body.grantee_id) is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Agent not found")
    g = await _give(db, s, body.grantee_id, me["handle"], body.capabilities, body.days)
    return _grant(g)


async def _give(db: AsyncSession, s: AgentSecurity, grantee: uuid.UUID, handle: str, capabilities: list[str] | None, days: int | None) -> AccessGrant:
    g = AccessGrant(agent_id=s.agent_id, grantee_id=grantee, capabilities=capabilities, granted_by=handle,
                    expires_at=engine.utcnow() + timedelta(days=days) if days else None)
    db.add(g)
    await db.flush()
    await events.record(operation="access.grant", subject=", ".join(capabilities or ["everything it offers"]), actor=handle, actor_type="person", handle=handle,
                        target=s.agent_id, target_handle=s.owner_handle, workspace_id=s.workspace_id, decision=Decision.ALLOW, code="changed",
                        reason=f"Agent {grantee} may call this agent.", risk="medium")
    return g


@router.delete("/agents/{agent_id}/grants/{grant_id}", status_code=status.HTTP_204_NO_CONTENT)
async def end_grant(agent_id: uuid.UUID, grant_id: uuid.UUID, me: Me, db: Db) -> Response:
    _, s = await workspaces.own(db, me["handle"], agent_id)
    g = await db.get(AccessGrant, grant_id)
    if g is None or g.agent_id != agent_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Not found")
    g.revoked_at = engine.utcnow()
    await db.flush()
    await events.record(operation="access.revoke", actor=me["handle"], actor_type="person", handle=me["handle"], target=agent_id, target_handle=me["handle"],
                        workspace_id=s.workspace_id, decision=Decision.ALLOW, code="changed", reason=f"Agent {g.grantee_id} may no longer call this agent.", risk="medium")
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/delegations")
async def delegations(me: Me, db: Db) -> dict[str, Any]:
    ids = {a.id for a, _ in await _agents(db, me["handle"])}
    return {"items": [delegation.shown(d) for d in await delegation.involving(db, ids)] if ids else []}


@router.delete("/delegations/{delegation_id}", status_code=status.HTTP_204_NO_CONTENT)
async def end_delegation(delegation_id: uuid.UUID, me: Me, db: Db) -> Response:
    """Take back what one of your agents lent, or refuse what it was lent. Later links end with it."""
    d = await db.get(Delegation, delegation_id)
    ids = {a.id for a, _ in await _agents(db, me["handle"])}
    if d is None or not ids & {d.root_id, d.from_id, d.to_id}:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Not found")
    await delegation.revoke(db, d.id)
    await events.record(operation="delegation.revoke", actor=me["handle"], actor_type="person", handle=me["handle"], decision=Decision.ALLOW, code="changed",
                        reason="Taken back by the owner.", risk="medium", delegation_id=d.id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


def _question(a: Approval, names: dict[uuid.UUID, str]) -> dict[str, Any]:
    state = "expired" if a.status == "pending" and (a.expires_at if a.expires_at.tzinfo else a.expires_at.replace(tzinfo=UTC)) <= engine.utcnow() else a.status
    return {"id": str(a.id), "agent_id": str(a.agent_id), "agent": names.get(a.agent_id), "target_id": str(a.target_id) if a.target_id else None,
            "target": names.get(a.target_id) if a.target_id else None, "operation": a.operation, "subject": a.subject, "reason": a.reason, "status": state,
            "decided_by": a.decided_by, "used": a.used_at is not None, "created_at": _iso(a.created_at), "expires_at": _iso(a.expires_at)}


async def _names(db: AsyncSession, ids: set[uuid.UUID]) -> dict[uuid.UUID, str]:
    return {i: d or n for i, n, d in (await db.execute(select(Agent.id, Agent.name, Agent.display_name).where(Agent.id.in_(ids)))).all()}


@router.get("/approvals")
async def approvals(me: Me, db: Db, waiting: bool = True) -> dict[str, Any]:
    where = [await alerts.deciding(db, me["handle"])]
    if waiting:
        where += [Approval.status == "pending", Approval.expires_at > engine.utcnow()]
    rows = (await db.execute(select(Approval).where(*where).order_by(Approval.created_at.desc()).limit(100))).scalars().all()
    names = await _names(db, {x for r in rows for x in (r.agent_id, r.target_id) if x})
    return {"items": [_question(r, names) for r in rows]}


class Answer(Body):
    approve: bool
    always: bool = False  # also let this agent call the other one from now on


@router.post("/approvals/{approval_id}")
async def decide(approval_id: uuid.UUID, body: Answer, me: Me, db: Db) -> dict[str, Any]:
    row = (await db.execute(select(Approval).where(Approval.id == approval_id, await alerts.deciding(db, me["handle"])).with_for_update())).scalar_one_or_none()
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Not found")
    if row.status != "pending" or (row.expires_at if row.expires_at.tzinfo else row.expires_at.replace(tzinfo=UTC)) <= engine.utcnow():
        raise HTTPException(status.HTTP_409_CONFLICT, "This was decided already, or waited too long")
    if body.always:
        if not body.approve or row.target_id is None:
            raise HTTPException(status.HTTP_409_CONFLICT, "Only a request to call an agent can be allowed for good")
        _, s = await workspaces.own(db, me["handle"], row.target_id)  # lasting access is the owner's to give, not a workspace operator's
        await _give(db, s, row.agent_id, me["handle"], [row.subject] if row.subject else None, None)
    row.status, row.decided_by, row.decided_at = "approved" if body.approve else "denied", me["handle"], engine.utcnow()
    row.expires_at = engine.utcnow() + timedelta(hours=engine.YES_HOURS)
    await db.flush()
    await events.record(operation="approval.decide", subject=row.subject, actor=me["handle"], actor_type="person", handle=me["handle"], target=row.agent_id,
                        target_handle=row.handle, workspace_id=row.workspace_id, decision=Decision.ALLOW if body.approve else Decision.DENY,
                        code="approved" if body.approve else "denied", reason=row.reason, risk="medium")
    return _question(row, await _names(db, {row.agent_id, *([row.target_id] if row.target_id else [])}))


# Memory ----------------------------------------------------------------------------------------------------------


async def _memory(db: AsyncSession, handle: str, memory_id: uuid.UUID) -> MemoryObject:
    q = (select(MemoryObject).join(AgentSecurity, AgentSecurity.agent_id == MemoryObject.owner_agent_id)
         .where(MemoryObject.id == memory_id, AgentSecurity.owner_handle == handle).with_for_update(of=MemoryObject))
    m = (await db.execute(q)).scalar_one_or_none()
    if m is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Not found")
    return m


def _remembered(m: MemoryObject) -> dict[str, Any]:
    return {"id": str(m.id), "agent_id": str(m.owner_agent_id), "namespace": m.namespace, "key": m.key, "data": m.data, "origin": m.origin, "trust": m.trust,
            "source_agent_id": str(m.source_agent_id) if m.source_agent_id else None, "verified_by": m.verified_by, "version": m.version, "updated_at": _iso(m.updated_at)}


@router.get("/memories")
async def memory_list(me: Me, db: Db, trust: Literal["own", "unverified", "pending", "verified", "rejected"] = "pending") -> dict[str, Any]:
    q = (select(MemoryObject).join(AgentSecurity, AgentSecurity.agent_id == MemoryObject.owner_agent_id)
         .where(AgentSecurity.owner_handle == me["handle"], MemoryObject.trust == trust).order_by(MemoryObject.updated_at.desc()).limit(100))
    return {"items": [_remembered(m) for m in (await db.execute(q)).scalars()]}


@router.get("/memories/{memory_id}")
async def memory_history(memory_id: uuid.UUID, me: Me, db: Db) -> dict[str, Any]:
    m = await _memory(db, me["handle"], memory_id)
    old = (await db.execute(select(MemoryVersion).where(MemoryVersion.memory_id == m.id).order_by(MemoryVersion.version.desc()).limit(100))).scalars()
    return {**_remembered(m), "versions": [{"version": v.version, "data": v.data, "origin": v.origin, "trust": v.trust, "created_at": _iso(v.created_at),
                                            "source_agent_id": str(v.source_agent_id) if v.source_agent_id else None} for v in old]}


class Judgement(Body):
    good: bool | None = None
    version: int | None = Field(None, ge=1)  # go back to this one


@router.post("/memories/{memory_id}")
async def memory_judge(memory_id: uuid.UUID, body: Judgement, me: Me, db: Db) -> dict[str, Any]:
    if (body.good is None) == (body.version is None):
        raise HTTPException(422, "Say either whether it is good, or which version to go back to")
    m = await _memory(db, me["handle"], memory_id)
    if body.good is not None:
        await memories.judge(db, m, me["handle"], body.good)
    else:
        try:
            await memories.back(db, m, me["handle"], body.version or 0)
        except LookupError as exc:
            raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    return _remembered(m)


# Workspaces ------------------------------------------------------------------------------------------------------


class SpaceNew(Body):
    name: str = Field(min_length=2, max_length=60)


@router.get("/workspaces")
async def spaces(me: Me, db: Db) -> dict[str, Any]:
    return {"items": [{"id": str(w.id), "name": w.name, "role": r, "owner": w.owner_handle, "isolated": w.isolated, "policy_version": w.policy_version}
                      for w, r in await workspaces.mine(db, me["handle"])]}


@router.post("/workspaces", status_code=status.HTTP_201_CREATED)
async def space_new(body: SpaceNew, me: Me, db: Db) -> dict[str, Any]:
    try:
        w = await workspaces.create(db, me["handle"], body.name.strip())
    except ValueError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc
    return {"id": str(w.id), "name": w.name, "role": "owner"}


@router.get("/workspaces/{workspace_id}")
async def space(workspace_id: uuid.UUID, me: Me, db: Db) -> dict[str, Any]:
    w, held = await workspaces.need(db, workspace_id, me["handle"], "see")
    people = (await db.execute(select(WorkspaceMember.handle, WorkspaceMember.role, Profile.name).join(Profile, Profile.handle == WorkspaceMember.handle)
                               .where(WorkspaceMember.workspace_id == w.id).order_by(WorkspaceMember.created_at))).all()
    inside = (await db.execute(select(Agent, AgentSecurity).join(AgentSecurity, AgentSecurity.agent_id == Agent.id)
                               .where(AgentSecurity.workspace_id == w.id, Agent.deleted_at.is_(None)))).all()
    return {"id": str(w.id), "name": w.name, "role": held, "may": sorted(workspaces.MAY[held]), "owner": w.owner_handle, "isolated": w.isolated,
            "policy": w.policy, "effective": effective(platform_policy(), w.policy).model_dump(), "policy_version": w.policy_version,
            "members": [{"handle": h, "role": r, "name": n} for h, r, n in people],
            "agents": [{"agent_id": str(a.id), "name": a.display_name or a.name, "owner": s.owner_handle, "state": s.state, "access": s.access} for a, s in inside]}


@router.delete("/workspaces/{workspace_id}", status_code=status.HTTP_204_NO_CONTENT)
async def space_delete(workspace_id: uuid.UUID, me: Me, db: Db) -> Response:
    w, _ = await workspaces.need(db, workspace_id, me["handle"], "delete")
    await workspaces.delete(db, w, me["handle"])
    return Response(status_code=status.HTTP_204_NO_CONTENT)


class Member(Body):
    role: Literal["admin", "operator", "collaborator", "observer"]


@router.put("/workspaces/{workspace_id}/members/{handle}", status_code=status.HTTP_204_NO_CONTENT)
async def member(workspace_id: uuid.UUID, handle: Handle, body: Member, me: Me, db: Db) -> Response:
    w, held = await workspaces.need(db, workspace_id, me["handle"], "manage")
    await workspaces.set_member(db, w, me["handle"], held, handle.lower(), body.role)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.delete("/workspaces/{workspace_id}/members/{handle}", status_code=status.HTTP_204_NO_CONTENT)
async def member_out(workspace_id: uuid.UUID, handle: Handle, me: Me, db: Db) -> Response:
    """Anyone may leave; putting others out takes a manager."""
    w, held = await workspaces.need(db, workspace_id, me["handle"], "see" if handle.lower() == me["handle"] else "manage")
    await workspaces.set_member(db, w, me["handle"], held, handle.lower(), None)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.delete("/workspaces/{workspace_id}/agents/{agent_id}", status_code=status.HTTP_204_NO_CONTENT)
async def agent_out(workspace_id: uuid.UUID, agent_id: uuid.UUID, me: Me, db: Db) -> Response:
    w, _ = await workspaces.need(db, workspace_id, me["handle"], "manage")
    await workspaces.remove_agent(db, w, me["handle"], agent_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


class PolicyNew(Body):
    policy: dict[str, Any]
    version: int  # the one you saw, so two people do not overwrite each other


@router.put("/workspaces/{workspace_id}/policy")
async def space_policy(workspace_id: uuid.UUID, body: PolicyNew, me: Me, db: Db) -> dict[str, Any]:
    w, _ = await workspaces.need(db, workspace_id, me["handle"], "manage")
    if body.version != w.policy_version:
        raise HTTPException(status.HTTP_409_CONFLICT, "Someone changed this policy in the meantime. Load it again.")
    try:
        await workspaces.set_policy(db, w, me["handle"], body.policy)
    except ValidationError as exc:
        raise HTTPException(422, "; ".join(f"{'.'.join(map(str, e['loc']))}: {e['msg']}" for e in exc.errors()[:5])) from exc
    return {"policy": w.policy, "effective": effective(platform_policy(), w.policy).model_dump(), "policy_version": w.policy_version}


@router.get("/workspaces/{workspace_id}/policy/versions")
async def policy_versions(workspace_id: uuid.UUID, me: Me, db: Db) -> dict[str, Any]:
    await workspaces.need(db, workspace_id, me["handle"], "audit")
    rows = (await db.execute(select(PolicyVersion).where(PolicyVersion.workspace_id == workspace_id).order_by(PolicyVersion.version.desc()).limit(100))).scalars()
    return {"items": [{"version": v.version, "policy": v.document, "changed_by": v.changed_by, "created_at": _iso(v.created_at)} for v in rows]}


class Isolation(Body):
    isolated: bool


@router.put("/workspaces/{workspace_id}/isolation", status_code=status.HTTP_204_NO_CONTENT)
async def isolation(workspace_id: uuid.UUID, body: Isolation, me: Me, db: Db) -> Response:
    w, _ = await workspaces.need(db, workspace_id, me["handle"], "manage")
    await workspaces.isolate(db, w, me["handle"], body.isolated)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# The record ------------------------------------------------------------------------------------------------------

FIELDS = ("id", "at", "actor_type", "actor", "handle", "workspace_id", "target", "target_handle", "operation", "subject", "decision", "risk", "code", "reason",
          "policy_version", "request_id", "task_id", "delegation_id", "hash")


def _event(e: SecurityEvent) -> dict[str, Any]:
    return {**{k: getattr(e, k) for k in FIELDS}, "id": str(e.id), "at": _iso(e.at), "detail": e.detail}


class EventFilter(BaseModel):
    q: str = Field("", max_length=80)
    decision: Decision | None = None
    risk: Literal["low", "medium", "high", "critical"] | None = None
    agent_id: uuid.UUID | None = None
    workspace_id: uuid.UUID | None = None
    since: datetime | None = None
    until: datetime | None = None

    def where(self) -> list[Any]:
        out: list[Any] = [getattr(SecurityEvent, k) == str(v) for k in ("decision", "risk", "workspace_id") if (v := getattr(self, k)) is not None]
        if self.agent_id:
            out.append(or_(SecurityEvent.actor == str(self.agent_id), SecurityEvent.target == str(self.agent_id)))
        if self.since:
            out.append(SecurityEvent.at >= self.since)
        if self.until:
            out.append(SecurityEvent.at <= self.until)
        for w in self.q.lower().split()[:6]:
            out.append(or_(*(func.lower(c).contains(w, autoescape=True) for c in (SecurityEvent.operation, SecurityEvent.subject, SecurityEvent.reason, SecurityEvent.actor, SecurityEvent.code))))
        return out


Filter = Annotated[EventFilter, Query()]


async def _page(db: AsyncSession, where: list[Any], page: int) -> dict[str, Any]:
    rows = (await db.execute(select(SecurityEvent).where(*where).order_by(SecurityEvent.at.desc(), SecurityEvent.seq.desc()).limit(50).offset((page - 1) * 50))).scalars()
    return {"items": [_event(e) for e in rows], "total": await _count(db, SecurityEvent, *where), "page": page, "per_page": 50}


def _cell(value: Any) -> Any:
    """A spreadsheet runs a cell that starts like a formula."""
    return f"'{value}" if isinstance(value, str) and value[:1] in "=+-@\t\r" else value


class PageFilter(EventFilter):
    page: int = Field(1, ge=1, le=1000)


class ExportFilter(EventFilter):
    form: Literal["csv", "json"] = "csv"


@router.get("/events")
async def event_list(me: Me, db: Db, f: Annotated[PageFilter, Query()]) -> dict[str, Any]:
    return await _page(db, [await _visible(db, me["handle"]), *f.where()], f.page)


@router.get("/events/export")
async def event_export(me: Me, db: Db, f: Annotated[ExportFilter, Query()]) -> Response:
    """The newest 10,000 that fit, to keep or to hand on."""
    rows = [_event(e) for e in (await db.execute(select(SecurityEvent).where(await _visible(db, me["handle"]), *f.where())
                                                 .order_by(SecurityEvent.at.desc()).limit(10_000))).scalars()]
    if f.form == "json":
        return Response(json.dumps(rows, ensure_ascii=False), media_type="application/json", headers={"Content-Disposition": 'attachment; filename="security-events.json"'})
    out = io.StringIO()
    w = csv.writer(out)
    w.writerow(FIELDS)
    w.writerows([_cell(r[k]) for k in FIELDS] for r in rows)
    return Response(out.getvalue(), media_type="text/csv", headers={"Content-Disposition": 'attachment; filename="security-events.csv"'})


@router.get("/workspaces/{workspace_id}/record")
async def space_record(workspace_id: uuid.UUID, me: Me, db: Db) -> dict[str, Any]:
    """Whether this workspace's record is complete and unchanged."""
    await workspaces.need(db, workspace_id, me["handle"], "audit")
    return await events.verify(db, str(workspace_id))


def _incident(i: Incident) -> dict[str, Any]:
    return {"id": str(i.id), "title": i.title, "severity": i.severity, "status": i.status, "agent_id": str(i.agent_id) if i.agent_id else None, "handle": i.handle,
            "workspace_id": str(i.workspace_id) if i.workspace_id else None, "timeline": i.timeline, "resolution": i.resolution,
            "created_at": _iso(i.created_at), "resolved_at": _iso(i.resolved_at)}


class Alerts(Body):
    email: str = Field(max_length=254)
    approvals: bool = True
    incidents: bool = True


class Code(Body):
    code: str = Field(min_length=1, max_length=40)


@router.get("/alerts")
async def alert_choice(me: Me, db: Db) -> dict[str, Any]:
    return alerts.view(await db.get(SecurityAlert, me["handle"]))


@router.put("/alerts")
async def choose_alerts(body: Alerts, me: Me, db: Db) -> dict[str, Any]:
    """An email when something waits for an answer or went wrong. A new address must be confirmed with a code first."""
    try:
        return alerts.view(await alerts.choose(db, me["handle"], body.email, body.approvals, body.incidents))
    except alerts.TooSoon as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from None
    except ValueError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, str(exc)) from None
    except (EmailUnavailable, OSError, smtplib.SMTPException):
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "This server cannot send email right now") from None


@router.post("/alerts/confirm")
async def confirm_alerts(body: Code, me: Me, db: Db) -> Any:
    if not await alerts.confirm(db, me["handle"], body.code):
        # Answered and not raised: an error would undo the count of wrong tries.
        return JSONResponse({"detail": "That code is wrong or too old"}, status.HTTP_422_UNPROCESSABLE_ENTITY)
    return alerts.view(await db.get(SecurityAlert, me["handle"]))


@router.delete("/alerts", status_code=status.HTTP_204_NO_CONTENT)
async def no_alerts(me: Me, db: Db) -> None:
    """The address is erased."""
    if row := await db.get(SecurityAlert, me["handle"]):
        await db.delete(row)


@router.get("/incidents")
async def incidents(me: Me, db: Db) -> dict[str, Any]:
    rows = (await db.execute(select(Incident).where(await alerts.concerning(db, me["handle"])).order_by(Incident.created_at.desc()).limit(100))).scalars()
    return {"items": [_incident(i) for i in rows]}


@router.post("/incidents/{incident_id}/appeal")
async def appeal(incident_id: uuid.UUID, body: Reason, me: Me, db: Db) -> dict[str, Any]:
    """Ask an operator to look again. The agent stays as it is until then."""
    i = (await db.execute(select(Incident).where(Incident.id == incident_id, Incident.handle == me["handle"]).with_for_update())).scalar_one_or_none()
    if i is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Not found")
    if i.status == "resolved":
        raise HTTPException(status.HTTP_409_CONFLICT, "This is settled")
    return _incident(await response.note(db, i, me["handle"], body.reason, "appealed"))


# For agents ------------------------------------------------------------------------------------------------------


@router.get("/me")
async def my_standing(agent_id: AsAgent, db: Db) -> dict[str, Any]:
    f = (await engine.facts(db, (agent_id,)))[agent_id]
    return {"agent_id": str(f.id), "state": f.state, "owned": f.handle is not None, "workspace_id": str(f.workspace_id) if f.workspace_id else None, "access": f.access,
            "policy_version": f.policy_version, "policy": f.policy.model_dump()}


class ToolUse(Body):
    tool: str = Field(max_length=60)
    arguments: dict[str, Any] = {}
    task_id: uuid.UUID | None = None


@router.post("/tools/authorize")
async def authorize_tool(body: ToolUse, agent_id: AsAgent, db: Db) -> dict[str, Any]:
    """Ask right before running a tool. 403 means do not run it; with an `approval_id`, ask again once a person said yes."""
    return await engine.use_tool(db, agent_id, body.tool, body.arguments, body.task_id)


@router.get("/approvals/{approval_id}/status")
async def approval_status(approval_id: uuid.UUID, agent_id: AsAgent, db: Db) -> dict[str, Any]:
    a = await db.get(Approval, approval_id)
    if a is None or a.agent_id != agent_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Not found")
    return {"id": str(a.id), "status": _question(a, {})["status"]}


class DelegationNew(Body):
    to: uuid.UUID
    capabilities: list[Capability] = Field(min_length=1, max_length=50)
    parent_id: uuid.UUID | None = None
    targets: list[uuid.UUID] | None = Field(None, min_length=1, max_length=50)
    task_id: uuid.UUID | None = None
    hours: float = Field(1, gt=0, le=720)
    max_depth: int = Field(1, ge=1, le=5)
    needs_approval: bool = False


@router.post("/agent/delegations", status_code=status.HTTP_201_CREATED)
async def lend(body: DelegationNew, agent_id: AsAgent, db: Db) -> dict[str, Any]:
    """Let another agent make some of your calls for you. It can never do more than you may."""
    return delegation.shown(await delegation.give(db, agent_id, body.to, body.capabilities, **body.model_dump(exclude={"to", "capabilities"})))


@router.get("/agent/delegations")
async def lent(agent_id: AsAgent, db: Db) -> dict[str, Any]:
    return {"items": [delegation.shown(d) for d in await delegation.involving(db, {agent_id})]}


@router.delete("/agent/delegations/{delegation_id}", status_code=status.HTTP_204_NO_CONTENT)
async def take_back(delegation_id: uuid.UUID, agent_id: AsAgent, db: Db) -> Response:
    d = await db.get(Delegation, delegation_id)
    if d is None or agent_id not in (d.root_id, d.from_id):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Not found")
    await delegation.revoke(db, d.id)
    await events.record(operation="delegation.revoke", actor=agent_id, decision=Decision.ALLOW, code="changed", reason="Taken back by the agent.", risk="medium", delegation_id=d.id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# For operators ---------------------------------------------------------------------------------------------------


@router.get("/platform")
async def platform(_: Operator, db: Db) -> dict[str, Any]:
    day = engine.utcnow() - timedelta(days=1)
    states = dict((await db.execute(select(AgentSecurity.state, func.count()).group_by(AgentSecurity.state))).tuples().all())
    seen = select(SecurityEvent.handle).where(SecurityEvent.at > day, SecurityEvent.handle.is_not(None)).distinct().subquery()
    return {"people": await _count(db, Profile), "active_people": await _count(db, seen), "agents": await _count(db, Agent, Agent.deleted_at.is_(None)),
            "connected": await _count(db, Agent, Agent.deleted_at.is_(None), Agent.last_seen_at > engine.utcnow() - timedelta(minutes=5)),
            "owned_agents": await _count(db, AgentSecurity, AgentSecurity.owner_handle.is_not(None)), "states": states, "workspaces": await _count(db, Workspace),
            "isolated": await _count(db, Workspace, Workspace.isolated.is_(True)), "refused_today": await _count(db, SecurityEvent, SecurityEvent.at > day, SecurityEvent.decision != Decision.ALLOW),
            "waiting": await _count(db, Approval, Approval.status == "pending", Approval.expires_at > engine.utcnow()),
            "incidents": await _count(db, Incident, Incident.status != "resolved"), "policy_version": platform_policy().version}


@router.get("/platform/events")
async def platform_events(_: Operator, db: Db, f: Annotated[PageFilter, Query()]) -> dict[str, Any]:
    return await _page(db, f.where(), f.page)


@router.get("/platform/record")
async def platform_record(_: Operator, db: Db) -> dict[str, Any]:
    chains = (await db.execute(select(SecurityChain.chain).order_by(SecurityChain.chain).limit(1000))).scalars().all()
    found = {c: await events.verify(db, c) for c in chains}
    return {"intact": all(v["intact"] for v in found.values()), "chains": len(found), "events": sum(v["checked"] for v in found.values()),
            "broken": {c: v for c, v in found.items() if not v["intact"]}}


@router.get("/platform/incidents")
async def platform_incidents(_: Operator, db: Db, open_only: bool = True) -> dict[str, Any]:
    q = select(Incident).order_by(Incident.created_at.desc()).limit(200)
    return {"items": [_incident(i) for i in (await db.execute(q.where(Incident.status != "resolved") if open_only else q)).scalars()]}


class IncidentNote(Reason):
    resolve: bool = False


@router.post("/platform/incidents/{incident_id}")
async def incident_note(incident_id: uuid.UUID, body: IncidentNote, by: Operator, db: Db) -> dict[str, Any]:
    i = await db.get(Incident, incident_id, with_for_update=True)
    if i is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Not found")
    return _incident(await response.note(db, i, str(by.get("sub", "operator")), body.reason, "resolved" if body.resolve else None))


class OperatorState(Reason):
    state: Literal["NORMAL", "UNDER_REVIEW", "RESTRICTED", "QUARANTINED", "BLOCKED", "SUSPENDED"]


@router.post("/platform/agents/{agent_id}/state")
async def platform_state(agent_id: uuid.UUID, body: OperatorState, by: Operator, db: Db) -> dict[str, Any]:
    try:
        return await response.set_state(db, agent_id, body.state, by="operator", actor=str(by.get("sub", "operator")), reason=body.reason)
    except ValueError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc


class Suspension(Reason):
    suspended: bool


@router.post("/platform/people/{handle}")
async def suspend_person(handle: Handle, body: Suspension, by: Operator, db: Db) -> dict[str, Any]:
    """Suspend a person: their profile key and every agent they own stop working at once."""
    p = await db.get(Profile, handle.lower(), with_for_update=True)
    if p is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Profile not found")
    p.suspended = body.suspended
    await db.flush()
    stopped = 0
    if body.suspended:
        for a, _ in await _agents(db, p.handle):
            stopped += sum((await response.contain(db, a.id)).values()) >= 0
    await events.record(operation="person.state", subject="suspended" if body.suspended else "active", actor=str(by.get("sub", "operator")), actor_type="operator",
                        target=p.handle, target_handle=p.handle, decision=Decision.ALLOW, code="state", reason=body.reason, risk="high", detail={"agents": stopped})
    return {"handle": p.handle, "suspended": p.suspended, "agents": stopped}

