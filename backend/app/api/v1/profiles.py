"""Public profiles. Anyone can read them; the holder of a profile's key can change it.

The key is made here, shown once and stored only as a hash. There is no email or password, so a lost
key cannot be recovered.
"""

from __future__ import annotations

import uuid
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Response, status
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.dependencies import get_current_subject, get_db_session, require_scope
from app.core.identifiers import parse_agent_id
from app.profiles import rules
from app.profiles.relay import PostgresRelay, RedisRelay, stream
from app.profiles.relay import Relay as AnyRelay
from app.security import workspaces
from app.security.rules import NotAllowed
from app.profiles.stores import Doc, FileStore, Refused, SqlStore

router = APIRouter(prefix="/profiles", tags=["profiles"])
operator_router = APIRouter(prefix="/profiles", tags=["profiles"])  # needs the full server's sign-in


async def get_store(db: Annotated[AsyncSession, Depends(get_db_session, scope="function")]) -> SqlStore:
    return SqlStore(db)


Store = Annotated[SqlStore | FileStore, Depends(get_store)]
Page = Annotated[int, Query(ge=1, le=200)]


def _public(p: Doc) -> Doc:
    return {k: v for k, v in p.items() if k not in ("reports", "hidden", "suspended")}


def _brief(e: Doc) -> Doc:
    """An entry in a list: whether there is more to read, but not the text."""
    return {**{k: v for k, v in e.items() if k != "details"}, "more": bool(e.get("details"))}


async def _me(store: Store, x_profile_key: Annotated[str | None, Header(max_length=200)] = None) -> Doc:
    me = await store.by_key(rules.key_hash(x_profile_key)) if x_profile_key else None
    if me is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "This profile key is not valid")
    if me.get("suspended"):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "This profile is suspended")
    return me


Me = Annotated[Doc, Depends(_me, scope="function")]


def _refuse(exc: Refused) -> HTTPException:
    return HTTPException(status.HTTP_409_CONFLICT, str(exc))


_relay = RedisRelay() if get_settings().redis_url or get_settings().redis_cluster_urls else PostgresRelay()


def get_relay() -> AnyRelay:
    return _relay


Relay = Annotated[AnyRelay, Depends(get_relay)]


async def _mine(store: SqlStore | FileStore, me: Doc) -> dict[str, Any]:
    return {**{k: v for k, v in me.items() if k != "reports"}, "items": await store.own(me["handle"])}


@router.get("")
async def people(store: Store, q: Annotated[str, Query(max_length=80)] = "", page: Page = 1) -> dict[str, Any]:
    """Everyone with a profile, newest first."""
    rows, total = await store.people(q, 24, (page - 1) * 24)
    return {"items": [_public(p) for p in rows], "total": total, "page": page, "per_page": 24}


@router.get("/entries")
async def entries(store: Store, q: Annotated[str, Query(max_length=80)] = "", kind: Annotated[str | None, Query(max_length=40)] = None,
                  handles: Annotated[str | None, Query(max_length=4000, description="Only from these people, comma-separated")] = None,
                  page: Page = 1) -> dict[str, Any]:
    """What people published, newest first."""
    chosen = None if handles is None else [h for h in handles.lower().split(",") if h][:200]
    rows, total = await store.entries(handles=chosen, q=q, kind=kind, limit=24, offset=(page - 1) * 24)
    return {"items": [_brief(e) for e in rows], "total": total, "page": page, "per_page": 24, "kinds": {**rules.KINDS, rules.NETWORK: "Network agent"}}


@router.get("/entries/{entry_id}")
async def entry(entry_id: uuid.UUID, store: Store) -> Doc:
    """One published thing with its full text."""
    e = await store.entry(str(entry_id))
    if e is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "This is no longer published")
    return e


@router.post("", status_code=status.HTTP_201_CREATED)
async def create(body: rules.ProfileNew, store: Store) -> dict[str, Any]:
    key = rules.new_key()
    try:
        made = await store.create(body.model_dump(), rules.key_hash(key))
    except Refused as exc:
        raise _refuse(exc) from exc
    return {"profile": await _mine(store, made), "key": key}


@router.get("/me")
async def me(me: Me, store: Store) -> dict[str, Any]:
    return await _mine(store, me)


@router.put("/me")
async def edit(body: rules.ProfileEdit, me: Me, store: Store) -> dict[str, Any]:
    return await _mine(store, await store.update(me["handle"], body.model_dump()))


@router.delete("/me", status_code=status.HTTP_204_NO_CONTENT)
async def remove(me: Me, store: Store) -> Response:
    if me["hidden"]:  # otherwise the name could be taken again at once
        raise HTTPException(status.HTTP_403_FORBIDDEN, "A moderator hid this profile, so it cannot be deleted here")
    await store.remove(me["handle"])
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/me/key")
async def new_key(me: Me, store: Store) -> dict[str, str]:
    """Replace the key, for when the old one was seen by someone else. The old one stops working at once."""
    key = rules.new_key()
    await store.update(me["handle"], {"key_hash": rules.key_hash(key)})
    return {"key": key}


