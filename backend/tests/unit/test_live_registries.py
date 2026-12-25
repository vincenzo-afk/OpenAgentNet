"""The extra registries that endless lists read, and gathering from them in the background."""

import httpx
import pytest

from app.catalogue import live, service
from app.catalogue import live_registries as reg
from app.catalogue.taxonomy import BY_SLUG
from app.intel.hackathons import HackClubHackathons

SAMPLES = [
    (reg.map_skill({"ownerHandle": "o", "slug": "s", "displayName": "S", "summary": "Does it", "createdAt": 1767632598365,
                    "stats": {"downloads": 5}, "latestVersion": {"version": "1", "license": "MIT-0"}}, "skills"), 5),
    (reg.map_piece({"name": "@activepieces/piece-x", "displayName": "X", "actions": 2, "triggers": 1, "projectUsage": 3},
                   "integrations"), 3),
    (reg.map_node({"packageName": "n8n-nodes-x", "displayName": "X", "description": "Reads X. Keywords: a, b",
                   "numberOfDownloads": 9}, "integrations"), 9),
    (reg.map_nuget({"id": "A.B", "description": "d", "projectUrl": "https://github.com/o/r", "owners": ["o"],
                    "totalDownloads": 4}, "sdks"), 4),
    (reg.map_packagist({"name": "v/p", "description": "d", "url": "https://packagist.org/packages/v/p",
                        "repository": "https://github.com/v/p", "downloads": 8}, "sdks"), 8),
    (reg.map_gem({"name": "llm", "info": "Talk to an LLM", "licenses": ["MIT"], "downloads": 7}, "sdks"), 7),
    (reg.map_hex({"name": "llm_db", "meta": {"description": "LLM data", "links": {"GitHub": "https://github.com/a/b"}},
                  "downloads": {"all": 6}}, "sdks"), 6),
    (reg.map_image("mcp/fetch", "Fetches a page", {"pull_count": 5000}, "mcp-servers"), 5000),
    (reg.map_chart({"normalized_name": "c", "name": "c", "description": "d", "stars": 2, "repository": {"name": "r"}},
                   "local-inference"), 2),
    (reg.map_jetbrains({"name": "AI", "preview": "p", "link": "/plugin/1-ai", "id": 1, "downloads": 3,
                        "pricingModel": "FREEMIUM"}, "plugins"), 3),
    (reg.map_wordpress({"slug": "w", "name": "AI &#8211; Chat", "short_description": "d", "active_installs": 30,
                        "added": "2024-01-02", "author": "<a href='x'>Me</a>"}, "plugins"), 30),
    (reg.map_firefox({"slug": "f", "name": {"en-US": "ChatGPT helper"}, "summary": None, "average_daily_users": 2,
                      "url": "https://addons.mozilla.org/en-US/firefox/addon/f/"}, "plugins"), 2),
    (reg.map_modelscope({"id": "o/m", "tasks": ["text-generation"], "params": 7_000_000_000, "downloads": 1,
                         "license": "Apache License 2.0"}, "models"), 1),
    (reg.map_modelscope({"id": "o/d", "downloads": 1}, "datasets"), 1),
    (reg.map_hosted_model({"id": "a/m", "name": "A: M", "context_length": 1000, "created": 1798084902,
                           "supported_parameters": ["tools"], "architecture": {"input_modalities": ["text", "file"]}}), 0),
    (reg.map_zenodo({"id": 2, "conceptrecid": "1", "title": "T", "stats": {"downloads": 4}, "metadata": {
        "access_right": "open", "license": {"id": "cc-by-4.0"}, "publication_date": "2024-09-23",
        "description": "<p>Data &amp; notes</p>"}}, "datasets"), 4),
]

