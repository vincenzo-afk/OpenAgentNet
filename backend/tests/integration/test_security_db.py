"""The security record on a real, migrated PostgreSQL. Skipped when there is none; nothing is kept afterwards."""

from __future__ import annotations

import uuid

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from app.security import events
from app.security.rules import Decision
from tests.integration.test_catalogue_filters import db  # noqa: F401 - the fixture


async def test_the_database_itself_refuses_to_change_the_record(db):  # noqa: F811
    space = uuid.uuid4()
    for n in range(3):
        await events.add(db, operation="test", decision=Decision.DENY, code="test", reason=f"Number {n}", actor="tester", workspace_id=space, detail={"n": n, "ü": [1.5, None]})
    db.expire_all()  # read back what the database really kept
    assert await events.verify(db, str(space)) == {"intact": True, "checked": 3}
    for change in ("UPDATE security_events SET reason = 'nothing happened' WHERE chain = :c", "DELETE FROM security_events WHERE chain = :c"):
        with pytest.raises(DBAPIError, match="cannot be changed"):
            async with db.begin_nested():
                await db.execute(text(change), {"c": str(space)})
    # Whoever may switch the trigger off is still found out.
    async with db.begin_nested():
        await db.execute(text("SET LOCAL oan.retention = 'on'"))
        await db.execute(text("DELETE FROM security_events WHERE chain = :c AND seq = 2"), {"c": str(space)})
    db.expire_all()
    assert (await events.verify(db, str(space)))["intact"] is False


async def test_the_migration_made_what_the_models_expect(db):  # noqa: F811
    from app.models import intel, profile, security

    named = {m.__tablename__ for models in (security, profile, intel) for m in vars(models).values() if hasattr(m, "__tablename__")}
    for table in (t for t in security.Base.metadata.sorted_tables if t.name in named):
        have = set((await db.execute(text("SELECT column_name FROM information_schema.columns WHERE table_name = :t"), {"t": table.name})).scalars())
        assert {c.name for c in table.columns} == have, table.name


async def test_another_database_account_sees_nothing_private(db):  # noqa: F811
    """Even one that was given the right to read every table."""
    await db.execute(text("INSERT INTO profiles (handle, clerk_id, name, bio, links, interests, hidden, suspended, reports, created_at)"
                          " VALUES ('rowtest', 'rowtest', 'x', '', '[]', '[]', false, false, '[]', now())"))
    role = f"iap_reader_{uuid.uuid4().hex[:8]}"
    async with db.begin_nested() as inside:
        for statement in (f"CREATE ROLE {role}", f"GRANT USAGE ON SCHEMA public TO {role}", f"GRANT SELECT ON ALL TABLES IN SCHEMA public TO {role}", f"SET LOCAL ROLE {role}"):
            await db.execute(text(statement))
        assert (await db.execute(text("SELECT count(*) FROM profiles"))).scalar() == 0
        assert (await db.execute(text("SELECT count(*) FROM catalogue_resources"))).scalar() is not None  # what is public stays readable
        await inside.rollback()
    assert (await db.execute(text("SELECT count(*) FROM profiles WHERE handle = 'rowtest'"))).scalar() == 1


async def test_a_share_can_be_loaded_twice(db, tmp_path):  # noqa: F811
    import gzip
    import json

    from app.local import share
    from app.models.catalogue import CatalogueResource

    slug, at = f"share-{uuid.uuid4().hex[:8]}", {"$dt": "2026-12-01T00:00:00+00:00"}
    listing = {"id": str(uuid.uuid4()), "slug": slug, "name": "Shared", "resource_type": "tools", "categories": ["tools"], "summary": "s", "tags": [], "attributes": {"a": 1},
               "source": "github", "source_id": slug, "versions": [{"version": "1", "source": "github", "seen_at": at}], "verification": {}, "package": {},
               "sources": {"github": {"source_id": slug, "source_url": None, "fetched_at": at}}, "created_at": at, "updated_at": at, "popularity": 5}
    record = {"kind": "result", "name": "m", "track": "t", "score": 1.5, "seen_at": "2026-12-01T00:00:00+00:00"}
    with gzip.open(tmp_path / "s.gz", "wt") as f:
        json.dump({"resources": {slug: listing}, "snapshots": {slug: {"github_stars": {"2026-12-01": 5}}}, "releases": {}, "arena": {"runs": {}, "records": {slug: {slug: record}}}}, f)
    from sqlalchemy import delete, select

    from app.core import database
    from app.models.arena import ArenaRecord

    await database.close_connections()  # connections belong to one event loop
    try:
        for _ in range(2):
            assert (await share.load(tmp_path / "s.gz"))["catalogue_resources"] == 1
        rows = (await db.execute(select(CatalogueResource).where(CatalogueResource.slug == slug))).scalars().all()
        assert len(rows) == 1 and rows[0].popularity == 5 and "shared" in rows[0].search_text.lower()
    finally:
        async with database.get_session_factory()() as other:
            await other.execute(delete(CatalogueResource).where(CatalogueResource.slug == slug))
            await other.execute(delete(ArenaRecord).where(ArenaRecord.source == slug))
            await other.commit()
        await database.close_connections()


async def test_requests_are_counted_together_until_the_time_is_up(db):  # noqa: F811
    from app.core.rate_limit import _COUNT

    async def ask(key):
        return tuple((await db.execute(text(_COUNT), {"key": key, "window": 60})).one())

    me = uuid.uuid4().hex
    assert [await ask(me) for _ in range(3)] == [(1, 60), (2, 60), (3, 60)]
    assert (await ask(me + "x"))[0] == 1
    await db.execute(text("UPDATE request_counts SET ends_at = now() - interval '1 second' WHERE key = :k"), {"k": me})
    assert await ask(me) == (1, 60)
