"""Friends: people with different accounts whose computers may give each other jobs.

One asks, the other says yes, both signed in on the website. Either ends it at any time. Being friends lets a job reach the
other's computer; whoever sits there is still asked before each one.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy import and_, delete, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.computers import computers_of, shown
from app.api.v1.profiles import Me
from app.core.clerk import InPerson
from app.core.dependencies import get_db_session
from app.models.profile import Friend, Profile

router = APIRouter(prefix="/friends", tags=["friends"])
Db = Annotated[AsyncSession, Depends(get_db_session, scope="function")]
MOST = 200


def _between(a: str, b: str) -> Any:
    return or_(and_(Friend.asker == a, Friend.other == b), and_(Friend.asker == b, Friend.other == a))


@router.get("")
async def everyone(me: Me, db: Db) -> dict[str, Any]:
    """Your friends and their computers, who asks you, whom you asked, and your own computers."""
    mine, now = me["handle"], datetime.now(UTC)
    rows = (await db.execute(select(Friend, Profile).join(Profile, Profile.handle == func.coalesce(func.nullif(Friend.asker, mine), Friend.other))
                             .where(or_(Friend.asker == mine, Friend.other == mine), Profile.hidden.is_(False)).order_by(Profile.name))).all()
    theirs = await computers_of(db, [mine, *(p.handle for f, p in rows if f.accepted_at)])
    return {"computers": [shown(a, None, now) for a in theirs.get(mine, [])],
            "items": [{"handle": p.handle, "name": p.name, "chat": p.chat_key is not None, "state": "friends" if f.accepted_at else "asked" if f.asker == mine else "asks",
                       "computers": [shown(a, None, now) for a in theirs.get(p.handle, [])]} for f, p in rows]}


@router.post("/{handle}")
async def add(handle: str, me: Me, _: InPerson, db: Db) -> dict[str, str]:
    """Ask somebody, or say yes when they asked you."""
    mine, handle = me["handle"], handle.lower()
    if me["hidden"]:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "A moderator hid this profile, so it cannot add friends")
    if handle == mine:
        raise HTTPException(status.HTTP_409_CONFLICT, "This is you")
    if (await db.execute(select(Profile.handle).where(Profile.handle == handle, Profile.hidden.is_(False), Profile.suspended.is_(False)))).scalar_one_or_none() is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Nobody here has this name")
    row = (await db.execute(select(Friend).where(_between(mine, handle)).with_for_update())).scalar_one_or_none()
    if row is None:
        if (await db.execute(select(func.count()).select_from(Friend).where(Friend.asker == mine))).scalar_one() >= MOST:
            raise HTTPException(status.HTTP_409_CONFLICT, f"You can ask {MOST} people at most. Remove somebody first")
        db.add(Friend(asker=mine, other=handle))
        try:
            await db.flush()
        except IntegrityError as exc:
            raise HTTPException(status.HTTP_409_CONFLICT, "They asked you at the same moment. Try again") from exc
        return {"state": "asked"}
    if row.accepted_at is None and row.other == mine:
        row.accepted_at = datetime.now(UTC)
        await db.flush()
    return {"state": "friends" if row.accepted_at else "asked"}


@router.delete("/{handle}", status_code=status.HTTP_204_NO_CONTENT)
async def end(handle: str, me: Me, _: InPerson, db: Db) -> Response:
    """Stop being friends, say no, or take your question back. Their computers cannot reach yours from now on."""
    await db.execute(delete(Friend).where(_between(me["handle"], handle.lower())))
    return Response(status_code=status.HTTP_204_NO_CONTENT)
