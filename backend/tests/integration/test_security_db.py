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
    from app.models import security

    for table in (t for t in security.Base.metadata.sorted_tables if t.name in {m.__tablename__ for m in vars(security).values() if hasattr(m, "__tablename__")}):
        have = set((await db.execute(text("SELECT column_name FROM information_schema.columns WHERE table_name = :t"), {"t": table.name})).scalars())
        assert {c.name for c in table.columns} == have, table.name
