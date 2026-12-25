import json
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from fastapi.testclient import TestClient

from app.catalogue import updater
from app.catalogue.connectors import (
    CONNECTORS, GitHubNew, HuggingFaceModels, HuggingFaceTrending, MCPRegistryRecent, N8nTemplates,
    SourceUnavailable, rate_limit_wait,
)
from app.catalogue.service import prepare
from app.catalogue.taxonomy import BY_SLUG
from app.intel import announcements
from app.intel.releases import parse_atom
from app.local.store import Row, Store

HF = {"id": "org/New-7B", "pipeline_tag": "text-generation", "downloads": 10, "likes": 5, "trendingScore": 90,
      "createdAt": datetime.now(UTC).isoformat(), "tags": ["license:mit"], "safetensors": {"total": 7_300_000_000}}


def client(handler):
    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


def test_model_parameters_come_from_unquantized_weights_only():
    r = HuggingFaceModels.map(HF)
    assert r["attributes"]["parameters_b"] == 7.3 and r["attributes"]["trending_score"] == 90
    assert r["attributes"]["trending_on"] == datetime.now(UTC).date().isoformat()
    assert r["attributes"]["tasks"] == ["chat"]
    assert HuggingFaceModels.map({**HF, "id": "org/New-Coder-7B"})["attributes"]["tasks"] == ["chat", "coding"]
    assert HuggingFaceModels.map({**HF, "tags": ["code"]})["attributes"]["tasks"] == ["chat", "coding"]
    assert "parameters_b" not in HuggingFaceModels.map({**HF, "tags": ["gptq"]})["attributes"]


@pytest.mark.asyncio
async def test_fresh_connectors_ask_for_recent_items():
    urls = []

    def handler(req):
        urls.append(req.url)
        body = {"servers": [], "items": []} if "huggingface" not in req.url.host else [HF]
        return httpx.Response(200, json=body)

    assert [r["name"] async for r in HuggingFaceTrending(client(handler)).records(5)] == ["New-7B"]
    [r async for r in MCPRegistryRecent(client(handler)).records(5)]
    [r async for r in GitHubNew(client(handler), delay=0, topics=["ai-agents"]).records(5)]
    assert urls[0].params["sort"] == "trendingScore"
    assert "updated_since" in urls[1].params
    assert "created:>" in urls[2].params["q"] and "stars:>=10" in urls[2].params["q"]


@pytest.mark.asyncio
async def test_a_dropped_connection_is_retried(monkeypatch):
    calls = []

    async def no_wait(_):
        return None

    monkeypatch.setattr("app.catalogue.connectors.asyncio.sleep", no_wait)

    def handler(req):
        calls.append(1)
        if len(calls) == 1:
            raise httpx.RemoteProtocolError("gone")
        return httpx.Response(200, json=[HF])

    assert len([r async for r in HuggingFaceTrending(client(handler)).records(5)]) == 1


@pytest.mark.asyncio
async def test_n8n_keeps_paging_when_a_page_is_slightly_short():
    def handler(req):
        page = int(req.url.params["page"])
        flows = [{"id": page * 100 + i, "name": f"w{i}"} for i in range(98)] if page < 3 else []
        return httpx.Response(200, json={"workflows": flows})

    assert len([r async for r in N8nTemplates(client(handler), delay=0).records(500)]) == 196


def test_github_topics_use_known_categories():
    assert all(cat in BY_SLUG for cat, _ in GitHubNew.TOPICS.values())


def test_atom_releases_skip_bare_tags_and_mark_prereleases():
    def entry(tag, content):
        return (f'<entry><title>{tag}</title><updated>2026-12-25T00:00:00Z</updated>'
                f'<link href="https://github.com/a/b/releases/tag/{tag}"/><content type="html">{content}</content></entry>')

    notes = "&lt;h2&gt;Breaking changes&lt;/h2&gt;&lt;ul&gt;&lt;li&gt;A &amp;amp; B&lt;/li&gt;&lt;/ul&gt;"
    xml = ('<feed xmlns="http://www.w3.org/2005/Atom">' + entry("v1.0.0", notes) + entry("v1.1.0-rc.1", notes)
           + entry("v0.9", "") + "</feed>")
    rels = parse_atom(xml)
    assert [(r["tag"], r["kind"]) for r in rels] == [("v1.0.0", "release"), ("v1.1.0-rc.1", "prerelease")]
    assert rels[0]["notes"] == "## Breaking changes\n\n- A & B" and rels[0]["flags"] == ["breaking"]