SAMPLES += [
    (reg.map_provider(reg.slim_providers({"p": {"id": "p", "name": "P", "doc": "https://p.example", "npm": "@ai-sdk/openai-compatible",
                                                "models": {"a": {"name": "A", "open_weights": True}, "b": {"name": "B"}}}})[0],
                      "providers"), 2),
    (reg.map_cline({"mcpId": "m", "name": "M", "githubUrl": "https://github.com/o/r/tree/main/src/m", "downloadCount": 4},
                   "mcp-servers"), 4),
    (reg.map_hacs({"name": "H", "full_name": "o/h", "description": "Local LLM", "stargazers_count": 5}, "integrations"), 5),
    (reg.map_obsidian({"id": "x", "name": "X", "description": "AI notes", "repo": "o/x", "author": "A"}, "plugins"), 0),
    (reg.map_conda({"name": "langchain", "summary": "LLM apps", "home": "https://github.com/a/langchain", "license": "MIT"},
                   "frameworks"), 0),
    (reg.map_r({"Package": "ellmer", "Title": "Chat with LLMs", "_user": "tidyverse", "stars": 3,
                "maintainer": {"name": "H", "email": "private@example.org"}}, "sdks"), 3),
    (reg.map_terraform({"namespace": "n", "name": "gpu", "provider": "aws", "description": "d", "downloads": 200}, "compute"), 200),
    (reg.map_comfy({"id": "c", "name": "C", "description": "d", "downloads": 900, "repository": "https://github.com/o/c"},
                   "workflows"), 900),
]


@pytest.fixture(autouse=True)
def clean():
    for store in (live._cache, live._blocked, reg._whole):
        store.clear()


def client(handler):
    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


@pytest.mark.parametrize(("record", "popularity"), SAMPLES, ids=[r["source"] for r, _ in SAMPLES])
def test_records_are_valid_listings(record, popularity):
    ready = service.prepare(record)
    assert ready["popularity"] == popularity and ready["source_url"].startswith("https://") and ready["source_id"]
    assert ready.get("released_at") is None or ready["released_at"].tzinfo  # the database needs a time zone


def test_records_read_well():
    by = {r["source"]: r for r, _ in SAMPLES}
    assert by["activepieces"]["summary"] == "Activepieces integration for X with 2 actions and 1 trigger."
    assert by["n8n-nodes"]["summary"] == "Reads X."
    assert by["wordpress"]["name"] == "AI – Chat" and by["wordpress"]["publisher"] == "Me"
    assert by["modelscope"]["summary"] == "Text generation model published by o on ModelScope."
    assert service.prepare(by["modelscope"])["license_class"] == "open-source"
    assert by["zenodo"]["summary"] == "Data & notes"
    assert by["openrouter"]["attributes"] == {"availability": ["hosted"], "modalities": ["text"], "context_window": 1000,
                                              "tool_calling": True}


def test_file_lists_keep_what_matters():
    by = {r["source"]: r for r, _ in SAMPLES}
    assert by["models-dev"]["summary"] == ("Serves 2 models through an API, 1 of them with open weights. "
                                           "Works with OpenAI-compatible clients.")
    assert by["cline"]["repo_url"] is None and by["cline"]["website_url"]  # servers sharing a repository stay apart
    assert "private@example.org" not in str(by["r-universe"])
    assert [x["name"] for x in reg.slim_hacs({"1": {"manifest_name": "Lamp", "description": "Light"},
                                              "2": {"manifest_name": "Chat", "description": "Uses an LLM"}})] == ["Chat"]


@pytest.mark.parametrize("record", [
    reg.map_image("a/b", "", {"pull_count": 9999}, "tools"), reg.map_image("a/b", "d", {"pull_count": 3}, "tools"),
    reg.map_gem({"name": "colours", "info": "Paint"}, "sdks"), reg.map_hosted_model({"id": "a/m:free", "name": "A: M"}),
    reg.map_skill({"ownerHandle": "o", "slug": "s", "summary": "x", "trust": {"clawHubVerdict": "suspicious"}}, "skills"),
    reg.map_nuget({"id": "x", "description": "d", "vulnerabilities": [{"severity": 3}]}, "sdks"),
    reg.map_zenodo({"id": 1, "title": "T", "metadata": {"access_right": "restricted"}}, "datasets"),
])
def test_unusable_entries_are_left_out(record):
    assert record is None


def test_lookups_name_real_categories_and_readers():
    assert set(reg.LOOKUPS) <= set(BY_SLUG)
    assert {k for v in reg.LOOKUPS.values() for k in v} == set(reg.MAKERS)
    assert not set(reg.everything()) & {"gh", "hf", "mcp", "n8n", "npm", "sp", "ds", "ap", "vsx"}


