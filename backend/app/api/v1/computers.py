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
from pydantic import BaseModel, Field, StringConstraints
from sqlalchemy import case, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from app.api.v1.profiles import Me
from app.core.clerk import USER, Caller, InPerson
from app.core.config import get_settings
from app.core.dependencies import get_current_subject, get_db_session
from app.core.identifiers import parse_agent_id
from app.models.agent import Agent
from app.models.profile import Friend, MeshMember, Profile
from app.models.security import AgentSecurity
from app.models.task import Task
from app.security.engine import IS_COMPUTER
from app.services.messaging import MessagingService

router = APIRouter(prefix="/computers", tags=["computers"])
FOR = "oan-computer"  # no other part of the server accepts a token made out to this
LASTS = timedelta(minutes=5)
ONLINE = timedelta(minutes=2, seconds=30)


class ThroughPass(Caller):
    """A person whose computer joins because they said yes to it."""


class Job(BaseModel):
    task: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=20_000)]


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


@router.get("/jobs")
async def jobs(me: Me, _: InPerson, db: Annotated[AsyncSession, Depends(get_db_session, scope="function")]) -> dict[str, Any]:
    """The last jobs your computers were given or gave, with the answers to those you gave."""
    mine = me["handle"]
    a, b, sender, target = aliased(AgentSecurity), aliased(AgentSecurity), aliased(Agent), aliased(Agent)
    rows = (await db.execute(select(Task, a.owner_handle, b.owner_handle, sender, target).join(sender, sender.id == Task.from_agent_id).join(target, target.id == Task.to_agent_id)
                             .join(a, a.agent_id == Task.from_agent_id).join(b, b.agent_id == Task.to_agent_id)
                             .where(or_(a.owner_handle == mine, b.owner_handle == mine), Task.capability_name == "do-task").order_by(Task.created_at.desc()).limit(20))).all()
    out = []
    for t, giver, taker, s, to in rows:
        result = t.result if isinstance(t.result, dict) else {}
        out.append({"id": str(t.id), "task": str(((t.payload or {}).get("payload") or {}).get("task") or "")[:2000], "status": t.status, "at": t.created_at.isoformat(),
                    "from": giver, "to": taker, "to_computer": to.display_name or to.name, "from_computer": None if s.id == to.id else s.display_name or s.name,
                    "answer": result.get("answer") if giver == mine else None, "error": t.error_message if giver == mine else None})
    return {"items": out}


@router.post("/{agent_id}/jobs", status_code=status.HTTP_202_ACCEPTED)
async def give_job(agent_id: uuid.UUID, body: Job, me: Me, _: InPerson, db: Annotated[AsyncSession, Depends(get_db_session, scope="function")]) -> dict[str, str]:
    """Give a computer a job from the website: your own, or one of a friend or a mesh. It is asked about there like any other."""
    now = datetime.now(UTC)
    own = (await computers_of(db, [me["handle"]])).get(me["handle"], [])
    to = next((a for a in own if a.id == agent_id), None)
    sender = to
    if to is None:
        # Somebody else's computer hears from one of yours. Whether it may is decided where every message is checked.
        to = next((a for some in (await computers_of(db, await connected_to(db, me["handle"]))).values() for a in some if a.id == agent_id), None)
        if to is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "You cannot reach this computer")
        if not own:
            raise HTTPException(status.HTTP_409_CONFLICT, "Connect a computer of your own first")
        sender = own[-1]
    if not shown(to, None, now)["online"]:
        raise HTTPException(status.HTTP_409_CONFLICT, f"{to.display_name or to.name} is away. Its owner has to run the connect command there")
    envelope = {"message_id": str(uuid.uuid4()), "to": str(to.id), "task": {"name": "do-task", "payload": {"task": body.task}}, "ttl_seconds": 900}
    try:
        await MessagingService().send_message(db, envelope, str(sender.id))
    except ValueError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc
    return {"id": envelope["message_id"]}


@router.get("")
async def mine(db: Annotated[AsyncSession, Depends(get_db_session, scope="function")], agent: Annotated[dict, Depends(get_current_subject)]) -> dict[str, Any]:
    """The computers and agents of the same owner, and the computers of the owner's friends and meshes. Asking also tells the others that this one is here."""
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
    names = await connected_to(db, owner)
    theirs = await computers_of(db, names)
    return {"items": [shown(a, me, now) for a in rows],
            "friends": [{**shown(a, me, now), "owner": handle, "owner_name": names[handle]} for handle, own in theirs.items() for a in own]}


async def connected_to(db: AsyncSession, owner: str) -> dict[str, str]:
    """Friends of a person, and everybody in the same meshes: handle -> name."""
    ones, others = aliased(MeshMember), aliased(MeshMember)
    friends = select(case((Friend.asker == owner, Friend.other), else_=Friend.asker)).where(or_(Friend.asker == owner, Friend.other == owner), Friend.accepted_at.is_not(None))
    mesh = select(others.handle).join(ones, ones.mesh_id == others.mesh_id).where(ones.handle == owner)
    return dict((await db.execute(select(Profile.handle, Profile.name).where(or_(Profile.handle.in_(friends), Profile.handle.in_(mesh)), Profile.handle != owner,
                                                                         Profile.suspended.is_(False)).order_by(Profile.name))).tuples().all())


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
