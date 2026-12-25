"""The tests here use hand-made databases that only know the rows they were given.

For those, sign-ins stand and the permission check is told that both agents are ordinary, open agents; its rules still run on that. What it
does with real agents, owners, workspaces and records is tested on a whole database in tests/security.
"""

from __future__ import annotations

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.security import engine, events, identity
from app.security.rules import Facts


@pytest.fixture(autouse=True)
def plain_agents(monkeypatch: pytest.MonkeyPatch) -> None:
    real_facts, real_granted = engine.facts, engine.granted

    async def facts(db, ids):
        return await real_facts(db, ids) if isinstance(db, AsyncSession) else {i: Facts(id=i) for i in set(ids)}

    async def granted(db, *args):
        return await real_granted(db, *args) if isinstance(db, AsyncSession) else False

    async def record(**_):
        return "not-saved"

    async def good(_payload):
        return None

    monkeypatch.setattr(identity, "refusal", good)
    monkeypatch.setattr(engine, "facts", facts)
    monkeypatch.setattr(engine, "granted", granted)
    monkeypatch.setattr(events, "record", record)
