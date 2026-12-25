"""Is this sign-in still good? Asked for every signed-in request, against the database.

Redis answers faster when it is there, but losing Redis never brings a revoked sign-in back to life.
When neither can be asked, the request is refused.
"""

from __future__ import annotations

import logging
from datetime import UTC
from typing import Any

from sqlalchemy import select

from app.core.identifiers import parse_agent_id
from app.models.agent import Agent
from app.models.profile import Profile
from app.models.security import AgentSecurity, RevokedToken
from app.security import events

logger = logging.getLogger(__name__)


class Unknown(RuntimeError):
    """The sign-in could not be checked."""


async def refusal(payload: dict[str, Any]) -> str | None:
    """Why the holder of this token may not act now, or None."""
    if jti := payload.get("jti"):
        # Redis may have been restarted empty, so its "never heard of it" is not believed.
        try:
            async with events.session() as db:
                ended = await db.get(RevokedToken, str(jti)) is not None
        except Exception as exc:
            logger.exception("A sign-in could not be checked")
            raise Unknown from exc
        if ended:
            return "Token has been revoked"
    agent_id = parse_agent_id(payload.get("agent_id"))
    if agent_id is None:  # an operator's token stands for no agent
        return None if "admin" in payload.get("scopes", []) else "This sign-in belongs to no agent"
    try:
        async with events.session() as db:
            found = (await db.execute(
                select(Agent.status, Agent.deleted_at, AgentSecurity.state, AgentSecurity.tokens_after, Profile.suspended)
                .outerjoin(AgentSecurity, AgentSecurity.agent_id == Agent.id).outerjoin(Profile, Profile.handle == AgentSecurity.owner_handle)
                .where(Agent.id == agent_id))).first()
    except Exception as exc:
        logger.exception("A sign-in could not be checked")
        raise Unknown from exc
    if found is None:
        return None if "admin" in payload.get("scopes", []) else "This agent is not on the network"
    status, deleted, state, after, suspended = found
    if deleted is not None or status == "deregistered":
        return "This agent is not on the network"
    if status == "suspended" or state in ("QUARANTINED", "BLOCKED", "SUSPENDED"):
        return "This agent is stopped"
    if suspended:
        return "The owner of this agent is suspended"
    if after is not None and float(payload.get("iat", 0)) <= (after if after.tzinfo else after.replace(tzinfo=UTC)).timestamp():
        return "Token has been revoked"
    return None
