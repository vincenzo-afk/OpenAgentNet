"""The whole server on a real database: people signed in, agents with tokens, requests over HTTP.

With PostgreSQL there (always in CI) every run gets a schema of its own, dropped afterwards. Without it, SQLite in
memory stands in. Its one connection cannot hold two transactions, so what the security record saved on its own is
written again after a request is undone; that is what a second connection does for real.
"""

from __future__ import annotations

import contextlib
import os
import uuid
from dataclasses import dataclass
from typing import Any

import pytest
import sqlalchemy as sa
from httpx import ASGITransport, AsyncClient
from sqlalchemy.dialects.postgresql import ARRAY, INET, JSONB
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.orm import Session
from sqlalchemy.pool import NullPool, StaticPool

import app.models  # noqa: F401 - registers the tables
from app.core.config import get_settings
from app.core.database import get_redis  # noqa: F401
from app.core.dependencies import get_db_session
from app.core.security import create_access_token
from app.main import app as server
from app.models.agent import Agent
from app.models.base import Base
from app.models.profile import Profile
from app.models.security import AgentSecurity, SecurityEvent
from app.security import events
from tests.people import as_person, clerk_knows_everyone, user_id

compiles(JSONB, "sqlite")(lambda *_, **__: "JSON")
compiles(INET, "sqlite")(lambda *_, **__: "TEXT")
TABLES = [t for n, t in Base.metadata.tables.items() if n.split("_")[0] not in ("catalogue", "arena", "research", "resource", "metric", "prompts", "prompt",
                                                                              "hackathons", "subscribers", "model", "announcements", "push")]


class Sync:
    """An AsyncSession's methods on an ordinary one."""

    def __init__(self, s: Session) -> None:
        self.s = s

    def __getattr__(self, name: str) -> Any:
        method = getattr(self.s, name)
        if name in ("add", "add_all", "get_bind", "expire_all", "expunge_all"):
            return method

        async def call(*a: Any, **k: Any) -> Any:
            return method(*a, **k)

        return call

    @contextlib.asynccontextmanager
    async def begin_nested(self):
        with self.s.begin_nested():
            yield

    async def __aenter__(self) -> "Sync":
        return self

    async def __aexit__(self, *_: Any) -> None:
        self.s.close()


class Lite:
    postgres = False

    def __init__(self) -> None:
        self.engine = sa.create_engine("sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False})
        self.saved: list[tuple[str, Any]] = []
        self.own = 0
        sa.event.listen(self.engine, "connect", lambda c, _: setattr(c, "isolation_level", None))
        sa.event.listen(self.engine, "after_cursor_execute", self._log)
        self.types = [(c, c.type) for t in TABLES for c in t.columns if isinstance(c.type, (ARRAY, sa.BigInteger)) or c.type.__class__.__name__ == "VECTOR"]
        for c, kind in self.types:
            c.type = sa.Integer() if isinstance(kind, sa.BigInteger) else sa.JSON()
        Base.metadata.create_all(self.engine, TABLES)
        self.conn = self.engine.connect()
        self.conn.exec_driver_sql("PRAGMA foreign_keys=ON")
        self.conn.commit()

    def _log(self, _c: Any, _cur: Any, sql: str, params: Any, _ctx: Any, many: bool) -> None:
        if self.own and sql.lstrip()[:6].upper() in ("INSERT", "UPDATE", "DELETE"):
            self.saved.append((sql, params))

    @contextlib.asynccontextmanager
    async def request(self):
        self.saved = []
        self.conn.exec_driver_sql("BEGIN")
        s = Session(self.conn, expire_on_commit=False, join_transaction_mode="rollback_only")
        s.commit = s.flush  # type: ignore[method-assign] - kept or undone at the end of the request
        try:
            yield Sync(s)
            s.flush()
            self.conn.exec_driver_sql("COMMIT")
        except BaseException:
            with contextlib.suppress(sa.exc.OperationalError):  # a failed statement ended it already
                self.conn.exec_driver_sql("ROLLBACK")
            for sql, params in self.saved:
                self.conn.exec_driver_sql(sql, params)
            raise
        finally:
            s.expunge_all()

    @contextlib.asynccontextmanager
    async def alone(self):
        s = Session(self.conn, expire_on_commit=False, join_transaction_mode="rollback_only")
        s.commit = s.flush  # type: ignore[method-assign]
        self.own += 1
        try:
            yield Sync(s)
        finally:
            self.own -= 1
            s.expunge_all()

    async def close(self) -> None:
        self.conn.close()
        self.engine.dispose()
        for c, kind in self.types:
            c.type = kind


class Post:
    postgres = True

    def __init__(self, engine: Any, schema: str) -> None:
        self.engine, self.schema = engine, schema

    @contextlib.asynccontextmanager
    async def request(self):
        async with AsyncSession(self.engine, expire_on_commit=False) as s:
            try:
                yield s
                await s.commit()
            except BaseException:
                await s.rollback()
                raise

    @contextlib.asynccontextmanager
    async def alone(self):
        async with AsyncSession(self.engine, expire_on_commit=False) as s:
            yield s

    async def close(self) -> None:
        async with self.engine.begin() as c:
            await c.execute(sa.text(f'DROP SCHEMA "{self.schema}" CASCADE'))
        await self.engine.dispose()


_absent = False


async def _database() -> Lite | Post:
    global _absent
    if _absent:
        return Lite()
    schema = f"sectest_{uuid.uuid4().hex[:12]}"
    engine = create_async_engine(get_settings().database_url, poolclass=NullPool, connect_args={"timeout": 3, "server_settings": {"search_path": f"{schema},public"}})
    try:
        async with engine.begin() as c:
            await c.execute(sa.text(f'CREATE SCHEMA "{schema}"'))
            # Named with the schema: an unqualified check would find the migrated tables in "public".
            await c.run_sync(lambda sync: Base.metadata.create_all(sync, TABLES, checkfirst=False))
    except Exception:
        await engine.dispose()
        if os.environ.get("CI"):
            raise
        _absent = True  # looked once; the other tests need not wait for it again
        return Lite()
    return Post(engine, schema)


@dataclass
class Person:
    handle: str
    net: "Net"

    @property
    def headers(self) -> dict[str, str]:
        return as_person(self.handle)

    async def ask(self, method: str, path: str, body: Any = None, code: int | None = None) -> Any:
        return await self.net.ask(method, f"/security{path}", body, self.headers, code)


@dataclass
class Bot:
    id: uuid.UUID
    net: "Net"
    issued: Any = None

    @property
    def headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self.token}"}

    @property
    def token(self) -> str:
        return create_access_token(f"did:iap:{self.id}", ["agent:all"], {"agent_id": str(self.id)})

    async def ask(self, method: str, path: str, body: Any = None, code: int | None = None, headers: dict[str, str] | None = None) -> Any:
        return await self.net.ask(method, path, body, headers or self.headers, code)

    async def send(self, to: "Bot", text: Any = "hello", capability: str = "sum", code: int | None = None, **more: Any) -> Any:
        payload = text if isinstance(text, dict) else {"text": text}
        return await self.ask("POST", "/tasks", {"executor_id": str(to.id), "capability_slug": capability, "payload": payload, **more}, code)

    async def inbox(self) -> list[dict[str, Any]]:
        return (await self.ask("GET", "/tasks/inbox?limit=20", code=200))["items"]


