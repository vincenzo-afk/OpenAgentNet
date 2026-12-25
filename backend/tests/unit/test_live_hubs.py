"""Prompt, template and app hubs, training environments, map data and longer lists: small samples of what each source sends."""

import httpx
import pytest

from app.catalogue import live
from app.catalogue import live_hubs as h
from app.catalogue import live_lists, service
from app.catalogue.live_registries import _whole
from app.catalogue.taxonomy import BY_SLUG

LONG = "An AI assistant that talks to large language models such as GPT."
PROMPT = {"full_name": "ann/rag-answer", "repo_handle": "rag-answer", "owner": "ann", "repo_type": "prompt", "description": LONG, "tags": ["RAG"], "restricted_mode": False,
          "created_at": "2024-03-01T10:00:00.123456", "num_likes": 0, "num_downloads": 0}
PART = {"name": "code-reviewer", "path": "development/code-reviewer.md", "category": "development", "downloads": 12, "description": "Reviews code for bugs and style.\n\n<example>\nuser: hi",
        "skillspector": {"severity": "LOW"}}
PARTS = {kind: [] for kind in h.PARTS} | {"agents": [PART]}
NODE = {"author": "Ann", "title": "ComfyUI-Matte", "reference": "https://github.com/Ann/ComfyUI-Matte", "description": "An implementation of [a/Video Matting](https://github.com/x/y) for ComfyUI"}
APP = {"slug": "github-com-ann-chat", "repoUrl": "https://github.com/ann/chat", "title": "Chat", "description": LONG, "pinokio": True, "listed": True, "status": "active", "checkinsCount": 5,
       "tags": [{"tag": "#chat", "count": 3}, {"tag": "10", "count": 1}]}
ENV = {"name": "sql-gym", "description": "A stateful gym where agents answer questions with SQL queries.", "visibility": "PUBLIC", "owner": {"name": "ann", "type": "user"}, "stars": 3,
       "created_at": "2026-12-01T00:00:00", "latest_version": "0.1.0", "tags": []}
LAYER = {"title": "Reef Map: Depth", "docs": "https://gee-community-catalog.org/projects/reef/", "provider": "Reef Lab", "tags": "Reef, Ocean", "thematic_group": "Oceans and Shorelines",
         "license": "Creative Commons Attribution 4.0 International"}
SCENE = {"id": "NASA/X/1", "title": "Soil moisture daily", "asset_url": "https://developers.google.com/earth-engine/datasets/catalog/NASA_X_1", "provider": "NASA", "tags": "soil-moisture, daily",
         "startyear": "2015", "endyear": "2024"}
KERNEL = {"id": "kernels-community/flash", "likes": 21, "downloads": 90, "private": False, "tags": ["kernel", "license:apache-2.0"], "createdAt": "2026-04-03T20:52:09.000Z",
          "supportedDriverFamilies": ["cuda"]}
IMAGE = {"alias": "calm-shrimp", "type": "model", "staging": None, "download_count": 15.0, "created_at": 1751410379,
         "manifest": {"name": "Neuron model", "description": "Finds neurons in electron microscopy images", "license": "CC-BY-4.0", "authors": [{"name": "Ann"}], "tags": ["unet"],
                      "uploader": {"email": "someone@example.org"}}}
MODULE = {"field_project_machine_name": "ai_chat", "field_project_type": "full", "title": "AI Chat", "body": {"summary": "", "value": f"<p>{LONG}</p>"}, "created": "1678167891",
          "field_project_license": {"title": "GNU General Public License, version 2 or later"}, "project_usage": {"1.0.x": 40, "2.0.x": "2"}}
