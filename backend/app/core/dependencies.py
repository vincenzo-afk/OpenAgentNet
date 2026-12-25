from __future__ import annotations

from collections.abc import AsyncGenerator
from typing import Annotated

from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.core.database import get_db, get_redis
from app.core.identifiers import parse_agent_id
from app.core.security import decode_token, is_token_revoked, is_token_void
from app.security import identity

security = HTTPBearer()


async def get_current_subject(
    credentials: Annotated[HTTPAuthorizationCredentials, Depends(security)],
) -> dict:
    """Require a valid JWT. Raises 401 on missing/invalid/revoked tokens."""

    payload = decode_token(credentials.credentials)
    # A refresh token only buys a new access token; it is not one itself.
    if payload is None or payload.get("type") != "access":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired token",
        )
    # Check if token is revoked
    jti = payload.get("jti")
    if (jti and await is_token_revoked(jti)) or await is_token_void(payload):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token has been revoked",
        )
    # Asked of the database each time, so stopping an agent or its owner works at once and without Redis.
    try:
        reason = await identity.refusal(payload)
    except identity.Unknown as exc:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "Your sign-in cannot be checked right now. Try again shortly.") from exc
    if reason:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, reason)
    return payload


async def get_optional_subject(request: Request) -> dict | None:
    """Read the JWT if present (e.g. ``Authorization: Bearer <token>``);

    returns ``None`` for anonymous callers. Used by routes that are
    publicly readable but enrich the response for authenticated agents
    (e.g. public marketplace search, trust-score lookups).
    """
    header = request.headers.get("Authorization", "")
    if not header.startswith("Bearer "):
        return None
    token = header[7:].strip()
    if not token:
        return None
    payload = decode_token(token)
    if payload is None or payload.get("type") != "access":
        return None
    jti = payload.get("jti")
    if (jti and await is_token_revoked(jti)) or await is_token_void(payload):
        return None
    try:
        return None if await identity.refusal(payload) else payload
    except identity.Unknown:
        return None


OPERATOR_SCOPES = frozenset({"admin", "catalogue:moderate", "catalogue:publish"})


def require_scope(required_scope: str):
    async def _check(
        payload: Annotated[dict, Depends(get_current_subject)],
    ) -> dict:
        scopes = payload.get("scopes", [])
        if required_scope in scopes or "admin" in scopes:
            return payload
        # Tokens issued at registration carry "agent:all", which grants all
        # agent-operated scopes (messages:*, tasks:*, discovery:*, memory:*,
        # marketplace:*, negotiate:*, workflow:*, agent:*, trust:*) but never
        # operator ones: anyone can register an agent, so "agent:all" must not
        # unlock admin or moderation routes.
        if "agent:all" not in scopes or required_scope in OPERATOR_SCOPES:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Missing required scope: {required_scope}",
            )
        return payload

    return _check


def is_admin(payload: dict) -> bool:
    return "admin" in payload.get("scopes", [])


def acts_for(payload: dict, agent_id: str | None) -> bool:
    """Whether the caller is this agent, or an operator."""
    caller = parse_agent_id(payload.get("agent_id"))
    return is_admin(payload) or (caller is not None and caller == parse_agent_id(agent_id))


def require_self(payload: dict, agent_id: str) -> None:
    """Every agent holds "agent:update", so the scope alone says nothing about *which* agent."""
    if not acts_for(payload, agent_id):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "An agent may only change its own registration")


async def get_db_session() -> AsyncGenerator:
    """Use as `Depends(get_db_session, scope="function")`: the commit then happens before the reply is
    sent, so a caller never hears "created" for something not saved yet."""
    async for session in get_db():
        yield session


async def get_redis_client():
    return await get_redis()
