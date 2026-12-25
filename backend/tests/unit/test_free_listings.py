"""The free hub's services in the main search, and what "free gpu" finds."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from app.catalogue import free_listings, service
from app.catalogue.connectors import CONNECTORS
from app.catalogue.query import parse_query
from app.intel import free
from app.local import api
from app.local.store import Store


@pytest.fixture
async def store(tmp_path, monkeypatch):
    s = Store(tmp_path / "x.json")
    await s.seed()
    await s.ingest("free-hub", 5000)
    s.upsert({"name": "Tracker", "source": "test", "source_id": "1", "categories": ["observability", "compute"], "pricing": "free", "popularity": 99999,
              "website_url": "https://t.example", "summary": "Watches your free GPU"})
    monkeypatch.setattr(api, "store", s)
    return s


async def find(q, **more):
    return await api.search(SimpleNamespace(query_params=SimpleNamespace(multi_items=lambda: [])), q=q, per_page=50, **more)


def test_every_open_service_is_a_sound_listing():
    rows = [service.prepare(r) for r in free_listings.records()]
    assert len(rows) > 600 and len({free.normal_name(r["name"]) for r in rows}) == len(rows)
    closed = {e["slug"] for e in free.entries() if e["status"] != "active"}
    assert not closed & {r.get("source_id") for r in rows}
    assert "free-hub" in CONNECTORS


async def test_free_gpu_finds_free_gpus_and_the_lasting_ones_first(store):
    found = await find("free gpu")
    how = [store.resources[i["slug"]].attributes["free_gpu"] for i in found["items"]]
    assert how == sorted(how, key=("always", "trial", "application").index) and how[0] == "always"
    lasting = {e["name"] for e in free.entries() if e["free_gpu"] is True and free._lasting(e)}
    assert {i["name"] for i, h in zip(found["items"], how, strict=True) if h == "always"} == lasting and {"Google Colab", "Kaggle Notebooks"} <= lasting
    assert "Tracker" not in {i["name"] for i in found["items"]}


@pytest.mark.parametrize("q", ["free gpus", "FREE GPU", "gpu for free", "free cloud gpu", "free gpu hours", "free gpu servers online", "free graphics card"])
async def test_other_ways_to_say_it_mean_the_same(store, q):
    assert (await find(q))["total"] == (await find("free gpu"))["total"]


async def test_more_words_narrow_it_down(store):
    names = {i["name"] for i in (await find("free gpu notebook"))["items"]}
    assert "Google Colab" in names and 0 < len(names) < (await find("free gpu"))["total"]


def test_neighbouring_questions_keep_their_meaning():
    assert parse_query("free 24gb gpu").category == "models"
    assert "free_gpu" not in parse_query("gpu clouds").filters and "free_gpu" not in parse_query("free image generator").filters


async def test_reading_the_hub_again_adds_nothing(store):
    before = len(store.resources)
    await store.seed()
    await store.ingest("free-hub", 5000)
    assert len(store.resources) == before
