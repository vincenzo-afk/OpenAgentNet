"""Lessons, tests, voices, browser models, packed servers and more lists: small samples of what each source sends."""

import pytest

from app.catalogue import live_lists, service
from app.catalogue import live_shelves as h
from app.catalogue.taxonomy import BY_SLUG

LESSON = {"uid": "learn.x", "title": "Build an AI agent", "summary": "<p>Learn how to build an AI agent that answers questions.</p>", "url": "https://learn.microsoft.com/en-us/training/modules/x/?WT.mc_id=api",
          "duration_in_minutes": 33, "levels": ["beginner"], "products": ["azure-openai"], "popularity": 0.9}
TEST = {"href": "evals/boolq/index.html", "title": "BoolQ", "section": "", "text": "⚠️ External evaluation.\n\nSource: a/b@1\n\nBoolQ is a benchmark of natural questions with yes or no answers."}
VOICES = {"tts_models": {"en": {"ljspeech": {"glow-tts": {"description": "", "license": "MPL"}}}}, "vocoder_models": {"en": {"x": {"y": {}}}}}
WEB = '''{
      model:
        "https://huggingface.co/mlc-ai/phi-1_5-q4f32_1-MLC/resolve/1/",
      model_id: "phi-1_5-q4f32_1-MLC",
      vram_required_MB: 2048,
    },
    {
      model: "https://huggingface.co/mlc-ai/phi-1_5-q4f16_1-MLC/resolve/2/",
      model_id: "phi-1_5-q4f16_1-MLC",
      vram_required_MB: 1024,
    },'''
PACKED = {"data": {"servers": [{"name": "io.x/dolt", "title": "Dolt", "description": "Version control for SQL databases over MCP", "repository": {"url": "https://github.com/dolthub/dolt-mcp"},
                                "packages": [{"registryType": "oci", "identifier": "ghcr.io/x/dolt:1"}]}],
                   "skills": [{"name": "audit", "title": "Audit", "description": "Find similar bugs across a whole codebase", "status": "active", "repository": {"url": "https://github.com/a/skills"},
                               "packages": [{"registryType": "git", "url": "https://github.com/a/skills", "ref": "abc", "subfolder": "audit"}]}]}}
HOSTED = """### Analytics
- [Plain](https://plain.example) - Counts the visitors of your website. `MIT` `Docker`
- [Smart](https://smart.example) `⚠` - Dashboards with an AI assistant that explains them. ([Demo](https://d.example), [Source Code](https://github.com/a/smart)) `Apache-2.0` `Docker`
### Generative Artificial Intelligence (GenAI)
- [Box](https://box.example) - Chat with whatever you run at home. ([Source Code](https://github.com/a/box)) `MIT` `Python`
### Groupware
"""


def records():
    toolhive = {x["place"]: x for x in h.slim_toolhive(PACKED)}
    return [("workflows", h.map_learn(h.slim_learn({"modules": [LESSON]})[0], "workflows")), ("evaluation", h.map_inspect(h.slim_inspect([TEST])[0], "evaluation")),
            ("voice", h.map_coqui(h.slim_coqui(VOICES)[0], "voice")), ("models", h.map_webllm(h.slim_webllm(WEB)[0], "models")),
            *((c, h.map_toolhive(toolhive[c], c)) for c in ("mcp-servers", "skills")), ("tools", h.map_selfhosted(h.slim_selfhosted(HOSTED)[0], "tools"))]


@pytest.mark.parametrize("n", range(7))
def test_every_source_gives_a_listing_the_catalogue_accepts(n):
    category, rec = records()[n]
    assert rec["resource_type"] == category and len(rec["summary"]) > 20
    service.prepare(dict(rec))


def test_details_are_the_source_s_own():
    got = dict(records())
    assert got["workflows"]["website_url"].endswith("/x/") and "33 minutes" in got["workflows"]["summary"] and got["workflows"]["popularity"] == 0
    assert got["evaluation"]["summary"].startswith("BoolQ is a benchmark")
    assert h.slim_learn({}) == [] and h.map_learn({**h.slim_learn({"modules": [LESSON]})[0], "name": "SQL", "description": "Learn how to set up a small database."}, "workflows") is None


def test_one_model_however_often_it_is_packed():
    rows = h.slim_webllm(WEB)
    assert len(rows) == 1 and (rows[0]["name"], rows[0]["kinds"]) == ("phi-1.5", 2)
    rec = h.map_webllm(rows[0], "models")
    assert rec["attributes"]["min_vram_gb"] == 1.0 and rec["website_url"].endswith("q4f16_1-MLC")


def test_a_skill_points_to_its_own_folder_and_a_server_to_its_code():
    got = dict(records())
    assert got["skills"]["website_url"] == "https://github.com/a/skills/tree/abc/audit" and got["skills"]["repo_url"] is None
    assert got["mcp-servers"]["repo_url"] == "https://github.com/dolthub/dolt-mcp" and got["mcp-servers"]["package"] == {"docker": "ghcr.io/x/dolt:1"}


def test_hosted_apps_are_about_ai_and_keep_their_licence():
    rows = h.slim_selfhosted(HOSTED)
    assert [(r["name"], r["license"], r["code"]) for r in rows] == [("Smart", "Apache-2.0", "https://github.com/a/smart"), ("Box", "MIT", "https://github.com/a/box")]
    assert rows[0]["description"] == "Dashboards with an AI assistant that explains them."


def test_lists_give_tools_not_reading():
    e = {"name": "Tool", "description": "Turns a sketch into a picture with AI", "url": "https://tool.example/", "top": "image", "under": "services"}
    assert h._tool(e)
    for no in ({"url": "https://arxiv.org/abs/1"}, {"url": "https://a.example/blog/x"}, {"name": "Introducing Tool"}, {"description": "Short"}, {"url": "#top"}):
        assert not h._tool({**e, **no})


def test_every_feed_is_wired_and_belongs_to_a_known_kind():
    others = (live_lists.live_more, live_lists.live_wide, live_lists.live_extra, live_lists.live_addons, live_lists.live_hubs)
    assert not set(h.MAKERS) & {k for m in others for k in m.MAKERS}
    for category, feeds in h.LOOKUPS.items():
        assert category in BY_SLUG
        for key in feeds:
            assert key in live_lists.LOOKUPS[category] and live_lists.MAKERS[key] is h.MAKERS[key]
    assert h.BACKGROUND <= set(live_lists.BACKGROUND) and set(h.MIXED) <= set(live_lists.MIXED)
