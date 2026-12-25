"""Passes sealed messages between two browsers that are both connected right now.

Nothing is written down: a message goes to whoever is listening and is then gone. The browsers encrypt
it first (see frontend/src/lib/chat.ts), so what passes through here cannot be read here either.
"""

from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

from app.core.config import get_settings
from app.core.database import get_redis

MAX_LISTENERS = 5  # open connections per profile, in this process
BACKLOG = 50  # messages one slow connection may fall behind
BEAT_SECONDS = 20  # keeps the connection open, and notices when the other side has gone
STREAM_SECONDS = 280 if get_settings().serverless else 600  # hosts end a request after five minutes; then the browser connects again, which checks its key again


class Busy(Exception):
    """This profile has too many connections open."""


class MemoryRelay:
    """For one process: the local preview and the tests."""

    def __init__(self) -> None:
        self._open: dict[str, set[asyncio.Queue[str]]] = {}

    async def send(self, handle: str, message: dict[str, Any]) -> int:
        reached, text = 0, json.dumps(message)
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


async def stream(relay: MemoryRelay | RedisRelay, handle: str) -> AsyncIterator[str]:
    """Server-sent events: one per message, and an empty comment now and then."""
    loop = asyncio.get_running_loop()
    end = loop.time() + STREAM_SECONDS
    try:
        async with relay.listen(handle) as take:
            yield "event: ready\ndata: {}\n\n"
            while (left := end - loop.time()) > 0:
                text = await take(min(BEAT_SECONDS, left))
                yield f"data: {text}\n\n" if text else ": \n\n"
    except Busy:
        yield "event: busy\ndata: {}\n\n"