class Net:
    """The network, as seen from outside, and a way to look straight into the database."""

    def __init__(self, base: Lite | Post, http: AsyncClient) -> None:
        self.base, self.http, self.postgres = base, http, base.postgres

    async def ask(self, method: str, path: str, body: Any, headers: dict[str, str], code: int | None = None) -> Any:
        r = await self.http.request(method, f"/v1{path}", json=body, headers=headers)
        if code is not None:
            assert r.status_code == code, f"{method} {path}: {r.status_code} {r.text[:400]}"
        if r.status_code == 204 or "json" not in r.headers.get("content-type", ""):
            return r.text
        return r.json()

    async def rows(self, q: Any) -> list[Any]:
        async with self.base.request() as db:
            return list((await db.execute(q)).scalars())

    async def run(self, work: Any) -> Any:
        async with self.base.request() as db:
            return await work(db)

    async def person(self, handle: str) -> Person:
        async with self.base.request() as db:
            db.add(Profile(handle=handle, name=handle.title(), bio="", clerk_id=user_id(handle)))
        return Person(handle, self)

    async def bot(self, name: str, owner: Person | None = None, workspace: str | None = None, access: str = "open", offers: tuple[str, ...] = ("sum",)) -> Bot:
        agent_id = uuid.uuid4()
        async with self.base.request() as db:
            db.add(Agent(id=agent_id, did=f"did:iap:{agent_id}", name=name, version="1", owner_id=uuid.uuid4(), owner_type="user", endpoint="inbox:",
                         public_key=f"k-{agent_id}", key_id="k", tags=[], capabilities=[{"name": n, "description": n, "input_schema": {}, "output_schema": {}} for n in offers]))
            await db.flush()
            if owner or workspace or access != "open":
                db.add(AgentSecurity(agent_id=agent_id, owner_handle=owner.handle if owner else None, workspace_id=uuid.UUID(workspace) if workspace else None, access=access))
        return Bot(agent_id, self)

    async def events(self, **match: Any) -> list[SecurityEvent]:
        q = sa.select(SecurityEvent).order_by(SecurityEvent.at)
        return await self.rows(q.where(*(getattr(SecurityEvent, k) == (str(v) if v is not None else None) for k, v in match.items())))

    def admin(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {create_access_token('operator', ['admin'])}"}


@pytest.fixture
async def net(monkeypatch: pytest.MonkeyPatch):
    base = await _database()
    clerk_knows_everyone(monkeypatch)

    async def database():
        async with base.request() as db:
            yield db

    async def nothing(*_: Any, **__: Any) -> Any:
        raise ConnectionError("no Redis in these tests")

    monkeypatch.setattr(events, "session", base.alone)
    monkeypatch.setitem(server.dependency_overrides, get_db_session, database)
    # Redis is gone for all of them: nothing here may depend on it to keep someone out.
    for place in ("app.core.database.get_redis", "app.core.rate_limit.get_redis", "app.core.anomaly.get_redis", "app.core.capability_index.get_redis"):
        monkeypatch.setattr(place, nothing)
    monkeypatch.setattr("app.core.rate_limit._count_here", lambda *_: (0, 1))  # its own test is in tests/unit/test_hosting.py
    async with AsyncClient(transport=ASGITransport(app=server), base_url="http://test") as http:
        yield Net(base, http)
    await base.close()