@router.post("/me/entries", status_code=status.HTTP_201_CREATED)
async def publish(body: rules.Entry, me: Me, store: Store) -> Doc:
    try:
        return await store.add(me["handle"], body.model_dump())
    except Refused as exc:
        raise _refuse(exc) from exc


@router.put("/me/entries/{entry_id}")
async def change(entry_id: uuid.UUID, body: rules.Entry, me: Me, store: Store) -> Doc:
    try:
        return await store.change(me["handle"], str(entry_id), body.model_dump())
    except Refused as exc:
        raise _refuse(exc) from exc


@router.delete("/me/entries/{entry_id}", status_code=status.HTTP_204_NO_CONTENT)
async def unpublish(entry_id: uuid.UUID, me: Me, store: Store) -> Response:
    try:
        await store.drop(me["handle"], str(entry_id))
    except Refused as exc:
        raise _refuse(exc) from exc
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.put("/me/chat-key")
async def chat_key(body: rules.ChatKey, me: Me, store: Store) -> dict[str, str | None]:
    """Turn messages on with the public key of this browser, or off with none. The private half never comes here."""
    await store.update(me["handle"], {"chat_key": body.key})
    return {"key": body.key}


@router.get("/messages/stream", response_class=StreamingResponse)
async def listen(me: Me, relay: Relay) -> StreamingResponse:
    """Messages for this profile as they pass by (server-sent events). Ends after ten minutes; connect again."""
    return StreamingResponse(stream(relay, me["handle"]), media_type="text/event-stream",
                             headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"})


@router.post("/messages/{handle}", status_code=status.HTTP_202_ACCEPTED)
async def pass_on(handle: str, body: rules.Sealed, me: Me, store: Store, relay: Relay) -> dict[str, int]:
    """Hand a sealed message to the other person if they are connected now. It is never stored: with
    ``reached`` 0 nobody got it, and the sender's browser keeps it and tries again."""
    if me["hidden"]:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "A moderator hid this profile, so it cannot send messages")
    if not me["chat_key"]:
        raise HTTPException(status.HTTP_409_CONFLICT, "Turn on messages first")
    to = await _shown(store, handle)
    if not to["chat_key"] or to["handle"] == me["handle"]:
        raise HTTPException(status.HTTP_409_CONFLICT, "This person does not receive messages")
    return {"reached": await relay.send(to["handle"], {"from": me["handle"], **body.model_dump()})}


async def _shown(store: SqlStore | FileStore, handle: str) -> Doc:
    p = await store.get(handle.lower())
    if p is None or p["hidden"]:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Profile not found")
    return p


@router.post("/{handle}/report", status_code=status.HTTP_202_ACCEPTED)
async def report(handle: str, body: rules.Report, store: Store) -> dict[str, str]:
    """Tell the moderators about a profile. The reason is not shown to anyone else."""
    await store.report((await _shown(store, handle))["handle"], body.reason)
    return {"status": "received"}


@operator_router.post("/me/network-agent", status_code=status.HTTP_201_CREATED)
async def link_agent(me: Me, store: Store, agent: Annotated[dict, Depends(get_current_subject)]) -> Doc:
    """Show a network agent on the profile. It takes the agent's own token, so nobody can claim another's."""
    agent_id = parse_agent_id(agent.get("agent_id"))
    if agent_id is None:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Sign in as the agent first")
    try:
        made = await store.link_agent(me["handle"], agent_id)
        await workspaces.claim(store.db, me["handle"], agent_id)  # the key and the agent's own sign-in together prove who owns it
        return made
    except Refused as exc:
        raise _refuse(exc) from exc
    except NotAllowed as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc


Moderator = Annotated[dict, Depends(require_scope("catalogue:moderate"))]


@operator_router.get("/moderation/queue")
async def queue(_: Moderator, store: Store) -> dict[str, Any]:
    return {"items": [{**p, "items": await store.own(p["handle"])} for p in await store.reported()]}


class Decision(BaseModel):
    hidden: bool


@operator_router.post("/moderation/{handle}")
async def decide(handle: str, body: Decision, _: Moderator, store: Store) -> Doc:
    """Hide a profile and all it published, or show it. Either way its reports are settled."""
    if await store.get(handle) is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Profile not found")
    return await store.update(handle, {"hidden": body.hidden, "reports": []})


@router.get("/{handle}")
async def one(handle: str, store: Store) -> dict[str, Any]:
    p = await _shown(store, handle)
    items, total = await store.entries(handles=[p["handle"]], limit=rules.MAX_ENTRIES)
    return {**_public(p), "items": [_brief(e) for e in items], "total": total}
