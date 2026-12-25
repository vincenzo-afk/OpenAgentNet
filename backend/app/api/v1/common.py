from __future__ import annotations

import hashlib
import uuid
from datetime import UTC, datetime, timedelta
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.dependencies import get_current_subject, get_db_session, require_scope
from app.core.identifiers import parse_agent_id
from app.core.security import (
    create_access_token,
    decode_token,
    is_token_revoked,
    is_token_void,
)
from app.core.security import (
    revoke_token as revoke_jwt_token,
)
from app.models.agent import Agent
from app.models.audit import AuditEvent
from app.models.security import RevokedToken
from app.schemas.common import (
    AuditEventResponse,
    AuditListResponse,
    HealthResponse,
    KeyAuthRequest,
    KeyAuthResponse,
    SuspendRequest,
    TokenRefreshRequest,
    TokenRefreshResponse,
)
from app.security import events, identity, response
from app.services.registry import RegistryService

router = APIRouter(tags=["admin"])
registry_service = RegistryService()


@router.get("/health", response_model=HealthResponse)
async def health_check():
    return HealthResponse()


@router.get("/ready")
async def readiness_check(db: Annotated[AsyncSession, Depends(get_db_session, scope="function")]):
    """Report dependency readiness for orchestration probes."""
    checks: dict[str, str] = {}
    try:
        await db.execute(text("SELECT 1"))
        checks["database"] = "ok"
    except Exception:
        checks["database"] = "unavailable"

    try:
        from app.core.database import get_redis

        redis = await get_redis()
        await redis.ping()
        checks["redis"] = "ok"
    except Exception:
        checks["redis"] = "unavailable"

    from app.core import nats_client

    checks["nats"] = "ok" if nats_client.is_nats_available() else "unavailable"
    ready = checks["database"] == "ok"
    answer = {"status": "ready" if ready else "not_ready", "checks": checks}
    if not ready:
        from fastapi.responses import JSONResponse

        return JSONResponse(status_code=503, content=answer)
    return answer


@router.get("/admin/agents")
async def admin_list_agents(
    db: Annotated[AsyncSession, Depends(get_db_session, scope="function")],
    payload: Annotated[dict, Depends(require_scope("admin"))],
    status_filter: str | None = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 20,
    offset: Annotated[int, Query(ge=0)] = 0,
):
    result = await registry_service.list_agents(
        db, status=status_filter, limit=limit, offset=offset
    )
    return result


@router.post("/admin/agents/{agent_id}/suspend")
async def suspend_agent(
    agent_id: str,
    body: SuspendRequest,
    db: Annotated[AsyncSession, Depends(get_db_session, scope="function")],
    payload: Annotated[dict, Depends(require_scope("admin"))],
):
    try:
        resolved = parse_agent_id(agent_id)
        if resolved is None:
            raise ValueError("Agent not found")
        await response.set_state(db, resolved, "SUSPENDED", by="operator", actor=str(payload.get("sub", "")), reason=body.reason or "Suspended by an operator")
        # Audit log
        actor_id = None
        sub = payload.get("sub", "")
        try:
            actor_id = uuid.UUID(sub)
        except (ValueError, AttributeError):
            agent_result = await db.execute(select(Agent).where(Agent.did == sub))
            agent = agent_result.scalar_one_or_none()
            if agent:
                actor_id = agent.id
        audit = AuditEvent(
            event_type="agent_suspended",
            actor_id=actor_id or uuid.UUID("00000000-0000-0000-0000-000000000000"),
            target_id=parse_agent_id(agent_id),
            target_type="agent",
            payload={"reason": body.reason},
        )
        db.add(audit)
        await db.flush()
        return {"status": "suspended", "agent_id": agent_id}
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(e))


@router.post("/admin/agents/{agent_id}/reinstate")
async def reinstate_agent(
    agent_id: str,
    db: Annotated[AsyncSession, Depends(get_db_session, scope="function")],
    payload: Annotated[dict, Depends(require_scope("admin"))],
):
    try:
        resolved = parse_agent_id(agent_id)
        if resolved is None:
            raise ValueError("Agent not found")
        await response.set_state(db, resolved, "NORMAL", by="operator", actor=str(payload.get("sub", "")), reason="Reinstated by an operator")
        return {"status": "active", "agent_id": agent_id}
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(e))


@router.get("/admin/audit", response_model=AuditListResponse)
async def get_audit_logs(
    db: Annotated[AsyncSession, Depends(get_db_session, scope="function")],
    payload: Annotated[dict, Depends(require_scope("admin"))],
    agent_id: str | None = None,
    event_type: str | None = None,
    since: str | None = None,
    until: str | None = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
):
    query = select(AuditEvent)
    count_query = select(func.count(AuditEvent.id))

    if agent_id:
        try:
            agent_uuid = uuid.UUID(agent_id)
            query = query.where(AuditEvent.actor_id == agent_uuid)
            count_query = count_query.where(AuditEvent.actor_id == agent_uuid)
        except (ValueError, AttributeError):
            pass
    if event_type:
        query = query.where(AuditEvent.event_type == event_type)
        count_query = count_query.where(AuditEvent.event_type == event_type)
    if since:
        query = query.where(AuditEvent.occurred_at >= since)
        count_query = count_query.where(AuditEvent.occurred_at >= since)
    if until:
        query = query.where(AuditEvent.occurred_at <= until)
        count_query = count_query.where(AuditEvent.occurred_at <= until)

    total_result = await db.execute(count_query)
    total = total_result.scalar() or 0

    query = query.order_by(AuditEvent.occurred_at.desc()).offset(offset).limit(limit)
    result = await db.execute(query)
    events = result.scalars().all()

    items = [
        AuditEventResponse(
            id=e.id,
            event_type=e.event_type,
            actor_id=str(e.actor_id) if e.actor_id else None,
            target_id=str(e.target_id) if e.target_id else None,
            target_type=e.target_type,
            payload=e.payload,
            ip_address=e.ip_address,
            occurred_at=e.occurred_at.isoformat() if e.occurred_at else "",
        )
        for e in events
    ]

    return AuditListResponse(total=total, limit=limit, offset=offset, items=items)


