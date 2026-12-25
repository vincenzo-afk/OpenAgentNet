"""Directories that are read to the end, and the sweep that does it."""

import json
import time

import httpx
import pytest

from app.catalogue import live, live_lists, live_registries, service
from app.catalogue.taxonomy import BY_SLUG


@pytest.fixture(autouse=True)
def clean():
    for store in (live._blocked, live._cache, live_registries._whole):
        store.clear()
    yield
    for store in (live._blocked, live._cache, live_registries._whole):
        store.clear()


def client(handler):
    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


SAMPLES = [
    (live_lists.map_a2a, "agents", {"id": "1", "name": "Bot", "wellKnownURI": "https://a.dev/.well-known/agent-card.json",
                                    "url": "https://a.dev/a2a", "skills": [{"name": "Web Search"}], "provider": None}),
    (live_lists.map_acp, "coding-agents", {"id": "amp", "name": "Amp", "repository": "https://github.com/a/amp", "authors": []}),
    (live_lists.map_agent_skill, "skills", {"name": "pdf", "namespace": "@a/b/pdf", "description": "Reads PDFs", "installs": 3,
                                            "sourceUrl": "https://github.com/a/b/tree/main/skills/pdf"}),
    (live_lists.map_agent_plugin, "plugins", {"name": "x", "namespace": "@a/b", "description": "Does x", "stars": 2,
                                              "gitUrl": "https://github.com/a/b", "keywords": None, "metadata": None}),
    (live_lists.map_gemini, "plugins", {"fullName": "a/b", "name": "b", "description": "B", "stars": 4, "licenseKey": "mit"}),
    (live_lists.map_official_plugin, "plugins", {"name": "p", "source": "./plugins/p", "author": None}),
    (live_lists.map_copilot, "skills", {"title": "S", "description": "d", "path": "skills/s"}),
    (live_lists.map_copilot, "coding-agents", {"title": "S", "description": "d", "path": "agents/s.agent.md"}),
    (live_lists.map_github_mcp, "mcp-servers", {"server": {"name": "a/b", "description": "d", "repository": {
        "url": "https://github.com/a/b"}}, "x-github": {"primary_language": "HTML", "topics": None}}),
    (live_lists.map_zed, "mcp-servers", {"id": "z", "name": "Z", "authors": ["Ann <ann@example.com>"]}),
    (live_lists.map_dify, "providers", {"plugin_id": "a/b", "label": {"en_US": "B"}, "status": "active", "brief": None}),
    (live_lists.map_api, "integrations", {"id": "a.com", "name": "A", "spec": "https://x.dev/a.json", "maker": "a.com", "groups": ["open_data", "s"]}),
    (live_lists.map_openml, "datasets", {"did": 3, "name": "iris", "quality": [{"name": "NumberOfInstances", "value": "150.0"}]}),
    (live_lists.map_aws, "datasets", {"Slug": "s", "name": "S", "description": "d", "Tags": ["aws-pds", "Climate"],
                                      "ManagedBy": "[NOAA](https://noaa.gov)", "License": "There are no restrictions, see https://a.b"}),
]


@pytest.mark.parametrize("mapper,category,raw", SAMPLES)
def test_records_are_valid_listings_and_empty_ones_are_dropped(mapper, category, raw):
    rec = mapper(raw, category)
    ready = service.prepare(rec)
    assert ready["categories"] == [category] and set(ready["attributes"]) == set(rec["attributes"])
    known = {service.slugify(s) for s in BY_SLUG[category].subcategories} | {"community"}
    assert set(ready["subcategories"]) <= known
    assert mapper({}, category) is None


