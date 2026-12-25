"""Mappers for the lists in ``live_more``. The samples are cut down from what the sources really answered."""

import json

import httpx
import pytest

from app.catalogue import live, live_lists, live_registries, service
from app.catalogue import live_more as more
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
    (more.map_prompt, "skills", {"id": "cmx", "slug": "debt", "name": "Debt register", "description": "Collect debt items", "kind": "TEXT",
                                 "votes": 2, "author": "f", "group": "Coding", "tags": ["Tech Debt"], "at": "2026-12-21T07:20:11.475Z"}),
    (more.map_fabric, "skills", {"patternName": "agility_story", "description": "Generate user stories", "tags": ["DEVELOPMENT"]}),
    (more.map_instruction, "skills", {"title": "Agent Skills", "description": "d", "path": "instructions/agent-skills.instructions.md"}),
    (more.map_instruction, "plugins", {"title": "a11ied", "description": "d", "path": "plugins/a11ied", "version": "1.0.0", "tags": ["wcag"]}),
    (more.map_comfy_template, "workflows", {"name": "image_z", "title": "Z: Text to Image", "description": "d", "usage": 9743, "date": "2025-11-27",
                                            "tags": ["Image"], "models": ["Z"], "group": "Image", "username": "ComfyUI"}),
    (more.map_piece_template, "workflows", {"id": "XP0", "name": "Tickets", "description": "d", "pieces": ["@activepieces/piece-google-sheets"]}),
    (more.map_kestra, "workflows", {"id": "digest", "title": "Digest", "shortDescription": "d", "tags": ["ai"], "subTags": ["crm-&-ops"]}),
    (more.map_azd, "workflows", {"name": "RAG", "description": "d", "url": "https://github.com/Azure-Samples/rag", "tags": ["msft", "ai"]}),
    (more.map_composio, "integrations", {"slug": "gmail", "name": "Gmail", "category": "email", "toolCount": 63, "triggerCount": 1}),
    (more.map_node_red, "integrations", {"id": "@a/node-red-openai", "description": "OpenAI", "downloads": {"week": 7},
                                         "url": "https://flows.nodered.org/node/@a/node-red-openai"}),
    (more.map_goose, "mcp-servers", {"id": "fetch", "name": "Fetch", "description": "d", "command": "uvx mcp-server-fetch",
                                     "link": "https://github.com/modelcontextprotocol/servers/tree/main/src/fetch"}),
    (more.map_cursor_plugin, "plugins", {"name": "otter", "source": "third_party/otter", "description": "Search meetings"}),
    (more.map_sd, "plugins", {"name": "3D", "url": "https://github.com/a/sd-3d.git", "description": "d", "stars": 269, "tags": ["tab"]}),
    (more.map_joplin, "plugins", {"id": "x.jarvis", "name": "Jarvis", "description": "AI", "author": "Al <al@example.com>"}),
    (more.map_logseq, "plugins", {"id": "t", "name": "T", "repo": "a/t", "description": "AI"}),
    (more.map_melpa, "plugins", {"name": "gptel", "description": "LLM client", "url": "https://github.com/karthink/gptel"}),
    (more.map_napari, "plugins", {"name": "seg", "display_name": "Seg", "description": "d", "license": "BSD-3-Clause"}),
    (more.map_thunderbird, "plugins", {"slug": "ai_anywhere", "name": "AI Anywhere", "summary": {"en-US": "Ask ChatGPT"}, "average_daily_users": 4100,
                                       "categories": {"thunderbird": ["chat"]}, "url": "https://addons.thunderbird.net/en-US/thunderbird/addon/ai_anywhere/"}),
    (more.map_gnome, "plugins", {"uuid": "r@s.com", "name": "Reins AI", "link": "/extension/12210/reins-ai/", "downloads": 60, "description": "d"}),
    (more.map_brew, "tools", {"id": "lm-studio", "cask": True, "name": "LM Studio", "description": "Run local LLMs", "home": "https://lmstudio.ai/",
                              "installs": 5}),
    (more.map_flathub, "tools", {"app_id": "ai.jan.Jan", "name": "Jan", "summary": "Private offline AI assistant", "installs_last_month": 9180}),
    (more.map_appimage, "tools", {"name": "AI-Browser", "description": "AI Browser", "links": [{"type": "GitHub", "url": "J/AI-Browser"}]}),
    (more.map_fdroid, "tools", {"name": "Ox", "summary": "Chat with Ollama", "url": "https://f-droid.org/en/packages/io.ox"}),
    (more.map_coolify, "tools", {"id": "langfuse", "name": "langfuse", "description": "d", "docs": "https://langfuse.com/docs?utm_source=coolify.io"}),
    (more.map_truenas, "tools", {"id": "open-webui_community", "title": "Open WebUI", "description": "d", "home": "https://github.com/o/open-webui"}),
    (more.map_biotool, "tools", {"biotoolsID": "tl", "name": "TL", "description": "d", "homepage": "http://old.org", "cost": "Free of charge",
                                 "topic": [{"term": "Oncology"}], "license": "Other"}),
    (more.map_epoch_model, "models", {"name": "ESM2", "maker": "Meta AI,NYU", "domains": "Biology,Language", "description": "Proteins",
                                      "link": ["https://arxiv.org/abs/1"], "size": "33500000.0", "citations": "636.0", "at": "2022-07-21",
                                      "access": "Open weights (unrestricted)"}),
    (more.map_epoch_chip, "compute", {"name": "H100", "maker": "NVIDIA", "type": "GPU", "memory": "80000000000", "watts": "700.0"}),
    (more.map_datacite, "datasets", {"attributes": {"doi": "10.17632/6MJzttfc29.2", "titles": [{"title": "Lettuce Dataset"}], "descriptions": [
        {"description": "Images of lettuce plants with labels for their health."}], "publisher": "Mendeley Data", "citationCount": 1,
        "creators": [{"name": "Doe, Jo"}], "rightsList": [{"rightsIdentifier": "cc-by-4.0"}]}}),
    (more.map_physionet, "datasets", {"slug": "ehr", "name": "EHR", "description": "d", "access_policy": "Credentialed", "topics": ["ecg"]}),
    (more.map_curated, "tools", {"name": "Otio", "url": "https://otio.ai/", "description": "Research", "list": "a/list", "branch": "main", "under": "academia"}),
    (more.map_listed_mcp, "mcp-servers", {"name": "a/b", "url": "https://github.com/a/b", "description": "d", "list": "p/l", "branch": "main",
                                          "marks": " 🎖️ 🐍 ☁️", "under": "databases", "top": "server implementations"}),
]