@pytest.mark.asyncio
async def test_pages_then_the_next_word():
    asked = []

    def handler(req):
        asked.append((req.url.params["query"], req.url.params["page"]))
        n = 30 if len(asked) == 1 else 1
        return httpx.Response(200, json=[{"name": f"llm{len(asked)}-{i}", "info": "LLM"} for i in range(n)])

    feed, token, total = reg._gems(["llm", "mcp"], "sdks"), None, 0
    async with client(handler) as c:
        for _ in range(3):
            rows, token = await feed.read(c, "", token)
            total += len(rows)
    assert asked == [("llm", "1"), ("llm", "2"), ("mcp", "1")] and token is None and total == 32


@pytest.mark.asyncio
async def test_lists_served_whole_are_fetched_once():
    calls = []

    def handler(req):
        calls.append(1)
        return httpx.Response(200, json=[{"name": f"@activepieces/piece-{i}", "displayName": f"P{i}"} for i in range(50)])

    feed = reg._pieces([""], "integrations")
    async with client(handler) as c:
        first, token = await feed.read(c, "", None)
        second, end = await feed.read(c, "", token)
        found, _ = await feed.read(c, "p49", None)
    assert (len(first), len(second), end, len(found), len(calls)) == (40, 10, None, 1, 1)


@pytest.mark.asyncio
async def test_harvest_goes_on_where_it_stopped(monkeypatch):
    asked, places = [], {"voice": "old", "rag": "broken"}

    async def fake(category, q="", cursor="", client=None):
        asked.append((category, cursor))
        if cursor == "broken":
            raise ValueError("bad cursor")
        return {"records": [{"name": category}], "cursor": None if category == "ui" else f"{category}+", "retry_after": 0}

    async def save(records):
        return len(records)

    monkeypatch.setattr(live, "gather", fake)
    saved = await live.harvest(save, places, rounds=2, pause=0)
    assert ("voice", "old") in asked and ("voice", "voice+") in asked and ("rag", "") in asked
    assert places["voice"] == "voice+" and places["ui"] == "" and places["rag"] == "rag+"
    # one category ended early, one round went to the broken place, and models get a single round
    assert saved == 2 * len(BY_SLUG) - 3 and asked.count(("models", "models+")) == 0
    assert await live.harvest(save, {}, rounds=1, thin={"rag"}, pause=0) == len(BY_SLUG) + 2
    assert await live.harvest(save, {}, rounds=1, thin={"rag"}, only_thin=True, pause=0) == 3


@pytest.mark.asyncio
async def test_local_store_remembers_places_and_stops_when_full(tmp_path, monkeypatch):
    from app.local import store as local

    async def fake(save, places, thin, only_thin):
        assert "voice" in thin
        places["voice"] = "only thin" if only_thin else "here"
        return await save([SAMPLES[0][0], SAMPLES[0][0], {"name": ""}])

    monkeypatch.setattr(live, "harvest", fake)
    monkeypatch.setattr(live, "FIRST_PAGES", 0)  # otherwise a sweep would read the real sources
    s = local.Store(tmp_path / "c.json")
    assert await s.gather() == 1
    s.save()
    again = local.Store(tmp_path / "c.json")
    again.load()
    assert again.places == {"voice": "here"}
    monkeypatch.setattr(local, "MAX_GATHERED", 1)
    monkeypatch.setattr(local, "KEPT_FOR_AGENTS", 0)
    assert await again.sweep() == 0 and again.places["voice"] == "here"
    await again.gather()  # small categories still have room of their own
    assert again.places["voice"] == "only thin"
    monkeypatch.setattr(local, "KEPT_FOR_THIN", 0)
    again.places.clear()
    assert await again.gather() == 0 and not again.places


def test_hack_club_events():
    e = HackClubHackathons.map({"id": "x", "name": "Hacks", "website": "https://h.example", "city": "Pune",
                                "country": "India", "start": "2027-04-17T08:00:00.000Z", "virtual": False})
    assert e["format"] == "offline" and e["city"] == "Pune" and e["starts_at"].year == 2027 and e["students"]
    assert HackClubHackathons.map({"id": "x", "name": "Hacks", "website": "http://h.example"}) is None
