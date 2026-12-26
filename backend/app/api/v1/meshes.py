"""Meshes: a group whose computers all work for each other, in every direction.

Somebody makes one and sends its link. Whoever opens it signed in and says yes is in, and sees who else is. Everybody can
leave, the maker can take people out and change the link. Before each job from somebody else the person at the computer is asked.
"""

from __future__ import annotations

import secrets
import uuid
from datetime import UTC, datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Response, status
from pydantic import BaseModel, Field, StringConstraints
from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.computers import computers_of, connected_to, shown
from app.api.v1.profiles import Me
from app.core.clerk import InPerson
from app.core.dependencies import get_db_session
from app.models.profile import Mesh, MeshMember, Profile

router = APIRouter(prefix="/meshes", tags=["meshes"])
Db = Annotated[AsyncSession, Depends(get_db_session, scope="function")]
MOST, MOST_PEOPLE = 20, 50


class New(BaseModel):
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=40)]


class Invited(BaseModel):
    code: Annotated[str, Field(pattern=r"^[\w-]{20,40}$")]


async def _members(db: AsyncSession, ids: list[uuid.UUID]) -> dict[uuid.UUID, list[dict[str, str]]]:
    out: dict[uuid.UUID, list[dict[str, str]]] = {i: [] for i in ids}
    for mesh, handle, name in (await db.execute(select(MeshMember.mesh_id, Profile.handle, Profile.name).join(Profile, Profile.handle == MeshMember.handle)
                                                .where(MeshMember.mesh_id.in_(ids)).order_by(MeshMember.created_at))).all():
        out[mesh].append({"handle": handle, "name": name})
    return out


@router.get("")
async def everything(me: Me, _: InPerson, db: Db) -> dict[str, Any]:
    """Every computer you can reach, yours first, and the meshes you are in."""
    mine, now = me["handle"], datetime.now(UTC)
    names = await connected_to(db, mine)
    every = await computers_of(db, [mine, *names])
    found = (await db.execute(select(Mesh).join(MeshMember, MeshMember.mesh_id == Mesh.id).where(MeshMember.handle == mine).order_by(Mesh.created_at))).scalars().all()
    people = await _members(db, [m.id for m in found])
    return {"me": mine, "computers": [{**shown(a, None, now), "owner": h, "owner_name": me["name"] if h == mine else names[h]} for h in (mine, *names) for a in every.get(h, [])],
            "meshes": [{"id": str(m.id), "name": m.name, "owner": m.owner, "code": m.code if m.owner == mine else None, "members": people[m.id]} for m in found]}


@router.post("", status_code=status.HTTP_201_CREATED)
async def make(body: New, me: Me, _: InPerson, db: Db) -> dict[str, str]:
    if me["hidden"]:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "A moderator hid this profile, so it cannot make a mesh")
    if (await db.execute(select(func.count()).select_from(Mesh).where(Mesh.owner == me["handle"]))).scalar_one() >= MOST:
        raise HTTPException(status.HTTP_409_CONFLICT, f"You can have {MOST} meshes at most. Remove one first")
    m = Mesh(name=body.name, owner=me["handle"], code=secrets.token_urlsafe(18))
    db.add(m)
    await db.flush()
    db.add(MeshMember(mesh_id=m.id, handle=me["handle"]))
    await db.flush()
    return {"id": str(m.id), "code": m.code}


async def _invited(db: AsyncSession, code: str, lock: bool = False) -> Mesh:
    q = select(Mesh).join(Profile, Profile.handle == Mesh.owner).where(Mesh.code == code, Profile.hidden.is_(False), Profile.suspended.is_(False))
    m = (await db.execute(q.with_for_update(of=Mesh) if lock else q)).scalar_one_or_none()
    if m is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "This link no longer works. Ask for a new one")
    return m


@router.post("/look")
async def look(body: Invited, me: Me, _: InPerson, db: Db) -> dict[str, Any]:
    """Who is in the mesh of a link, before you say yes."""
    m = await _invited(db, body.code)
    people = (await _members(db, [m.id]))[m.id]
    return {"id": str(m.id), "name": m.name, "owner": m.owner, "members": people, "in": any(p["handle"] == me["handle"] for p in people)}


@router.post("/join")
async def join(body: Invited, me: Me, _: InPerson, db: Db) -> dict[str, str]:
    m = await _invited(db, body.code, lock=True)  # one after the other, so that the count holds
    people = (await _members(db, [m.id]))[m.id]
    if all(p["handle"] != me["handle"] for p in people):
        if len(people) >= MOST_PEOPLE:
            raise HTTPException(status.HTTP_409_CONFLICT, f"This mesh is full: {MOST_PEOPLE} people at most")
        db.add(MeshMember(mesh_id=m.id, handle=me["handle"]))
        try:
            await db.flush()
        except IntegrityError as exc:
            raise HTTPException(status.HTTP_409_CONFLICT, "Try again") from exc
    return {"id": str(m.id)}


async def _own(db: AsyncSession, mesh_id: uuid.UUID, handle: str) -> Mesh:
    m = (await db.execute(select(Mesh).where(Mesh.id == mesh_id, Mesh.owner == handle))).scalar_one_or_none()
    if m is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "This is not a mesh of yours")
    return m


@router.post("/{mesh_id}/code")
async def new_link(mesh_id: uuid.UUID, me: Me, _: InPerson, db: Db) -> dict[str, str]:
    """A new link. The old one stops working; who is in stays in."""
    m = await _own(db, mesh_id, me["handle"])
    m.code = secrets.token_urlsafe(18)
    await db.flush()
    return {"code": m.code}


@router.delete("/{mesh_id}/members/{handle}", status_code=status.HTTP_204_NO_CONTENT)
async def leave(mesh_id: uuid.UUID, handle: str, me: Me, _: InPerson, db: Db) -> Response:
    """Leave, or take somebody out of your own mesh. When its maker leaves, the mesh ends."""
    handle = handle.lower()
    if handle != me["handle"]:
        m = await _own(db, mesh_id, me["handle"])
        m.code = secrets.token_urlsafe(18)  # or they would come back by the old link
        await db.flush()
    await db.execute(delete(Mesh).where(Mesh.id == mesh_id, Mesh.owner == handle))
    await db.execute(delete(MeshMember).where(MeshMember.mesh_id == mesh_id, MeshMember.handle == handle))
    return Response(status_code=status.HTTP_204_NO_CONTENT)