@pytest.mark.parametrize("mapper,category,raw", SAMPLES)
def test_records_are_valid_listings_and_empty_ones_are_dropped(mapper, category, raw):
    rec = mapper(raw, category)
    ready = service.prepare(rec)
    assert ready["categories"][0] == category and rec["source_url"].startswith("https://")
    known = {service.slugify(s) for s in BY_SLUG[category].subcategories} | {"community"}
    assert set(ready["subcategories"]) <= known
    assert "@example.com" not in json.dumps(rec, default=str)
    assert mapper({}, category) is None


def test_every_reader_is_used_in_a_real_category():
    assert set(more.LOOKUPS) <= set(BY_SLUG) and set(more.SHELVES.values()) <= set(BY_SLUG)
    assert {k for v in more.LOOKUPS.values() for k in v} == set(more.MAKERS)
    read = {k.split(":")[1] for k in live_lists.whole()}
    assert set(more.MAKERS) <= read
    assert not more.BACKGROUND & set(live.feeds("datasets"))  # nobody waits for those


@pytest.mark.parametrize("name,text,wanted", [
    ("Jan", "Private offline AI assistant", True), ("chat-ai", "Talk to models", True), ("node-red-contrib-gpt", "tokens", True),
    ("Reader", "Works well without AI", False), ("Four in a row", "Play against the AI", False), ("Quake", "smarter AI enemies", False),
    ("Verbes", "j'ai appris le verbe", False), ("Dates", "End-of-life dates from endoflife.ai", False), ("Lagrange", "Browser for Gemini", False),
    ("node-red-pcf", "Driver for MCP23017 chips", False), ("Notes", "Summaries with OpenAI", True), ("Seg", "machine learning for images", True),
])
def test_general_stores_only_give_what_is_about_ai(name, text, wanted):
    assert more.about_ai(name, text) is wanted


def test_details_that_are_easy_to_get_wrong():
    by = {(m.__name__, c): m(raw, c) for m, c, raw in SAMPLES}
    assert not by["map_goose", "mcp-servers"]["repo_url"]  # a folder: the other servers of that repository are separate listings
    assert by["map_datacite", "datasets"]["source_id"] == "10.17632/6mjzttfc29"  # all versions are one listing
    assert more.map_datacite({"attributes": {**SAMPLES[28][2]["attributes"], "titles": [{"title": "Table 3 of a paper"}]}}, "datasets") is None
    assert by["map_physionet", "datasets"]["attributes"]["access"] == "gated"
    tool = by["map_biotool", "tools"]
    assert tool["website_url"] == "https://bio.tools/tl" and tool["license"] is None and tool["pricing"] == "free"
    model = by["map_epoch_model", "models"]
    assert model["attributes"] == {"availability": ["open-weight"], "modalities": ["text"], "parameters_b": 0.034} and model["popularity"] == 636
    assert more.map_epoch_model({**SAMPLES[26][2], "access": "Unreleased"}, "models") is None
    assert by["map_epoch_chip", "compute"]["summary"] == "GPU by NVIDIA for machine learning with 80 GB of memory and 700 W."
    mcp = by["map_listed_mcp", "mcp-servers"]
    assert mcp["attributes"] == {"languages": ["python"], "official": True} and mcp["subcategories"] == ["Official", "Databases"]
    assert by["map_composio", "integrations"]["summary"].endswith("with 63 actions and 1 trigger.")
    assert by["map_coolify", "tools"]["website_url"] == "https://langfuse.com/docs"
    server = more.map_brew({"id": "x-mcp-server", "name": "x-mcp-server", "description": "MCP Server for X"}, "tools")
    assert server["categories"] == ["tools", "mcp-servers"] and server["install"] == "brew install x-mcp-server"


