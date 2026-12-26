"""Connecting a person's own computers with one command.

The program on the computer makes a key and opens the website. The person, signed in there, says yes, and the website hands a pass
back to that same computer (to an address only it can reach). The pass lasts five minutes and works only together with the
computer's key, so nobody else can use it. Nothing about it is stored.
"""

from __future__ import annotations

import uuid
from collections.abc import Iterable
from datetime import UTC, datetime, timedelta
from typing import Annotated, Any

import jwt
from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.profiles import Me
from app.core.clerk import USER, Caller, InPerson
from app.core.config import get_settings
from app.core.dependencies import get_current_subject, get_db_session
from app.core.identifiers import parse_agent_id
from app.models.agent import Agent
from app.models.profile import Friend, Profile
from app.models.security import AgentSecurity
from app.security.engine import IS_COMPUTER

router = APIRouter(prefix="/computers", tags=["computers"])
FOR = "oan-computer"  # no other part of the server accepts a token made out to this
LASTS = timedelta(minutes=5)
ONLINE = timedelta(minutes=2, seconds=30)


class ThroughPass(Caller):
    """A person whose computer joins because they said yes to it."""


class Computer(BaseModel):
    key: Annotated[str, Field(pattern=r"^ed25519:[A-Za-z0-9+/]{43}=$", description="The computer's public key")]


@router.post("/pass")
async def make_pass(body: Computer, person: InPerson, _me: Me) -> dict[str, Any]:
    """Say yes to one computer. Only somebody signed in on the website can, not their AI."""
    s = get_settings()
    said = {"aud": FOR, "sub": person.id, "key": body.key, "exp": datetime.now(UTC) + LASTS}
    return {"pass": jwt.encode(said, s.jwt_private_key, algorithm=s.jwt_algorithm), "seconds": int(LASTS.total_seconds())}


def said_yes(token: str) -> dict[str, Any] | None:
    """What a pass of ours says, or None when it is none."""
    s = get_settings()
    try:
        said = jwt.decode(token, s.jwt_public_key, algorithms=[s.jwt_algorithm], audience=FOR, options={"require": ["exp", "sub", "aud"]})
    except jwt.PyJWTError:
        return None
    return said if USER.fullmatch(str(said["sub"])) else None


def read_pass(token: str, public_key: Any) -> ThroughPass | None:
    """Who said yes to the computer with this key, or None when this is no pass for it."""
    said = said_yes(token)
    return ThroughPass(said["sub"], True) if said and said.get("key") == public_key else None


@router.get("")
async def mine(db: Annotated[AsyncSession, Depends(get_db_session, scope="function")], agent: Annotated[dict, Depends(get_current_subject)]) -> dict[str, Any]:
    """The computers and agents of the same owner, and the computers of the owner's friends. Asking also tells the others that this one is here."""
    me = parse_agent_id(agent.get("agent_id", ""))
    owner = (await db.execute(select(AgentSecurity.owner_handle).where(AgentSecurity.agent_id == me))).scalar_one_or_none()
    if me is None or owner is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "This computer belongs to nobody yet")
    now = datetime.now(UTC)
    rows = (await db.execute(select(Agent).join(AgentSecurity, AgentSecurity.agent_id == Agent.id)
                             .where(AgentSecurity.owner_handle == owner, Agent.deleted_at.is_(None)).order_by(Agent.created_at).limit(200))).scalars().all()
    for a in rows:
        if a.id == me:
            a.last_seen_at = now
    await db.flush()
    names = dict((await db.execute(select(Profile.handle, Profile.name).join(Friend, or_(Friend.asker == Profile.handle, Friend.other == Profile.handle))
                                   .where(or_(Friend.asker == owner, Friend.other == owner), Friend.accepted_at.is_not(None), Profile.handle != owner,
                                          Profile.suspended.is_(False)))).tuples().all())
    theirs = await computers_of(db, names)
    return {"items": [shown(a, me, now) for a in rows],
            "friends": [{**shown(a, me, now), "owner": handle, "owner_name": names[handle]} for handle, own in theirs.items() for a in own]}


async def computers_of(db: AsyncSession, handles: Iterable[str]) -> dict[str, list[Agent]]:
    """The computers people joined with the connect command. Their other agents are not among them."""
    out: dict[str, list[Agent]] = {}
    for owner, a in (await db.execute(select(AgentSecurity.owner_handle, Agent).join(Agent, Agent.id == AgentSecurity.agent_id).where(
            AgentSecurity.owner_handle.in_(list(handles)), IS_COMPUTER, Agent.deleted_at.is_(None)).order_by(Agent.created_at).limit(1000))).all():
        out.setdefault(owner, []).append(a)
    return out


def shown(a: Agent, me: uuid.UUID | None, now: datetime) -> dict[str, Any]:
    seen = a.last_seen_at.replace(tzinfo=a.last_seen_at.tzinfo or UTC) if a.last_seen_at else None
    return {"agent_id": str(a.id), "name": a.display_name or a.name, "this": a.id == me, "online": bool(seen and now - seen < ONLINE),
            "last_seen_at": seen.isoformat() if seen else None, "can": [c["name"] for c in a.capabilities or [] if isinstance(c, dict) and c.get("name")]}
