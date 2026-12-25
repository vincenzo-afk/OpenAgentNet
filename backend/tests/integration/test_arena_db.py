"""Arena records on a real PostgreSQL. Skipped when there is none; nothing is kept afterwards."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from app.arena import sources, store
from app.catalogue import service
from tests.integration.test_catalogue_filters import db  # noqa: F401 - the fixture

TRACK = "gpqa-diamond@epoch"


async def test_results_facts_and_history(db):  # noqa: F811
    await service.upsert(db, {"name": "Arenatest 8B", "source": "huggingface", "source_id": "Qwen/Arenatest-8B", "categories": ["models"], "resource_type": "models",
                              "url": "https://huggingface.co/Qwen/Arenatest-8B", "summary": "A test model.", "license": "apache-2.0",
                              "attributes": {"hf_id": "Qwen/Arenatest-8B", "parameters_b": 8.0}})
    at = datetime(2026, 1, 1, tzinfo=UTC)
    first = [sources.result(TRACK, "Arenatest-8B", 50.0, hf="Qwen/Arenatest-8B"), sources.result(TRACK, "Other", 40.0)]
    assert await store.merge(db, "epoch", first, at) == 2
    await store._note(db, "epoch", at, 2, None)
    await store.merge(db, "epoch", [sources.result(TRACK, "Arenatest-8B", 60.0, hf="Qwen/Arenatest-8B")], at + timedelta(days=1))
    await store._note(db, "epoch", at, None, "down")
    await db.flush()

    board = await store.SqlBoards().get(db)
    model = board.model("arenatest-8b")
    assert model["standing"][0]["best"]["score"] == 60.0 and [h["score"] for h in model["history"]] == [50.0]
    assert model["license"] and model["params_b"] == 8.0 and model["catalogue"] and model["open"]
    assert board.runs["epoch"]["error"] == "down" and board.runs["epoch"]["count"] == 2 and board.runs["epoch"]["ok_at"]
    with pytest.raises(sources.Unavailable):
        await store.merge(db, "epoch", [], at)

    again = await store.merge(db, "epoch", first, at + timedelta(days=2))  # an old score that comes back is current again
    assert again == 2 and (await store.SqlBoards().get(db)).model("arenatest-8b")["standing"][0]["best"]["score"] == 50.0
