from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.computers import ThroughPass, read_pass
from app.core import clerk
from app.core.config import get_settings
from app.core.dependencies import get_current_subject, get_db_session, is_admin, require_scope, require_self
from app.schemas.agent import (
    AgentListResponse,
    AgentResponse,
    AgentUpdateRequest,
    KeyRotationRequest,
    RegistrationRequest,
    RegistrationResponse,
)
from app.core.identifiers import parse_agent_id
from app.core.security import void_agent_tokens
from app.profiles.stores import Refused, SqlStore
from app.security import engine, events, response, workspaces
from app.security.rules import NotAllowed
from app.schemas.versioning import AgentVersionDiffResponse, AgentVersionListResponse

from app.services.messaging import MessagingService
from app.services.registry import RegistryService

router = APIRouter(tags=["agents"])
registry_service = RegistryService()
messaging_service = MessagingService()


async def owner_of_new(request: Request) -> clerk.Caller | None:
    """Agents join on behalf of a person: somebody signed in, an AI agent with that person's Clerk API key, or a computer they said yes to."""
    if get_settings().open_registration and clerk.HEADER not in request.headers and "Authorization" not in request.headers:
        return None
    scheme, _, token = request.headers.get("Authorization", "").partition(" ")
    if scheme.lower() == "bearer" and token.count(".") == 2:
        try:
            key = (await request.json())["identity"]["public_key"]
        except (ValueError, KeyError, TypeError):
            key = None
        if key and (person := read_pass(token.strip(), key)):
            return person
    return await clerk.signed_in(request)


@router.post(
    "/agents/register",
    response_model=RegistrationResponse,
    status_code=status.HTTP_201_CREATED,
)
async def register_agent(
    body: RegistrationRequest,
    db: Annotated[AsyncSession, Depends(get_db_session, scope="function")],
    owner: Annotated[clerk.Caller | None, Depends(owner_of_new)],
):
    """Connect an agent for teamwork. It keeps running where it runs; this keeps its description and public key."""
    store = SqlStore(db)
    me: dict[str, Any] | None = await store.by_clerk(owner.id) if owner else None
    if isinstance(owner, ThroughPass) and me is None:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Make your page on the website first")
    if me and (me["suspended"] or me["hidden"]):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "This profile is suspended or hidden, so it cannot connect agents")
    try:
        result = await registry_service.register(
            db,
            manifest=body.identity,
            proof=body.proof.model_dump(),
        )
        if me and (agent_id := parse_agent_id(result["agent_id"])):
            await store.link_agent(me["handle"], agent_id)
            await workspaces.claim(db, me["handle"], agent_id)
            if isinstance(owner, ThroughPass):  # it works for its owner; others neither see it nor call it without a yes
                s = await response.row(db, agent_id)
                s.access, s.discoverable = "approved", False
        return RegistrationResponse(**result)
    except (Refused, NotAllowed) as e:
        raise HTTPException(status.HTTP_409_CONFLICT, str(e)) from e
    except ValueError as e:
        detail = str(e)
        if "already registered" in detail:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=detail,
            )
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=detail,
        )


@router.get("/agents/me", response_model=AgentResponse)
async def get_my_agent(
    db: Annotated[AsyncSession, Depends(get_db_session, scope="function")],
    payload: Annotated[dict, Depends(get_current_subject)],
):
    """Return the profile of the agent that owns the presented JWT."""
    agent = await registry_service.get_agent(
        db, payload.get("agent_id") or payload.get("sub", "")
    )
    if not agent:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Agent not found",
        )
    return AgentResponse(**agent)


@router.get("/agents/{agent_id}/versions", response_model=AgentVersionListResponse)
async def list_agent_versions(
    agent_id: str,
    db: Annotated[AsyncSession, Depends(get_db_session, scope="function")],
    _payload: Annotated[dict, Depends(require_scope("discovery:read"))],
    limit: int = Query(50, ge=1, le=200),
):
    try:
        return await registry_service.list_versions(db, agent_id, limit=limit)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get("/agents/{agent_id}/diff", response_model=AgentVersionDiffResponse)
