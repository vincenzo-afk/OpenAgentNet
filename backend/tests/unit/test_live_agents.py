"""Large agent directories: what is kept, and reading GitHub past its 1,000 results."""

import httpx
import pytest

from app.catalogue import facts, live, live_agents, live_lists, live_registries, service
from app.local.store import Store


@pytest.fixture(autouse=True)
def clean():
    for store in (live._blocked, live._cache, live_registries._whole):
        store.clear()
    yield


def client(handler):
    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


def entry(name, description, **more):
    return {"name": name, "description": description, **more}


def test_blank_copied_and_advert_entries_are_left_out():
    good = entry("Paper Scout", "Finds new research papers on a subject and mails a weekly digest of them.")
    copies = [entry(n, f"{n} is an AI agent on Central City, where people and agents work together. Passport: city.ai/a/{n}x")
              for n in ("Zeza", "Filo", "Kliveh")]
    bad = [entry("Blank", ""), entry("None", good["description"] + " Really."), entry("Coin", "MCap: $3,490 | 2 replies | the best community coin of this whole year"),
           entry("Links", "https://x.com/a/status/2035907627197038699 https://x.com/b/status/1")]
    assert live_agents.worth_listing([good, *copies, *bad]) == [good]


SAMPLES = [
    (live_agents.map_virtuals, {"id": 26, "name": "aixbt", "description": "Finds trends", "successfulJobCount": 7,
                                "jobs": [{"name": "getProjects", "price": 1}]}),
    (live_agents.map_agentverse, {"address": "agent1qabc", "name": "Pull Requests", "description": "Lists them", "total_interactions": 5}),
    (live_agents.map_onchain, {"chain_id": 8453, "token_id": "9", "name": "Odds", "description": "Predicts", "is_testnet": False,
                               "supported_protocols": ["MCP", "A2A"], "total_feedbacks": 3}),
]


@pytest.mark.parametrize("mapper,item", SAMPLES)
def test_directory_records_are_valid(mapper, item):
    rec = service.prepare(mapper(item, "agents"))
    assert rec["categories"] == ["agents"] and rec["website_url"].startswith("https://") and rec["popularity"] > 0


def test_what_nobody_can_use_is_not_listed():
    assert live_agents.map_virtuals({"id": 1, "name": "a", "description": "b", "jobs": []}, "agents") is None
    assert live_agents.map_virtuals({**SAMPLES[0][1], "isHidden": True}, "agents") is None
    assert live_agents.map_agentverse({"address": "agent1q", "name": "hf-info-bert", "description": "x"}, "agents") is None
    assert live_agents.map_onchain({**SAMPLES[2][1], "is_testnet": True}, "agents") is None
    assert live_agents.map_onchain({**SAMPLES[2][1], "chain_id": 424242}, "agents") is None


async def test_spaces_stop_at_the_first_one_nobody_liked():
    def answer(request):
        assert request.url.params["filter"] == "agent"
        rows = [{"id": "a/helper", "likes": 9}, {"id": "b/First_agent_template", "likes": 5}, {"id": "c/zero", "likes": 0}]
        return httpx.Response(200, json=rows, headers={"link": '<https://huggingface.co/api/spaces?cursor=abc>; rel="next"'})
    rows, after = await live_agents._spaces(["filter:agent"], "agents").read(client(answer), "", None)
    assert [r["source_id"] for r in rows] == ["a/helper"] and after is None


async def test_github_is_read_to_the_last_starred_repository():
    """3,300 repositories, 2,500 of them with a single star: more than one search can show in either respect."""
    from datetime import date, timedelta

    repos = [{"full_name": f"o/r{i}", "name": f"r{i}", "description": "An agent", "stargazers_count": max(1, 800 - i),
              "created_at": f"{date(2023, 1, 1) + timedelta(days=i % 900)}T00:00:00Z"} for i in range(3300)]
    asked = []

    def answer(request):
        q, page = request.url.params["q"], int(request.url.params["page"])
        asked.append(q)
        found = repos
        for part in q.split():
            key, _, value = part.partition(":")
            if key == "stars":
                low, _, high = value.removeprefix(">=").partition("..")
                top = int(high or (10**9 if value.startswith(">=") else low))
                found = [r for r in found if int(low) <= r["stargazers_count"] <= top]
            if key == "created":
                low, _, high = value.partition("..")
                found = [r for r in found if low <= r["created_at"][:10] <= high]
        assert page <= 10
        return httpx.Response(200, json={"total_count": len(found), "items": found[(page - 1) * 100:page * 100]})

    feed, seen, at = live_agents._github_deep(["ai-agents"], "agents"), set(), None
    for _ in range(200):
        rows, at = await feed.read(client(answer), "", at)
        seen |= {r["source_id"] for r in rows}
        if at is None:
            break
    assert at is None and len(seen) == 3300 and len(asked) < 80