def test_press_is_labelled_apart_from_official_posts():
    assert not set(announcements.PRESS) & set(announcements.FEEDS)
    a = Row(publisher="TechCrunch", title="t", url="https://x", feed_url="f", discovered_at=datetime.now(UTC))
    assert announcements.row(a)["kind"] == "press"


@pytest.mark.asyncio
async def test_updater_survives_a_broken_source():
    async def bad():
        raise RuntimeError("down")

    async def good():
        return 3

    out = await updater.run(None, [("bad", True, bad), ("good", True, good)])
    assert "down" in out["bad"]["error"] and out["good"] == 3
    names = {n for n, _, _ in updater.steps()}
    assert {"huggingface-trending", "github-new", "announcements", "releases"} <= names
    assert not [c for c in CONNECTORS if c not in names and c != "kaggle-datasets"]


@pytest.fixture
def local(tmp_path, monkeypatch):
    from app.local import api

    s = Store(tmp_path / "c.json")
    monkeypatch.setattr(api, "store", s)
    return s, TestClient(api.app)  # no lifespan: nothing is fetched


def test_local_store_merges_sources_and_survives_a_restart(tmp_path):
    s = Store(tmp_path / "c.json")
    gh = {"name": "x", "resource_type": "agents", "repo_url": "https://github.com/a/x", "source": "github",
          "source_id": "a/x", "popularity": 5}
    s.upsert(gh)
    s.upsert({**gh, "source": "npm", "source_id": "x", "resource_type": "sdks", "summary": "from npm"})
    assert len(s.resources) == 1
    s.save()
    t = Store(tmp_path / "c.json")
    t.load()
    r = next(iter(t.resources.values()))
    assert r.categories == ["agents", "sdks"] and r.summary == "from npm" and isinstance(r.created_at, datetime)
    t.upsert({**gh, "popularity": 9})
    assert len(t.resources) == 1 and t.resources[r.slug].popularity == 9


def test_local_api_serves_loaded_data_and_refuses_writes(local):
    s, c = local
    s.upsert(HuggingFaceModels.map(HF))
    s.upsert({**HuggingFaceModels.map({**HF, "id": "me/New-7B-ft"}), "attributes": {
        "hf_id": "me/New-7B-ft", "base_model": "org/new-7b", "base_relation": "finetune"}})
    slug = "hf-org-new-7b"
    assert c.get("/v1/catalogue/resources", params={"category": "models", "facets": "true"}).json()["total"] == 2
    assert c.get("/v1/catalogue/resources", params={"q": "zzzz"}).json()["total"] == 0
    s.upsert({**HuggingFaceModels.map({**HF, "id": "org/Notes-1B"}), "summary": "Also used for coding."})
    s.upsert({**HuggingFaceModels.map({**HF, "id": "org/Other-1B"}), "attributes": {"tasks": ["coding"]}})
    found = c.get("/v1/catalogue/resources", params={"q": "coding"}).json()
    assert found["exact_total"] == 1 and [i["name"] for i in found["items"]] == ["Other-1B", "Notes-1B"]
    for slug2 in ("hf-org-notes-1b", "hf-org-other-1b"):
        del s.resources[slug2], s.by_category["models"][slug2]
    for tag, age in (("v1", 2), ("v2", 1)):
        s.releases[tag] = Row(id=tag, slug=slug, tag=tag, title=None, notes=None, url="https://x/" + tag, kind="release",
                              source="github", flags=[], published_at=datetime.now(UTC) - timedelta(hours=age),
                              discovered_at=datetime.now(UTC))
    assert c.get("/v1/intel/releases").json()["total"] == 2
    assert [r["tag"] for r in c.get("/v1/intel/releases", params={"latest": "true"}).json()["items"]] == ["v2"]
    s.releases.clear()
    assert c.get(f"/v1/catalogue/graph/{slug}").json()["edges"][0]["relation"] == "derived_from"
    assert c.get("/v1/intel/new").json()["counts"]["released"] == 2
    t = c.get("/v1/intel/trends").json()
    assert t["hub_trending"][0]["slug"] == slug and t["rising"] == {}
    assert c.get("/v1/catalogue/hardware-match", params={"device": "cpu", "ram_gb": 16}).json()["items"]
    assert c.get("/v1/catalogue/resources/none").status_code == 404
    assert c.post("/v1/intel/submit/prompts", json={}).status_code == 503