def test_plain_automations_without_ai_are_left_out():
    def template(**more_fields):
        return {"id": "1", "name": "Invoices", "summary": "Creates invoices", "status": "PUBLISHED", "pieces": ["@activepieces/piece-xero"], **more_fields}

    rows = [template(), template(id="2", pieces=["@activepieces/piece-openai"]), template(id="3", summary="Sorted by AI"), template(id="4", status="DRAFT")]
    assert [t["id"] for t in more.slim_piece_templates({"data": rows})] == ["2", "3"]


def test_adult_entries_are_left_out():
    raw = {**SAMPLES[13][2], "description": "AI girlfriend chat"}
    assert more.map_joplin(raw, "plugins") and more._decent(more.map_joplin)(raw, "plugins") is None


LIST = """# Awesome
## Contents
- [Text](#text)
## Text
### Models
- [GPT-3](https://openai.com/x) - A model.
### Chatbots
- [ChatGPT](https://chatgpt.com) - Answers questions. [reviews](https://r.dev) #free #web
### 🌱 Starter AI Agents
*   [🎙️ Blog Agent](starter/blog/) - Turns a [blog](https://b.dev) into a podcast
"""
SERVERS = """## Clients
- [Client](https://github.com/c/c) - Not a server
## Server Implementations
### 📂 <a name="browser-automation"></a>Browser Automation
- [a/web](https://github.com/a/web) [![a/web MCP server](https://glama.ai/mcp/servers/a/web/badges/score.svg)](https://glama.ai/mcp/servers/a/web) 📇 🏠 - Opens pages - and reads them.
"""


@pytest.mark.asyncio
async def test_curated_lists_are_sorted_by_their_headings():
    def handler(req):
        return httpx.Response(200, text=SERVERS if "mcp-servers" in req.url.path else LIST if "steven2358" in req.url.path else "")

    async with client(handler) as c:
        every, after = await live_lists.whole()[":links"].read(c, "", None)
        agents, _ = await live_lists.feeds("agents")["links"].read(c, "", None)
        servers, _ = await live_lists.feeds("mcp-servers")["mcplists"].read(c, "", None)
    assert [(r["name"], r["resource_type"]) for r in every] == [("ChatGPT", "tools"), ("Blog Agent", "agents")] and after == [1, 0]
    assert every[0]["summary"] == "Answers questions. reviews" and [r["name"] for r in agents] == ["Blog Agent"]
    assert agents[0]["website_url"] == "https://github.com/steven2358/awesome-generative-ai/tree/main/starter/blog/" and not agents[0]["repo_url"]
    [web] = servers
    assert web["name"] == "web" and web["summary"] == "Opens pages - and reads them." and web["attributes"] == {"languages": ["typescript"]}
    assert web["subcategories"] == ["Community", "Browser"] and web["repo_url"] == "https://github.com/a/web"


@pytest.mark.asyncio
async def test_homebrew_reads_line_by_line_and_adds_install_counts():
    casks = "[\n" + ",\n".join(json.dumps(p) for p in (
        {"token": "a", "name": ["A"], "desc": "AI chat", "homepage": "https://a.dev", "version": "1,2"},
        {"token": "codex", "name": ["Codex"], "desc": "OpenAI coding agent", "homepage": "https://b.dev", "version": "3"},
        {"token": "old", "name": ["Old"], "desc": "AI chat", "deprecated": True}, {"token": "game", "name": ["Game"], "desc": "Racing"})) + "\n]"

    def handler(req):
        if "analytics" in req.url.path:
            return httpx.Response(200, json={"items": [{"cask": "codex", "count": "2,030,786"}, {"cask": "game", "count": "9"}]})
        return httpx.Response(200, text=casks if "cask" in req.url.path else "[]")

    async with client(handler) as c:
        rows, _ = await more._brew(["cask", "formula"], "tools").read(c, "", None)
    assert [(r["name"], r["popularity"], r["version"]) for r in rows] == [("Codex", 2030786, "3"), ("A", 0, "1")]
