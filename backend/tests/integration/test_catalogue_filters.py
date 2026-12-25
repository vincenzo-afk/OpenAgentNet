"""The filter queries on a real PostgreSQL. Skipped when there is none; nothing is kept afterwards."""

from __future__ import annotations

import os

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from app.catalogue import extras, facts, service


@pytest.fixture
async def db():
    from app.core.config import get_settings

    engine = create_async_engine(get_settings().database_url)
    try:
        conn = await engine.connect()
        await conn.execute(text("SELECT 1 FROM catalogue_resources LIMIT 1"))
    except Exception as exc:  # noqa: BLE001 - any failure to reach it means there is nothing to test against
        await engine.dispose()
        if os.environ.get("CI"):
            raise
        pytest.skip(f"no database: {exc.__class__.__name__}")
    await conn.rollback()
    outer = await conn.begin()
    session = AsyncSession(bind=conn, expire_on_commit=False, join_transaction_mode="create_savepoint")
    yield session
    await session.close()
    await outer.rollback()
    await conn.close()
    await engine.dispose()


async def _models(db: AsyncSession) -> None:
    for name, popularity in (("Tiny-8B", 9_000_000), ("Big-120B", 500), ("Huge-400B", 900), ("Mid-32B", 1000)):
        await service.upsert(db, {
            "name": f"Filtertest {name}", "source": "huggingface", "source_id": f"filtertest/{name}", "categories": ["models"],
            "publisher": "filtertest", "website_url": f"https://example.com/filtertest/{name}", "summary": "filtertest model",
            "popularity": popularity, "subcategories": ["Large language models"], "tags": ["filtertest"],
            "attributes": {"availability": ["open-weight"], "tasks": ["chat"], "hf_id": f"filtertest/{name}"},
        })
    await db.flush()


async def test_a_memory_limit_lists_the_largest_model_that_fits_first(db: AsyncSession):
    await _models(db)
    found = await service.search(db, q="filtertest", category="models", understand=False, with_facets=True,
                                 filters={"hardware": ["nvidia-gpu"]}, ranges={"min_vram_gb": (None, 80)})
    assert [r["name"].split()[-1] for r in found["items"]] == ["Big-120B", "Mid-32B", "Tiny-8B"]
    typed = await service.search(db, q="filtertest", category="models", ranges={"min_vram_gb": (None, 80)})
    assert typed["items"][0]["name"] == "Filtertest Big-120B"
    assert found["facets"]["hardware"]["nvidia-gpu"] == 3
    assert found["subcategories"] == {"large-language-models": 3}
    assert found["facets"]["parameters_b"] == {"stated": 3}


async def test_a_job_finds_what_does_it_and_other_alphabets_are_searched(db: AsyncSession):
    base = {"source": "huggingface", "categories": ["models"], "publisher": "filtertest", "subcategories": [], "tags": [], "popularity": 10**12}
    for name, more in (("Painter", {"attributes": {"tasks": ["image-generation"]}}), ("Hearer", {"attributes": {"tasks": ["stt"]}, "categories": ["models", "voice"]}),
                       ("Speaker", {"attributes": {"tasks": ["tts"]}, "categories": ["models", "voice"], "subcategories": ["speech-recognition"]}),
                       ("过滤测试图像", {"attributes": {}})):
        await service.upsert(db, {**base, "name": f"Filtertest {name}", "source_id": f"filtertest/{name}", "website_url": f"https://example.com/filtertest/{name}",
                                  "summary": "filtertest", **more})
    await db.flush()

    async def names(q: str) -> list[str]:
        return [r["name"].split()[-1] for r in (await service.search(db, q=q, with_facets=True, per_page=50))["items"] if r["name"].startswith("Filtertest")]
    assert "Painter" in await names("image generator")
    heard = await names("speech to text")
    assert "Hearer" in heard and "Speaker" not in heard  # what it states itself decides, not a topic
    assert await names("过滤测试图像") == ["过滤测试图像"]


async def test_searching_every_kind_counts_kinds_and_sources(db: AsyncSession):
    await _models(db)
    found = await service.search(db, q="filtertest", understand=False, with_facets=True, filters={"source": ["huggingface"]})
    assert found["total"] == 4 and found["facets"]["category"] == {"models": 4} and found["facets"]["source"] == {"huggingface": 4}
    none = await service.search(db, q="filtertest", understand=False, with_facets=True, filters={"source": ["npm"]})
    assert none["total"] == 0 and none["facets"]["source"] == {"huggingface": 4}


async def test_hardware_match_and_derive(db: AsyncSession):
    await _models(db)
    match = await extras.hardware_match(db, device="nvidia-gpu", ram_gb=248, vram_gb=80)
    assert "Filtertest Big-120B" in [m["name"] for m in match["items"]]
    assert "Filtertest Huge-400B" in [m["name"] for m in match["with_ram"]]
    first = await facts.derive_saved(db, batch=3)
    assert first["checked"] >= 4
    assert (await facts.derive_saved(db))["changed"] == 0
