"""Profiles on a real PostgreSQL. Skipped when there is none; nothing is kept afterwards."""

from __future__ import annotations

import uuid

import pytest
from sqlalchemy import select

from app.models.agent import Agent
from app.profiles.stores import Refused, SqlStore
from tests.integration.test_catalogue_filters import db  # noqa: F401 - the fixture

ENTRY = {"kind": "agents", "name": "Mail sorter", "summary": "Sorts your 100% full inbox.", "url": "https://example.com/mail",
         "repo": None, "tags": ["mail"]}


async def _agent(db) -> Agent:  # noqa: F811
    a = Agent(did=f"did:key:{uuid.uuid4()}", name="linked", display_name="Linked agent", version="1", description="On the network",
              owner_id=uuid.uuid4(), owner_type="user", endpoint="inbox:", public_key="k", key_id="k", capabilities=[], tags=["a"])
    db.add(a)
    await db.flush()
    return a


async def test_publish_find_change_and_delete(db):  # noqa: F811
    store = SqlStore(db)
    await store.create({"handle": "zz-ada", "name": "Ada"}, "h1")
    with pytest.raises(Refused, match="taken"):
        await store.create({"handle": "zz-ada", "name": "Other"}, "h2")
    with pytest.raises(Refused, match="already have"):
        await store.create({"handle": "zz-two", "name": "Second"}, "h1")
    made = await store.add("zz-ada", ENTRY)
    with pytest.raises(Refused, match="already"):
        await store.add("zz-ada", {**ENTRY, "url": ENTRY["url"] + "/"})
    rows, n = await store.entries(handles=["zz-ada"], q="100% INBOX", kind="agents")
    assert n == 1 and rows[0]["by"] == "Ada" and rows[0]["tags"] == ["mail"]
    assert (await store.entries(handles=["zz-ada"], q="100_"))[1] == 0  # a wildcard is only a character
    assert (await store.change("zz-ada", made["id"], {**ENTRY, "name": "Sorter"}))["name"] == "Sorter"
    people, n = await store.people("zz-ada", 10, 0)
    assert n == 1 and people[0]["entries"] == 1
    assert (await store.by_clerk("h1"))["handle"] == "zz-ada"
    await store.report("zz-ada", "This is spam")
    assert any(p["handle"] == "zz-ada" for p in await store.reported())
    await store.update("zz-ada", {"hidden": True, "reports": []})
    assert (await store.entries(handles=["zz-ada"]))[1] == (await store.people("zz-ada", 10, 0))[1] == 0
    await store.remove("zz-ada")
    assert await store.get("zz-ada") is None and await store.own("zz-ada") == []


async def test_a_network_agent_is_on_one_profile_and_vanishes_when_suspended(db):  # noqa: F811
    store = SqlStore(db)
    for h in ("zz-ada", "zz-bob"):
        await store.create({"handle": h, "name": h}, h)
    agent = await _agent(db)
    await store.link_agent("zz-ada", agent.id)
    linked = await store.link_agent("zz-bob", agent.id)
    assert linked["name"] == "Linked agent" and await store.own("zz-ada") == []
    with pytest.raises(Refused, match="hub"):
        await store.change("zz-bob", linked["id"], ENTRY)
    assert (await store.entries(handles=["zz-bob"]))[1] == 1
    agent.status = "suspended"
    await db.flush()
    assert (await store.entries(handles=["zz-bob"]))[1] == (await store.people("zz-bob", 10, 0))[0][0]["entries"] == 0
    with pytest.raises(Refused, match="not on the network"):
        await store.link_agent("zz-ada", agent.id)
    assert (await db.execute(select(Agent.id).where(Agent.id == agent.id))).scalar_one() == agent.id


async def test_messages_pass_between_two_processes_without_redis(db):  # noqa: F811
    import asyncio
    import json

    from app.core import database
    from app.profiles.relay import PostgresRelay

    await database.close_connections()  # connections belong to one event loop
    one, two, me = PostgresRelay(), PostgresRelay(), f"zz-{uuid.uuid4().hex[:8]}"
    long = {"from": "zz-bob", "box": "x" * 24_000}
    try:
        assert await two.send(me, {"n": 0}) == 0  # nobody is there, and the sender is told so
        async with one.listen(me) as take, one.listen(me) as also:
            assert await two.send(me, long) == 1 and await two.send(f"{me}-other", long) == 0
            assert json.loads(await take(5)) == long == json.loads(await also(5))
            assert await take(0.2) is None
        assert await two.send(me, long) == 0 and one._connection.is_closed() and not one._pieces

        async with asyncio.timeout(60):
            async with one.listen(me):
                one._connection.terminate()  # as when the process slept too long
                while await two.send(me, long):
                    await asyncio.sleep(0.1)
            async with one.listen(me) as take:  # and coming back works
                await two.send(me, {"n": 1})
                assert json.loads(await take(5)) == {"n": 1}
    finally:
        await database.close_connections()