PACKAGE = {"scope": "ann", "name": "llm-kit", "description": LONG, "latestVersion": "1.0.0", "githubRepository": {"owner": "ann", "name": "llm-kit"}, "createdAt": "2026-01-02T00:00:00Z"}
HELM = """run_groups:
- {name: core, display_name: Core, description: The scenarios where we evaluate all the models., subgroups: [boolq]}
- name: boolq
  display_name: BoolQ
  description: The BoolQ benchmark for yes/no question answering [(Clark et al., 2019)](https://aclanthology.org/N19-1300/).
  taxonomy: {task: question answering}
- {name: stories, display_name: Stories, description: "Currently, we prioritize other tasks."}
"""
TASKS = "| Task | Description | Language |\n|---|---|---|\n| [gsm8k](gsm8k/README.md) | Grade school math word problems. | English |\n"
RST = """Health
------

* |OK_ICON| `Heart rates - Heart rates of 200 people at rest and while [...] <https://heart.example/data>`_ [`Meta <https://github.com/x>`_]
* |FIXME_ICON| `Gone - This one no longer answers when it is opened <https://gone.example>`_
* |OK_ICON| `Old - An old page without encryption <http://old.example>`_ [`Meta <https://github.com/x>`_]
"""
BEST = "categories:\n- {category: db, title: Databases}\nprojects:\n- {github_id: ann/sql-mcp, category: db, description: Lets an assistant query SQL databases.}\n"

SAMPLES = [
    (h.map_langhub, "skills", [PROMPT]),
    (h.map_claude_part, "coding-agents", h.slim_claude_parts(PARTS)),
    (h.map_comfy_manager, "workflows", h.slim_comfy_manager({"custom_nodes": [NODE]})),
    (h.map_pinokio, "tools", [APP]),
    (h.map_prime, "evaluation", [ENV]),
    (h.map_lmeval, "evaluation", h.slim_lmeval(TASKS)),
    (h.map_helm, "evaluation", h.slim_helm(HELM)),
    (h.map_bioimage, "models", h.slim_bioimage([IMAGE])),
    (h.map_argos, "models", [{"code": "translate-sq_en", "from_name": "Albanian", "to_name": "English", "package_version": "1.9", "links": ["https://argos-net.com/x"]}]),
    (h.map_kernel, "tooling", [KERNEL]),
    (h.map_gee, "datasets", h.slim_gee([LAYER, {**LAYER, "title": "Reef Map: Colour"}])),
    (h.map_earth, "datasets", h.slim_earth([SCENE])),
    (h.map_public_data, "datasets", h.slim_public_data(RST)),
    (h.map_drupal, "plugins", [MODULE]),
    (h.map_jsr, "sdks", [PACKAGE]),
    (h._listed_mcp, "mcp-servers", h.slim_best_mcp(BEST)),
]


@pytest.mark.parametrize("mapper,category,rows", SAMPLES, ids=lambda x: getattr(x, "__name__", ""))
def test_every_source_gives_valid_listings(mapper, category, rows):
    assert len(rows) == 1
    rec = mapper(rows[0], category)
    ready = service.prepare(rec)
    assert ready["categories"] == [category] and set(ready["attributes"]) >= set(rec["attributes"]) and ready["summary"]
    assert "@" not in ready["summary"] and "example.org" not in str(rec)  # no addresses of uploaders


def test_what_the_hubs_mark_as_risky_broken_or_paid_for_is_left_out():
    assert h.map_langhub({**PROMPT, "tags": ["apify"]}, "skills") is None and h.map_langhub({**PROMPT, "description": None}, "skills") is None
    assert h.map_langhub({**PROMPT, "original_repo_id": "1"}, "skills") is None and h.map_langhub({**PROMPT, "full_name": "ann/bug_to_user_story_v2"}, "skills") is None
    assert h.slim_claude_parts(PARTS | {"agents": [{**PART, "skillspector": {"severity": "CRITICAL"}}]}) == []
    assert h.slim_comfy_manager({"custom_nodes": [{**NODE, "title": "Matte (UNSAFE)"}]}) == []
    for change in ({"pinokio": False}, {"status": "error"}, {"listed": False}, {"title": "Clock", "description": "Shows the time in the corner of the screen"}):
        assert h.map_pinokio({**APP, **change}, "tools") is None
    assert h.map_prime({**ENV, "visibility": "PRIVATE"}, "evaluation") is None and h.map_prime({**ENV, "description": "test 2"}, "evaluation") is None
    assert h.map_kernel({**KERNEL, "downloads": 0}, "tooling") is None and h.map_jsr({**PACKAGE, "latestVersion": None}, "sdks") is None
    assert h.map_drupal({**MODULE, "title": "Colours", "body": {"value": "Changes the colours of your site"}}, "plugins") is None


