"""Scrolling past the catalogue: sources are read page by page and remembered in a cursor."""

import json
from types import SimpleNamespace

import httpx
import pytest

from app.catalogue import live, live_lists, live_registries, service
from app.catalogue.taxonomy import BY_SLUG
from app.intel import papers


@pytest.fixture(autouse=True)
def clean():
    live._cache.clear()
    live._blocked.clear()


def client(handler):
    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


def repo(i, stars=50):
    return {"full_name": f"org/agent-{i}", "stargazers_count": stars, "description": "An agent", "topics": ["ai-agents"]}


@pytest.fixture
def hub_only(monkeypatch):
    """Models read from Hugging Face alone, to look at one source's behaviour."""
    monkeypatch.setitem(live_registries.LOOKUPS, "models", {})
    monkeypatch.setitem(live_lists.LOOKUPS, "models", {})


def everything_empty(req):
    key = {"registry.npmjs.org": "objects", "api.github.com": "items", "crates.io": "crates"}.get(req.url.host)
    if req.url.host == "api.apify.com":
        return httpx.Response(200, json={"data": {"items": []}})
    return httpx.Response(200, json={key: []} if key else [])


def test_every_category_has_sources():
    for slug in BY_SLUG:
        assert live.feeds(slug), slug


@pytest.mark.asyncio
async def test_batches_continue_from_the_cursor_until_every_source_ends():
    asked = []

    def handler(req):
        asked.append(req.url)
        if req.url.host == "api.github.com" and req.url.params["page"] == "1" and "topic:ai-agents " in req.url.params["q"]:
            return httpx.Response(200, json={"items": [repo(i) for i in range(live.GH_PAGE)]})
        return everything_empty(req)

    c, cursor, rounds, names = client(handler), "", 0, []
    while cursor is not None and rounds < 60:
        batch = await live.gather("agents", "", cursor, c)
        names += [r["name"] for r in batch["records"]]
        cursor, rounds = batch["cursor"], rounds + 1
    assert cursor is None and len(names) == live.GH_PAGE
    assert len(asked) == len({str(u) for u in asked})  # nothing is read twice


@pytest.mark.asyncio
async def test_github_goes_on_below_the_last_star_count():
    seen = []

    def handler(req):
        seen.append(req.url.params["q"])
        return httpx.Response(200, json={"items": [repo(i, 77) for i in range(live.GH_PAGE)]})

    feed = live._github(["ai-agents"], "agents")
    last = 1000 // live.GH_PAGE
    _, nxt = await feed.read(client(handler), "", [0, last, None])
    assert nxt == [0, 1, 77]
    await feed.read(client(handler), "", nxt)
    assert "stars:<77" in seen[-1]


@pytest.mark.asyncio
async def test_a_rate_limited_source_is_left_alone_and_keeps_its_place(hub_only):
    calls = []

    def handler(req):
        calls.append(req.url.host)
        if req.url.host == "huggingface.co":
            return httpx.Response(429, headers={"retry-after": "40"})
        return everything_empty(req)

    c = client(handler)
    first = await live.gather("models", "", "", c)
    assert first["records"] == [] and first["cursor"] and 0 < first["retry_after"] <= 42
    again = await live.gather("models", "", first["cursor"], c)
    assert calls == ["huggingface.co"] and again["cursor"]


@pytest.mark.asyncio
async def test_pages_are_cached_and_a_broken_source_is_dropped(hub_only):
    calls = []

    def handler(req):
        calls.append(1)
        return httpx.Response(200, json=[{"id": "org/m", "pipeline_tag": "text-generation"}])

    c = client(handler)
    assert len((await live.gather("models", "x", "", c))["records"]) == 1
    await live.gather("models", "x", "", c)
    assert len(calls) == 1
    out = await live.gather("models", "y", "", client(lambda r: httpx.Response(500)))
    assert out["cursor"] is None and out["failed"] == ["Hugging Face"]


@pytest.mark.parametrize("state", [{"at": {"evil": 1}, "n": 0}, {"at": {"hf": {"a": 1}}, "n": 0}, {"at": [], "n": 0},
                                   {"at": {"hf": "x" * 2000}, "n": 0}, {"n": 0}])
def test_cursors_from_the_browser_are_checked(state):
    with pytest.raises(ValueError):
        live.decode(live.encode(state), live.feeds("models"))
    with pytest.raises(ValueError):
        live.decode("%%%", live.feeds("models"))