@router.post("/auth/refresh", response_model=TokenRefreshResponse)
async def refresh_token(
    body: TokenRefreshRequest,
    db: Annotated[AsyncSession, Depends(get_db_session, scope="function")],
):
    payload = decode_token(body.refresh_token)
    if not payload or payload.get("type") != "refresh":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid refresh token",
        )
    agent = await registry_service.get_agent(db, payload["sub"])
    void = {"agent_id": agent["agent_id"], "iat": payload.get("iat", 0), "jti": payload.get("jti")} if agent else {}
    try:
        refused = (
            not agent
            or agent.get("status") not in {"active", "inactive"}
            or await is_token_revoked(str(payload.get("jti")))
            or await is_token_void(void)
            or await identity.refusal(void) is not None
        )
    except identity.Unknown as exc:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "Your sign-in cannot be checked right now. Try again shortly.") from exc
    if refused:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid refresh token",
        )

    new_token = create_access_token(
        subject=agent["did"],
        scopes=["agent:all"],
        extra_claims={"agent_id": agent["agent_id"]},
    )

    expires_at = datetime.now(UTC) + timedelta(minutes=60)

    return TokenRefreshResponse(
        api_token=new_token,
        expires_at=expires_at.isoformat(),
    )


AUTH_CLOCK_SKEW_SECONDS = 300


def key_auth_message(agent_id: str, timestamp: str) -> bytes:
    """Bytes an agent signs with its Ed25519 key to obtain a fresh access token."""
    return f"oan-auth:{agent_id}:{timestamp}".encode()


async def _claim_auth_signature(signed: str) -> bool:
    """Whether this signed login is new. Given the signed text, since one signature can be written in several ways."""
    digest = hashlib.sha256(signed.encode()).hexdigest()
    try:
        from app.core.database import get_redis

        redis = await get_redis()
        return bool(await redis.set(f"auth_sig:{digest}", "1", ex=AUTH_CLOCK_SKEW_SECONDS * 2, nx=True))
    except Exception:  # nosec B110 - the database is asked instead
        pass
    async with events.session() as db:
        try:
            async with db.begin_nested():
                db.add(RevokedToken(jti=f"login:{digest}", expires_at=datetime.now(UTC) + timedelta(seconds=AUTH_CLOCK_SKEW_SECONDS * 2)))
        except IntegrityError:
            return False
        await db.commit()
    return True


@router.post("/auth/token", response_model=KeyAuthResponse)
async def issue_token_with_key(
    body: KeyAuthRequest,
    db: Annotated[AsyncSession, Depends(get_db_session, scope="function")],
):
    """Exchange an Ed25519 signature for a new access token.

    Lets an agent (or the MCP server / web hub acting with its key) sign back in
    after its registration token expires, without any shared secret.
    """
    unauthorized = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Invalid agent signature",
    )
    try:
        signed_at = datetime.fromisoformat(body.timestamp.replace("Z", "+00:00"))
    except ValueError:
        raise unauthorized from None
    if signed_at.tzinfo is None:
        signed_at = signed_at.replace(tzinfo=UTC)
    if abs((datetime.now(UTC) - signed_at).total_seconds()) > AUTH_CLOCK_SKEW_SECONDS:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Signature timestamp outside the allowed window; check your clock",
        )

    # Exact IDs only: get_agent() falls back to a fuzzy DID match for other input.
    resolved_id = parse_agent_id(body.agent_id)
    if resolved_id is None:
        raise unauthorized
    agent = await registry_service.get_agent(db, str(resolved_id))
    if not agent or agent.get("status") not in {"active", "inactive"}:
        raise unauthorized
    valid = await registry_service.verify_agent_signature(
        db,
        agent["agent_id"],
        key_auth_message(body.agent_id, body.timestamp),
        body.signature,
    )
    if not valid or not await _claim_auth_signature(f"{body.agent_id}:{body.timestamp}"):
        raise unauthorized

    token = create_access_token(
        subject=agent["did"],
        scopes=["agent:all"],
        extra_claims={"agent_id": agent["agent_id"]},
    )
    expires_at = datetime.now(UTC) + timedelta(minutes=get_settings().jwt_access_token_expire_minutes)
    return KeyAuthResponse(
        agent_id=agent["agent_id"],
        did=agent["did"],
        api_token=token,
        expires_at=expires_at.isoformat(),
    )


@router.delete("/auth/token", status_code=status.HTTP_204_NO_CONTENT)
async def revoke_current_token(
    payload: Annotated[dict, Depends(get_current_subject)],
):
    jti = payload.get("jti")
    exp = payload.get("exp")
    if jti and exp:
        from datetime import datetime

        exp_dt = datetime.fromtimestamp(exp, tz=UTC)
        await revoke_jwt_token(jti, exp_dt)
    return None
