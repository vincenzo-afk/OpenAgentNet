from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import jwt

from app.core.config import get_settings


def create_access_token(
    subject: str,
    scopes: list[str] | None = None,
    extra_claims: dict[str, Any] | None = None,
) -> str:
    settings = get_settings()
    now = datetime.now(UTC)
    expire = now + timedelta(minutes=settings.jwt_access_token_expire_minutes)
    jti = str(uuid.uuid4())
    payload: dict[str, Any] = {
        "sub": subject,
        "exp": expire,
        "iat": now.timestamp(),  # with fractions: void_agent_tokens compares against it
        "jti": jti,
        "type": "access",
    }
    if scopes:
        payload["scopes"] = scopes
    if extra_claims:
        payload.update(extra_claims)
    return jwt.encode(payload, settings.jwt_private_key, algorithm=settings.jwt_algorithm)


def create_refresh_token(subject: str) -> str:
    settings = get_settings()
    now = datetime.now(UTC)
    expire = now + timedelta(days=settings.jwt_refresh_token_expire_days)
    jti = str(uuid.uuid4())
    payload = {
        "sub": subject,
        "exp": expire,
        "iat": now,
        "jti": jti,
        "type": "refresh",
    }
    return jwt.encode(payload, settings.jwt_private_key, algorithm=settings.jwt_algorithm)


def decode_token(token: str) -> dict[str, Any] | None:
    settings = get_settings()
    try:
        payload = jwt.decode(
            token,
            settings.jwt_public_key,
            algorithms=[settings.jwt_algorithm],
        )
        return payload
    except jwt.PyJWTError:
        return None


async def revoke_token(jti: str, exp: datetime) -> None:
    """Refuse this token from now on. Saved in the database first: Redis is only the quick copy."""
    from app.models.security import RevokedToken
    from app.security import events

    async with events.session() as db:
        await db.merge(RevokedToken(jti=jti, expires_at=exp))
        await db.commit()
    try:
        from app.core.database import get_redis

        redis = await get_redis()
        ttl = max(int((exp - datetime.now(UTC)).total_seconds()), 1)
        await redis.setex(f"token_denylist:{jti}", ttl, "1")
    except Exception:  # nosec B110 - the database knows
        pass


async def void_agent_tokens(agent_id: str) -> None:
    """Refuse every token issued to this agent so far (suspension, removal, key rotation)."""
    try:
        from app.core.database import get_redis

        redis = await get_redis()
        ttl = get_settings().jwt_refresh_token_expire_days * 86400
        await redis.setex(f"tokens_void:{agent_id}", ttl, repr(datetime.now(UTC).timestamp()))
    except Exception:  # nosec B110 - tokens still run out within the hour
        pass


async def is_token_void(payload: dict[str, Any]) -> bool:
    """Whether the token was issued before its agent's tokens were voided."""
    agent_id = payload.get("agent_id")
    if not agent_id:
        return False
    try:
        from app.core.database import get_redis

        redis = await get_redis()
        since = await redis.get(f"tokens_void:{agent_id}")
        return since is not None and float(payload.get("iat", 0)) <= float(since)
    except Exception:
        return False


async def is_token_revoked(jti: str) -> bool:
    """Whether Redis knows this token as signed out. Only the quick answer: `identity.refusal` always asks the database too."""
    try:
        from app.core.database import get_redis

        redis = await get_redis()
        return await redis.exists(f"token_denylist:{jti}") > 0
    except Exception:
        return False