def test_records_from_new_sources_are_valid_listings():
    space = live.map_space({"id": "a/b", "cardData": {"title": "TTS", "license": "mit"}, "likes": 3}, "voice")
    lab = live.map_gitlab({"path_with_namespace": "a/b", "web_url": "https://gitlab.com/a/b", "description": "d",
                           "star_count": 9}, "rag")
    crate = live.map_crate({"name": "x", "description": "d", "repository": "https://github.com/o/x"}, "sdks")
    ext = live.map_extension({"namespace": "n", "name": "e", "description": "Chat with an LLM"}, "plugins")
    actor = live.map_actor({"username": "u", "name": "n", "title": "T",
                            "currentPricingInfo": {"pricingModel": "PAY_PER_EVENT"}}, "tools")
    for r in (space, lab, crate, ext, actor):
        assert service.prepare(r)["search_text"]
    assert crate["publisher"] == "o" and actor["pricing"] == "paid"
    assert live.map_extension({"namespace": "n", "name": "e", "description": "Colour theme"}, "plugins") is None
    assert live.map_gitlab({"path_with_namespace": "a/b", "web_url": "https://x/y", "star_count": 9}, "rag") is None


def test_gathered_listings_respect_the_chosen_filters():
    r = SimpleNamespace(subcategories=["community"], attributes={"tasks": ["chat"], "parameters_b": 7}, pricing="free")
    assert live.fits(r, None, {"tasks": ["chat"], "pricing": ["free"]}, {"parameters_b": (None, 8)})
    assert not live.fits(r, None, {"tasks": ["coding"]}, {})
    assert not live.fits(r, None, {}, {"parameters_b": (8, None)}) and not live.fits(r, "rag", {}, {})


@pytest.mark.asyncio
async def test_community_news_goes_back_in_time():
    asked = []

    def handler(req):
        asked.append(req.url)
        if req.url.host == "dev.to":
            return httpx.Response(200, json=[])
        return httpx.Response(200, json={"hits": [{"title": "AI story", "url": "https://x.example/a", "objectID": "1",
                                                   "created_at": "2026-12-01T00:00:00Z", "created_at_i": 1796083200}]})

    c = client(handler)
    first = await live.news("", "", c)
    assert first["items"][0]["kind"] == "community"
    await live.news("", first["cursor"], c)
    assert "created_at_i<1796083200" in asked[-1].params["numericFilters"]


@pytest.mark.asyncio
async def test_older_papers_page_by_date(monkeypatch):
    entry = ("<entry><id>http://arxiv.org/abs/2612.{0:05d}v1</id><title>T</title><summary>s</summary>"
             "<published>2026-12-0{1}T00:00:00Z</published></entry>")
    body = "<feed xmlns='http://www.w3.org/2005/Atom'>" + entry.format(1, 3) + entry.format(2, 2) + "</feed>"
    asked = []

    def handler(req):
        asked.append(req.url.params["search_query"])
        return httpx.Response(200, text=body)

    monkeypatch.setattr(papers, "_arxiv_last", 0.0)
    found, nxt = await papers.older("vision agents", "rag", "2026-12-05T00:00:00Z", 2, client(handler))
    assert len(found) == 2 and nxt.startswith("2026-12-02T00:00")
    assert "all:vision AND all:agents" in asked[0] and "TO 202612050000]" in asked[0] and "cat:cs.IR" in asked[0]


