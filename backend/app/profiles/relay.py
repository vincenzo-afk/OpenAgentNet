"""Passes sealed messages between two browsers that are both connected right now.

Nothing is written down: a message goes to whoever is listening and is then gone. The browsers encrypt
it first (see frontend/src/lib/chat.ts), so what passes through here cannot be read here either.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

import asyncpg

from app.core.config import get_settings
from app.core.database import get_redis, get_session_factory

MAX_LISTENERS = 5  # open connections per profile, in this process
BACKLOG = 50  # messages one slow connection may fall behind
BEAT_SECONDS = 20  # keeps the connection open, and notices when the other side has gone
STREAM_SECONDS = 280 if get_settings().serverless else 600  # hosts end a request after five minutes; then the browser connects again, which checks its key again


class Busy(Exception):
    """This profile has too many connections open."""


class Gone(Exception):
    """The connection messages arrive on has ended. The browser connects again."""


class MemoryRelay:
    """For one process: the local preview and the tests."""

    def __init__(self) -> None:
        self._open: dict[str, set[asyncio.Queue[str]]] = {}

    async def send(self, handle: str, message: dict[str, Any]) -> int:
        return self.put(handle, json.dumps(message))

    def count(self, handle: str | None = None) -> int:
        return len(self._open.get(handle, ())) if handle else sum(map(len, self._open.values()))

    def put(self, handle: str, text: str) -> int:
        reached = 0
        for q in tuple(self._open.get(handle, ())):
            if not q.full():
                q.put_nowait(text)
                reached += 1
        return reached

    @asynccontextmanager
    async def listen(self, handle: str) -> AsyncIterator[Any]:
        here = self._open.setdefault(handle, set())
        if len(here) >= MAX_LISTENERS:
            raise Busy
        q: asyncio.Queue[str] = asyncio.Queue(BACKLOG)
        here.add(q)

        async def take(wait: float) -> str | None:
            try:
                return await asyncio.wait_for(q.get(), wait)
            except TimeoutError:
                return None

        try:
            yield take
        finally:
            here.discard(q)
            if not here and self._open.get(handle) is here:
                del self._open[handle]


class RedisRelay:
    """For several processes. Publish and subscribe only: Redis hands a message on and keeps no copy."""

    def __init__(self) -> None:
        self._count: dict[str, int] = {}

    @staticmethod
    def _channel(handle: str) -> str:
        return f"profile-chat:{handle}"

    async def send(self, handle: str, message: dict[str, Any]) -> int:
        return int(await (await get_redis()).publish(self._channel(handle), json.dumps(message)))

    @asynccontextmanager
    async def listen(self, handle: str) -> AsyncIterator[Any]:
        if self._count.get(handle, 0) >= MAX_LISTENERS:
            raise Busy
        self._count[handle] = self._count.get(handle, 0) + 1
        try:
            sub = (await get_redis()).pubsub()
            try:
                await sub.subscribe(self._channel(handle))

                async def take(wait: float) -> str | None:
                    end = asyncio.get_running_loop().time() + wait
                    while (left := end - asyncio.get_running_loop().time()) > 0:
                        got = await sub.get_message(ignore_subscribe_messages=True, timeout=left)
                        if got is not None:
                            return got["data"]
                    return None

                yield take
            finally:
                await sub.aclose()
        finally:
            self._count[handle] -= 1
            if not self._count[handle]:
                del self._count[handle]


class PostgresRelay:
    """For several processes without Redis, with what the database has anyway: NOTIFY hands a message on and keeps no copy.

    While somebody listens, this process holds one connection of its own, and on it a lock named after the profile.
    A sender counts those locks to know whether anybody is there; they vanish with the connection. The database ends a
    connection that stays silent, so a process that was put to sleep does not look as if somebody still listened.
    """

    LOCKS = 0x0A17  # the first half of the lock's number, so that no other use of locks is counted
    PIECE = 7000  # one notification carries less than 8000 bytes
    SILENT_SECONDS = 3 * BEAT_SECONDS

    def __init__(self) -> None:
        self._here = MemoryRelay()
        self._connection: Any = None
        self._changing = asyncio.Lock()
        self._pieces: dict[str, dict[int, str]] = {}
        self._spoke = 0.0
        self._leaving: set[asyncio.Task[None]] = set()

    @staticmethod
    def _name(handle: str) -> tuple[str, int]:
        digest = hashlib.sha256(handle.encode()).digest()
        return f"profile_chat_{digest.hex()[:40]}", int.from_bytes(digest[:4], signed=True)

    async def send(self, handle: str, message: dict[str, Any]) -> int:
        from sqlalchemy import text

        channel, key = self._name(handle)
        body, one = json.dumps(message), uuid.uuid4().hex
        pieces = [body[i: i + self.PIECE] for i in range(0, len(body), self.PIECE)]
        async with get_session_factory()() as db:
            there = (await db.execute(text(
                "SELECT count(*) FROM pg_locks WHERE locktype = 'advisory' AND granted AND objsubid = 2 AND classid = CAST(:c AS bigint)::oid"
                " AND objid = CAST(:k AS bigint)::oid AND database = (SELECT oid FROM pg_database WHERE datname = current_database())"),
                {"c": self.LOCKS, "k": key & 0xFFFFFFFF})).scalar_one()
            if there:
                for i, piece in enumerate(pieces):
                    await db.execute(text("SELECT pg_notify(:c, :p)"), {"c": channel, "p": f"{handle}:{one}:{i}:{len(pieces)}:{piece}"})
                await db.commit()
        return int(there)

    def _heard(self, _connection: Any, _pid: int, _channel: str, payload: str) -> None:
        handle, one, i, n, piece = payload.split(":", 4)
        parts = self._pieces.setdefault(one, {})
        parts[int(i)] = piece
        if len(parts) == int(n):  # they come in order and together, because they are sent in one transaction
            del self._pieces[one]
            self._here.put(handle, "".join(parts[j] for j in range(int(n))))

    async def _open(self) -> Any:
        if self._connection is None or self._connection.is_closed():
            url = get_settings().direct_database_url.replace("postgresql+asyncpg://", "postgresql://", 1).replace("ssl=", "sslmode=", 1)
            self._pieces.clear()
            self._connection = await asyncpg.connect(url, timeout=15, statement_cache_size=0)
            await self._connection.execute(f"SET idle_session_timeout = '{self.SILENT_SECONDS}s'")
        return self._connection

    @asynccontextmanager
    async def listen(self, handle: str) -> AsyncIterator[Any]:
        channel, key = self._name(handle)
        async with self._here.listen(handle) as take:
            async with self._changing:
                c = await self._open()
                await c.add_listener(channel, self._heard)
                await c.execute("SELECT pg_advisory_lock_shared($1::int, $2::int)", self.LOCKS, key)

            async def take_while_open(wait: float) -> str | None:
                if c.is_closed():
                    raise Gone
                text = await take(wait)
                now = asyncio.get_running_loop().time()
                if now - self._spoke > BEAT_SECONDS / 2:
                    self._spoke = now
                    async with self._changing:
                        try:
                            await c.execute("SELECT 1")
                        except (asyncpg.PostgresError, asyncpg.InterfaceError, OSError):
                            c.terminate()
                return text

            try:
                yield take_while_open
            finally:
                # A task of its own: when the browser hangs up, everything awaited here is cancelled at once.
                task = asyncio.create_task(self._leave(c, handle, channel, key))
                self._leaving.add(task)
                task.add_done_callback(self._leaving.discard)
        await asyncio.shield(task)

    async def _leave(self, c: Any, handle: str, channel: str, key: int) -> None:
        async with self._changing:
            try:
                if not c.is_closed():
                    await c.execute("SELECT pg_advisory_unlock_shared($1::int, $2::int)", self.LOCKS, key)
                    if not self._here.count(handle):
                        await c.remove_listener(channel, self._heard)
                    if not self._here.count():
                        await c.close()
            except (asyncpg.PostgresError, asyncpg.InterfaceError, OSError):
                c.terminate()


Relay = MemoryRelay | RedisRelay | PostgresRelay


async def stream(relay: Relay, handle: str) -> AsyncIterator[str]:
    """Server-sent events: one per message, and an empty comment now and then."""
    loop = asyncio.get_running_loop()
    end = loop.time() + STREAM_SECONDS
    try:
        async with relay.listen(handle) as take:
            yield "event: ready\ndata: {}\n\n"
            while (left := end - loop.time()) > 0:
                text = await take(min(BEAT_SECONDS, left))
                yield f"data: {text}\n\n" if text else ": \n\n"
    except Gone:
        return
    except Busy:
        yield "event: busy\ndata: {}\n\n"