def test_numbers_and_licences_are_the_source_s_own():
    assert h.map_langhub(PROMPT, "skills")["popularity"] == 0  # the public list gives no counts
    drupal = h.map_drupal(MODULE, "plugins")
    assert (drupal["popularity"], drupal["license"]) == (42, "gpl-2.0-or-later")
    assert h.map_drupal({**MODULE, "field_project_license": [], "project_usage": None}, "plugins")["license"] is None
    assert h.map_kernel(KERNEL, "tooling")["popularity"] == 21  # likes, not downloads
    part = h.map_claude_part(h.slim_claude_parts(PARTS)[0], "coding-agents")
    assert (part["summary"], part["popularity"]) == ("Reviews code for bugs and style.", 12)


def test_layers_of_one_dataset_are_one_listing():
    rec = h.map_gee(h.slim_gee([LAYER, {**LAYER, "title": "Reef Map: Colour", "license": "custom"}])[0], "datasets")
    assert (rec["name"], rec["license"]) == ("Reef Map", None) and "2 layers" in rec["summary"]
    assert h._title(["Bulk density", "Clay content"]) == "Bulk density" and h._title(["Reef"]) == "Reef"
    assert "2015 to 2024" in h.map_earth(h.slim_earth([SCENE])[0], "datasets")["summary"]


def test_tables_are_read_like_lists():
    rows = h.tables("## Serving\n### Large Model Serving\n| Project | Details | Repository |\n| --- | --- | --- |\n| [Fast](https://github.com/a/fast) | Serves models fast. | x |\n")
    assert [(r["name"], r["under"], r["top"], r["description"]) for r in rows] == [("Fast", "large model serving", "serving", "Serves models fast.")]
    assert h.OPS[rows[0]["under"]] == "local-inference"


def test_every_feed_is_wired_and_belongs_to_a_known_kind():
    assert not set(h.MAKERS) & {k for m in (live_lists.live_more, live_lists.live_wide, live_lists.live_extra, live_lists.live_addons) for k in m.MAKERS}
    for category, feeds in h.LOOKUPS.items():
        assert category in BY_SLUG
        for key in feeds:
            assert key in h.MAKERS and key in live_lists.LOOKUPS[category] and live_lists.MAKERS[key] is h.MAKERS[key]
    assert h.BACKGROUND <= set(h.MAKERS) and h.BACKGROUND <= set(live_lists.BACKGROUND) and set(h.MIXED) <= set(live_lists.MIXED)


async def test_the_prompt_hub_goes_on_with_the_cursor_it_gave():
    asked = []

    def answer(request: httpx.Request) -> httpx.Response:
        asked.append(request.url.params.get("cursor"))
        return httpx.Response(200, json={"repos": [PROMPT, {**PROMPT, "tags": ["apify"]}], "next_cursor": None if asked[-1] else "abc"})
    live._blocked.clear()
    live._cache.clear()
    feed = h.MAKERS["langhub"]([""], "skills")
    async with httpx.AsyncClient(transport=httpx.MockTransport(answer)) as client:
        rows, at = await feed.read(client, "", None)
        assert (len(rows), at) == (1, "abc")
        assert (await feed.read(client, "", at))[1] is None and asked == [None, "abc"]
    live._cache.clear()


async def test_the_mcp_index_reads_one_file_per_topic():
    def answer(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, text="## Databases\n- [ann/sql-mcp](https://github.com/ann/sql-mcp): Lets an assistant query SQL databases.\n")
    live._blocked.clear()
    live._cache.clear()
    async with httpx.AsyncClient(transport=httpx.MockTransport(answer)) as client:
        rows, at = await h.MAKERS["mcpindex"](["databases", "search"], "mcp-servers").read(client, "", None)
    assert at == [1, 0] and rows[0]["subcategories"] == ["Community", "Databases"] and rows[0]["repo_url"] == "https://github.com/ann/sql-mcp"
    live._cache.clear()
    for url in [u for u in _whole if h.INDEX in u]:
        del _whole[url]