def test_local_live_endpoint_saves_what_it_finds(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    from app.local import api
    from app.local.store import Store

    s = Store(tmp_path / "c.json")
    monkeypatch.setattr(api, "store", s)

    async def fake(category, q, cursor, client=None):
        if cursor == "bad":
            raise ValueError("bad cursor")
        rec = live.map_space({"id": "a/b", "cardData": {"title": "TTS"}}, category)
        return {"records": [rec, rec, {"name": ""}], "cursor": "next", "sources": ["Hugging Face"], "failed": [],
                "retry_after": 0}

    monkeypatch.setattr(live, "gather", fake)
    c = TestClient(api.app)
    out = c.get("/v1/catalogue/live", params={"category": "voice"}).json()
    assert [i["name"] for i in out["items"]] == ["TTS"] and out["cursor"] == "next" and "records" not in out
    assert json.dumps(out) and "hfs-a-b" in s.resources
    assert c.get("/v1/catalogue/live", params={"category": "voice", "cursor": "bad"}).status_code == 400
    assert c.get("/v1/catalogue/live", params={"category": "nope"}).status_code == 404


@pytest.mark.asyncio
async def test_saving_lets_other_work_run_and_loses_nothing(tmp_path):
    import asyncio

    from app.local.store import Store

    s = Store(tmp_path / "c.json")
    for i in range(450):
        s.upsert(live.map_space({"id": f"a/b{i}", "cardData": {"title": f"T{i}"}}, "voice"))
    task, turns = asyncio.create_task(s.save_gently()), 0
    while not task.done():
        await asyncio.sleep(0)
        turns += 1
        if turns == 2:
            s.upsert(live.map_space({"id": "a/late", "cardData": {"title": "Late"}}, "voice"))
    await task
    assert turns > 4 and s._dirty  # the late one waits for the next save
    s.save()
    again = Store(tmp_path / "c.json")
    again.load()
    assert len(again.resources) == 451 and again.runs == {} and again.news == {} and not list(tmp_path.glob("*.tmp"))


@pytest.mark.parametrize(("name", "username", "repo", "maker"), [
    ("@vercel/detect-agent", "GitHub Actions", None, "vercel"),
    ("e2e", "GitHub Actions", "https://github.com/acme/e2e", "acme"),
    ("e2e", "GitHub Actions", None, None),
    ("thing", "someone", "https://github.com/acme/thing", "someone"),
])
def test_npm_names_the_maker_and_not_the_release_robot(name, username, repo, maker):
    from app.catalogue.connectors import NpmPackages

    assert NpmPackages.maker(name, username, repo) == maker


@pytest.mark.parametrize(("q", "kept"), [("", True), ("invoices", True), ("invoice pdf", True), ("invoice banana", False),
                                         ("read invoice banana", True), ("banana", False)])
def test_gathered_results_contain_the_searched_words(q, kept):
    assert live.about({"name": "Invoice reader", "summary": "Reads bills", "tags": ["pdf"]}, q) is kept


@pytest.mark.asyncio
async def test_a_quick_source_does_not_wait_for_a_slow_one(monkeypatch):
    """Each source's listings come as it answers, and the last line says where to go on."""
    import asyncio

    slow = asyncio.Event()

    async def quick(client, key, feed, q, at):
        return [{"name": f"Quick {i}", "slug": f"q{i}", "summary": "voice"} for i in range(10)], None

    async def read(client, key, feed, q, at):
        if key[1] == names[0]:
            await slow.wait()
            return [{"name": "Slow", "slug": "s", "summary": "voice"}], "2"
        return await quick(client, key, feed, q, at) if key[1] == names[1] else ([], None)

    names = list(live.feeds("voice"))
    monkeypatch.setattr(live, "_read", read)
    monkeypatch.setattr(live, "about", lambda x, q: True)

    async def save(records):
        return [{"slug": r["slug"]} for r in records]

    got = []
    async for line in live.lines("voice", "", "", save, at_once=8):
        got.append(json.loads(line))
        if len(got) == 2:
            assert not slow.is_set()  # the quick source is already on the page
            slow.set()
    assert [len(x["items"]) for x in got] == [8, 2, 1, 0]
    assert got[-1]["cursor"] and "cursor" not in got[0] and "retry_after" in got[-1]


def test_local_live_endpoint_streams(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    from app.local import api
    from app.local.store import Store

    monkeypatch.setattr(api, "store", Store(tmp_path / "c.json"))

    async def fake(category, q, cursor, client=None):
        yield "Hugging Face", [live.map_space({"id": "a/b", "cardData": {"title": "TTS"}}, category), {"name": ""}]
        yield None, {"cursor": None, "failed": [], "retry_after": 0}

    monkeypatch.setattr(live, "arrivals", fake)
    c = TestClient(api.app)
    r = c.get("/v1/catalogue/live", params={"category": "voice", "stream": "true"})
    first, last = map(json.loads, r.text.splitlines())
    assert "ndjson" in r.headers["content-type"]
    assert [i["name"] for i in first["items"]] == ["TTS"] and first["sources"] == ["Hugging Face"]
    assert last["items"] == [] and last["cursor"] is None
    assert c.get("/v1/catalogue/live", params={"category": "voice", "stream": "true", "cursor": "bad"}).status_code == 400