async def diff_agent_versions(
    agent_id: str,
    db: Annotated[AsyncSession, Depends(get_db_session, scope="function")],
    _payload: Annotated[dict, Depends(require_scope("discovery:read"))],
    from_revision: int = Query(..., ge=1),
    to_revision: int = Query(..., ge=1),
):
    try:
        return await registry_service.diff_versions(
            db, agent_id, from_revision=from_revision, to_revision=to_revision
        )
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get("/agents/{agent_id}", response_model=AgentResponse)
async def get_agent(
    agent_id: str,
    db: Annotated[AsyncSession, Depends(get_db_session, scope="function")],
    payload: Annotated[dict, Depends(get_current_subject)],
):
    agent = await registry_service.get_agent(db, agent_id)
    if not agent:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Agent not found",
        )
    # Being listed does not hand out an address: agents that are not open show it only to those who may call them.
    me, other = parse_agent_id(payload.get("agent_id")), parse_agent_id(agent["agent_id"])
    if other and me != other and not is_admin(payload) and not (me and await engine.may_contact(db, me, other)):
        agent = {**agent, "endpoint": ""}
    return AgentResponse(**agent)


@router.patch("/agents/{agent_id}", response_model=AgentResponse)
async def update_agent(
    agent_id: str,
    body: AgentUpdateRequest,
    db: Annotated[AsyncSession, Depends(get_db_session, scope="function")],
    payload: Annotated[dict, Depends(require_scope("agent:update"))],
):
    require_self(payload, agent_id)
    updates = body.model_dump(exclude_unset=True)
    known = parse_agent_id(agent_id)
    a = (await engine.facts(db, (known,))).get(known) if known else None
    moved = [k for k in ("endpoint", "health_endpoint", "capabilities", "permissions_offered") if updates.get(k) is not None]
    if a and moved:
        await events.record(operation="agent.change", subject=", ".join(moved), actor=payload.get("agent_id") or payload.get("sub", ""), handle=a.handle,
                            workspace_id=a.workspace_id, target=a.id, target_handle=a.handle, decision="ALLOW", code="changed",
                            reason="The agent's address or offer changed.", risk="medium", policy_version=a.policy_version)
    try:
        result = await registry_service.update_agent(db, agent_id, updates)
        return AgentResponse(**result)
    except ValueError as e:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(e),
        )


@router.delete("/agents/{agent_id}", status_code=status.HTTP_204_NO_CONTENT)
async def deregister_agent(
    agent_id: str,
    db: Annotated[AsyncSession, Depends(get_db_session, scope="function")],
    payload: Annotated[dict, Depends(require_scope("agent:update"))],
):
    require_self(payload, agent_id)
    try:
        await registry_service.deregister_agent(db, agent_id)
        await response.contain(db, parse_agent_id(agent_id))
        await void_agent_tokens(str(parse_agent_id(agent_id)))
    except ValueError as e:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(e),
        )


@router.get("/agents", response_model=AgentListResponse)
async def list_agents(
    db: Annotated[AsyncSession, Depends(get_db_session, scope="function")],
    _payload: Annotated[dict, Depends(require_scope("admin"))],
    status_filter: str | None = Query(None, alias="status"),
    limit: int = Query(20, ge=1, le=100),
    offset: int = Query(0, ge=0),
):
    result = await registry_service.list_agents(
        db, status=status_filter, limit=limit, offset=offset
    )
    return AgentListResponse(**result)


@router.post("/agents/{agent_id}/heartbeat")
async def send_heartbeat(
    agent_id: str,
    db: Annotated[AsyncSession, Depends(get_db_session, scope="function")],
    payload: Annotated[dict, Depends(require_scope("agent:update"))],
):
    require_self(payload, agent_id)
    try:
        result = await messaging_service.send_heartbeat(db, agent_id)
        return result
    except PermissionError as e:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(e))
    except ValueError as e:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(e),
        )


@router.put("/agents/{agent_id}/rotate-key")
async def rotate_key(
    agent_id: str,
    body: KeyRotationRequest,
    db: Annotated[AsyncSession, Depends(get_db_session, scope="function")],
    payload: Annotated[dict, Depends(require_scope("agent:update"))],
):
    require_self(payload, agent_id)
    try:
        result = await registry_service.rotate_key(db, agent_id, body.public_key)
        # Whoever held the old key may also hold a token signed for it.
        await response.end_sign_ins(db, parse_agent_id(agent_id), actor=str(parse_agent_id(agent_id)), actor_type="agent")
        return result
    except ValueError as e:
        detail = str(e)
        if "not found" in detail:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=detail)
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=detail)