def test_local_growth_needs_a_real_baseline(local):
    s, c = local
    r = s.upsert(HuggingFaceModels.map(HF))
    today = datetime.now(UTC).date()
    s.snapshots = {r.slug: {"hf_downloads": {(today - timedelta(days=8)).isoformat(): 1000, today.isoformat(): 5000}}}
    m = c.get("/v1/intel/trends").json()["rising"]["hf_downloads"][0]
    assert (m["from"], m["to"], m["change_pct"]) == (1000, 5000, 400.0)


def test_local_topics_need_papers_covering_both_windows(local):
    s, c = local
    at = datetime.now(UTC)

    def paper(i, days):
        return Row(slug=str(i), title="t", abstract="", authors=[], topics=["agents"], code_urls=[],
                   published_at=at - timedelta(days=days), discovered_at=at)

    s.papers = {"1": paper(1, 1)}
    assert c.get("/v1/intel/trends").json()["research_topics"] == []
    s.papers["2"] = paper(2, 13.5)
    assert c.get("/v1/intel/trends").json()["research_topics"][0]["previous_window"] == 1


def test_connector_records_stay_valid():
    assert prepare(HuggingFaceModels.map(HF))["resource_type"] == "models"
    json.dumps(HuggingFaceModels.map(HF)["attributes"])


@pytest.mark.asyncio
async def test_arxiv_keeps_earlier_pages_when_a_deep_page_fails(monkeypatch):
    from app.intel import papers

    monkeypatch.setattr(papers, "parse_arxiv", lambda text: [{"slug": str(i)} for i in range(2)])
    seen = []

    def handler(req):
        seen.append(req.url.params["start"])
        return httpx.Response(200 if req.url.params["start"] == "0" else 500, text="")

    conn = papers.ArxivConnector(client(handler), delay=0)
    assert len(await conn.fetch(limit=10, page_size=2)) == 2 and seen == ["0", "2", "2", "2"]


@pytest.fixture
def naps(monkeypatch):
    """Record waits instead of sitting through them."""
    slept = []

    async def nap(seconds):
        slept.append(seconds)

    monkeypatch.setattr("app.catalogue.connectors.asyncio.sleep", nap)
    return slept


@pytest.mark.asyncio
async def test_github_waits_as_long_as_the_rate_limit_asks(naps):
    answers = [httpx.Response(403, headers={"retry-after": "30"}), httpx.Response(200, json={"items": []})]
    c = GitHubNew(client(lambda req: answers.pop(0)), topics=["ai-agents"])
    assert [r async for r in c.records(10)] == [] and 31.0 in naps and not answers


@pytest.mark.asyncio
async def test_one_failed_github_topic_does_not_hide_the_others(naps):
    def handler(req):
        if "topic:ai-agents" in req.url.params["q"]:
            return httpx.Response(422, json={})
        return httpx.Response(200, json={"items": [{"full_name": "a/voice", "stargazers_count": 12}]})

    got = []
    with pytest.raises(SourceUnavailable, match="1 of 2 topics failed"):
        async for r in GitHubNew(client(handler), topics=["ai-agents", "voice-ai"]).records(10):
            got.append(r["slug"])
    assert got == ["gh-a-voice"]


def test_a_plain_refusal_is_not_treated_as_a_rate_limit():
    assert rate_limit_wait(httpx.Response(403, text="Forbidden")) is None
    assert rate_limit_wait(httpx.Response(429)) == 60.0