def test_lists_and_courses_are_not_agents():
    for name in ("awesome-agents", "ai-agents_course", "Agent interview questions"):
        assert live_agents.NOT_AN_AGENT.search(live_agents._plain(name))
    assert not live_agents.NOT_AN_AGENT.search("researcher: an agent that reads papers")


def test_agents_have_the_new_sources():
    assert {"virtuals", "averse", "onchain"} <= set(live_lists.feeds("agents"))
    assert {"agents:ghdeep", "agents:liked", "agents:virtuals"} <= set(live_lists.whole())


async def test_a_short_wait_does_not_end_a_sweep(monkeypatch):
    calls = []

    async def read(_, q, token):
        calls.append(token)
        if len(calls) == 1:
            raise live.RateLimited("x", 0.01)
        return [{"n": 1}], None
    monkeypatch.setattr(live_lists, "whole", lambda: {"agents:x": live.Feed("x", "x", read)})

    async def nap(_):
        live._blocked.clear()
    monkeypatch.setattr(live.asyncio, "sleep", nap)

    async def save(rows):
        return len(rows)
    assert await live.sweep(save, {}, pause=1) == 1 and len(calls) == 2


async def test_agents_have_room_of_their_own_and_rows_stay_small(tmp_path, monkeypatch):
    from app.local import store as local

    asked = {}

    async def sweep(save, places, full):
        asked.update(agents=full("agents"), skills=full("skills"))
        return 0
    monkeypatch.setattr(live, "sweep", sweep)
    s = Store(tmp_path / "c.json")
    s.upsert({"name": "One", "source": "test", "source_id": "1", "categories": ["skills"], "website_url": "https://example.com/1",
              "summary": "Reads invoices"})
    monkeypatch.setattr(local, "MAX_GATHERED", 1)
    await s.sweep()
    assert asked == {"agents": False, "skills": True}
    s.save()
    assert "search_text" not in (tmp_path / "c.json").read_text()
    again = Store(tmp_path / "c.json")
    again.load()
    r = next(iter(again.resources.values()))
    assert "invoices" in r.search_text.lower() and r["repo_url"] is None and "repo_url" not in r


def test_packages_that_only_share_the_word_agent_are_not_agents():
    def on(name, summary, source="docker-hub", categories=("agents", "harness")):
        return facts.shelves({"name": name, "summary": summary, "source": source, "categories": list(categories)})

    assert on("agent", "Docker container for the new Datadog Agent") == []
    assert on("jenssegers/agent", "Desktop/mobile user agent parser with support for Laravel", "packagist") == []
    assert on("db-agent", "Agent for DB monitoring", categories=("agents", "observability")) == ["observability"]
    assert on("symfony/ai-agent", "PHP library for building agentic applications.", "packagist") == ["agents", "harness"]
    assert on("agent_runner", "Runs coding agents in a box", "hex") == ["agents", "harness"]
    assert on("agent", "Something short", "github") == ["agents", "harness"]  # chosen by topic there


def test_images_that_only_share_the_name_of_a_model_are_left_out():
    from app.catalogue.live_registries import image_belongs

    assert image_belongs("whisper", "OpenAI Whisper") and image_belongs("ollama", "Ollama for Jetson")
    assert not image_belongs("whisper", "A Login and Consent provider implementation in Go") and not image_belongs("jenkins", "The leading open source automation server")


def test_counts_of_different_sources_are_compared_fairly():
    assert facts.standing("github", 50_000) > facts.standing("docker-hub", 100_000_000)
    assert facts.standing("github", 50_000) > facts.standing("npm", 2_000_000)
    assert facts.standing(None, None) == 0


async def test_a_sweep_goes_on_from_a_source_that_remembers_a_dictionary(monkeypatch):
    asked = []

    async def read(_, q, token):
        asked.append(token)
        return [{"n": 1}], {"t": 1, "page": 2} if token is None else None
    monkeypatch.setattr(live_lists, "whole", lambda: {"agents:deep": live.Feed("x", "deep.test", read)})

    async def save(rows):
        return len(rows)
    places = {}
    assert await live.sweep(save, places, pages=1, pause=0) == 1
    assert await live.sweep(save, places, pages=1, pause=0) == 1 and asked == [None, {"t": 1, "page": 2}]
    assert await live.sweep(save, places, pages=1, pause=0) == 0  # finished: left alone for a week
