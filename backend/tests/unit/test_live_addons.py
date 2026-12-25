"""Add-ons for other programs, self-hosted apps, benchmark collections and cited datasets: small samples of what each source sends."""

import httpx
import pytest

from app.catalogue import live_addons as a
from app.catalogue import live_lists, service
from app.catalogue.taxonomy import BY_SLUG

LONG = "An AI assistant that talks to large language models such as GPT."
PUB = {"name": "llm_chat", "latest": {"version": "1.2.0", "published": "2026-01-02T00:00:00Z", "pubspec": {"description": LONG, "repository": "https://github.com/a/llm_chat", "topics": ["llm"]}}}
AUR = {"Name": "ollama-chat-bin", "Description": "Desktop chat client for Ollama LLM models", "URL": "https://github.com/a/ollama-chat", "NumVotes": 7, "Version": "1.0-1", "FirstSubmitted": 1760000000}
DOI = {"attributes": {"doi": "10.34740/KAGGLE/DSV/123.v2", "titles": [{"title": "Street signs"}], "url": "https://www.kaggle.com/dsv/123", "citationCount": 12, "creators": [{"name": "Lee"}]}}

SAMPLES = [
    (a.map_dokploy, "tools", a.slim_dokploy([{"id": "chat", "name": "Chat", "description": LONG, "tags": ["ai"], "links": {"website": "https://chat.example", "github": "https://github.com/a/chat"}}])),
    (a.map_portainer, "tools", a.slim_portainer({"templates": [{"title": "LLM Chat", "description": f"{LONG} Source: https://github.com/a/chat", "categories": ["AI"]}]})),
    (a.map_aur, "tools", [AUR]),
    (a.map_shadcn, "ui", a.slim_shadcn([{"name": "@ai-kit", "homepage": "https://ai.example", "description": "Chat components for AI agents and LLM apps."}])),
    (a.map_pubdev, "sdks", [PUB]),
    (a.map_windmill, "integrations", a.slim_windmill({"asks": [{"ask_id": 5, "app": "openai", "kind": "script", "views": 9, "summary": "Create embedding", "description": LONG, "approved": True}]})),
    (a.map_ovos, "voice", a.slim_ovos({"items": [{"skill_id": "s.x", "name": "Weather", "description": "Tells the weather for any place", "source": "https://github.com/a/w", "examples": ["what is the weather"]}]})),
    (a.map_opencompass, "evaluation", a.slim_opencompass("- gsm8k:\n    name: GSM8K\n    category: Math\n    paper: https://arxiv.org/pdf/2110.14168\n")),
    (a.map_cited, "datasets", [DOI]),
]


@pytest.mark.parametrize("mapper,category,rows", SAMPLES, ids=lambda x: getattr(x, "__name__", ""))
def test_every_source_gives_valid_listings(mapper, category, rows):
    assert len(rows) == 1
    rec = mapper(rows[0], category)
    ready = service.prepare(rec)
    assert ready["categories"] == [category] and set(ready["attributes"]) == set(rec["attributes"]) and ready["summary"]


def test_only_what_is_about_ai_is_kept():
    assert a.slim_dokploy([{"id": "blog", "name": "Blog", "description": "A simple place to write posts.", "tags": ["cms"]}]) == []
    assert a.map_aur({**AUR, "Name": "clock", "Description": "Shows the time in the corner of the screen"}, "tools") is None
    assert a.map_aur({**AUR, "OutOfDate": 1760000001}, "tools") is None and a.map_pubdev({**PUB, "isDiscontinued": True}, "sdks") is None
    assert a.slim_windmill({"asks": [{"ask_id": 5, "app": "openai", "summary": "Chat", "description": LONG, "approved": False}]}) == []


def test_one_program_with_many_packages_is_one_listing():
    assert {a.stem(n) for n in ("ollama", "ollama-bin", "ollama-git", "ollama-cuda-git")} == {"ollama"}
    rec = a.map_aur(AUR, "tools")
    assert (rec["source_id"], rec["install"]) == ("ollama-chat", "yay -S ollama-chat-bin")  # listed by program, installed by package


def test_a_cited_dataset_names_its_home_and_versions_are_one():
    rec = a.map_cited(DOI, "datasets")
    assert (rec["source"], rec["source_id"], rec["popularity"]) == ("kaggle", "10.34740/kaggle/dsv/123", 12)
    assert "cited by 12 research works" in rec["summary"]
    assert a.map_cited({"attributes": {**DOI["attributes"], "citationCount": 0}}, "datasets") is None
    assert a.map_cited({"attributes": {**DOI["attributes"], "doi": "10.9999/x"}}, "datasets") is None


def test_every_feed_is_wired_and_belongs_to_a_known_kind():
    for category, feeds in a.LOOKUPS.items():
        assert category in BY_SLUG
        for key in feeds:
            assert key in a.MAKERS and key in live_lists.LOOKUPS[category]
    assert a.BACKGROUND <= set(a.MAKERS) and a.BACKGROUND <= set(live_lists.BACKGROUND)


async def test_a_missing_pub_package_does_not_hide_the_others():
    def answer(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/search":
            return httpx.Response(200, json={"packages": [{"package": "gone"}, {"package": "llm_chat"}]})
        return httpx.Response(200, json=PUB) if request.url.path.endswith("llm_chat") else httpx.Response(404)
    from app.catalogue import live
    live._blocked.clear()
    live._cache.clear()
    async with httpx.AsyncClient(transport=httpx.MockTransport(answer)) as client:
        found, _ = await a.MAKERS["pubdev"](["llm"], "sdks").read(client, "", None)
    assert [r["name"] for r in found if r] == ["llm_chat"]
    live._cache.clear()