def test_details_that_are_easy_to_get_wrong():
    skill = live_lists.map_agent_skill(SAMPLES[2][2], "skills")
    assert not skill.get("repo_url")  # skills of one repository must stay separate listings
    assert live_lists.map_agent_plugin({**SAMPLES[3][2], "stars": 0, "downloads": 0}, "plugins") is None
    assert live_lists.map_zed(SAMPLES[9][2], "mcp-servers")["publisher"] == "Ann"  # never an email address
    aws = live_lists.map_aws(SAMPLES[13][2], "datasets")
    assert aws["publisher"] == "NOAA" and aws["license"] is None and aws["tags"] == ["climate"]
    assert live_lists.map_openml({"did": 1, "name": "BNG(iris)", "quality": [{"name": "NumberOfInstances", "value": "9"}]}, "datasets") is None
    assert live_lists._plain("# Hi\n**Read** the [guide](https://a.b) `now`") == "Hi Read the guide now"
    assert "url" not in json.dumps(live_lists.slim_aws('{"Name":"a","Slug":"a"}\n\n{"Name":"b","Deprecated":true}'))


@pytest.mark.asyncio
async def test_landscape_entries_go_to_their_category_and_members_are_left_out():
    items = [{"id": "a", "name": "A", "category": "AI Agent", "subcategory": "RAG", "homepage_url": "https://a.dev", "description": "a"},
             {"id": "b", "name": "B", "category": "Inference", "subcategory": "Runtime", "homepage_url": "https://b.dev", "description": "b"},
             {"id": "m", "name": "M", "category": "CNCF Members", "subcategory": "Gold", "homepage_url": "https://m.dev", "description": "m"}]
    c = client(lambda r: httpx.Response(200, json={"items": items}))
    rag, _ = await live_lists.feeds("rag")["cncf"].read(c, "", None)
    every, _ = await live_lists.whole()[":cncf"].read(c, "", None)
    assert [r["name"] for r in rag] == ["A"] and [r["resource_type"] for r in every] == ["rag", "local-inference"]


def test_whole_lists_exist():
    assert len(live_lists.whole()) == len(set(live_lists.WHOLE)) + 5 > 30


def feed(host, pages, asked, fail_at=None):
    async def read(_, q, token):
        n = token or 0
        asked.append((host, n))
        if n == fail_at:
            raise live.RateLimited(host, 60)
        return [{"n": n}], n + 1 if n + 1 < pages else None
    return live.Feed(host, host, read)


@pytest.mark.asyncio
async def test_sweep_reads_to_the_end_resumes_and_then_rests(monkeypatch):
    asked, saved, places = [], [], {}
    monkeypatch.setattr(live_lists, "whole", lambda: {"a": feed("one", 5, asked), "b": feed("two", 3, asked, fail_at=1)})

    async def save(records):
        saved.extend(records)
        return len(records)

    assert await live.sweep(save, places, pages=3, pause=0) == 4  # three pages of a, one of b before it was told to wait
    assert places["all:a"] == "3" and places["all:b"] == "1"
    assert await live.sweep(save, places, pages=3, pause=0) == 2 and ("one", 4) in asked and asked.count(("two", 1)) == 1
    before = len(asked)
    await live.sweep(save, places, pages=3, pause=0)
    assert not any(h == "one" for h, _ in asked[before:])  # finished: left alone
    places["all:a"] = json.dumps({"done": time.time() - 8 * 86400})
    assert await live.sweep(save, places, pages=1, pause=0) == 1 and asked[-1] == ("one", 0)
    assert await live.sweep(save, places, pages=9, pause=0, full=lambda _: True) == 0


def test_answers_over_the_whole_catalogue_are_kept_for_a_minute(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    from app.local import api
    from app.local.store import Store

    c, calls = TestClient(api.app), []
    monkeypatch.setattr(api, "store", Store(tmp_path / "a.json"))
    real = api._publishers

    def slow():
        calls.append(1)
        time.sleep(0.06)
        return real()

    monkeypatch.setattr(api, "_publishers", slow)
    assert c.get("/v1/catalogue/publishers").json() == c.get("/v1/catalogue/publishers").json() == {"publishers": []}
    assert len(calls) == 1
    monkeypatch.setattr(api, "store", Store(tmp_path / "b.json"))
    c.get("/v1/catalogue/publishers")
    assert len(calls) == 2  # another store never gets the first one's answer
