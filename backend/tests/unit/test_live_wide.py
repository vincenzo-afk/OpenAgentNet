"""Mappers for the lists in ``live_wide``. The samples are cut down from what the sources really answered."""

import json
from datetime import date

import httpx
import pytest

from app.catalogue import live, live_lists, live_registries, service
from app.catalogue import live_wide as wide
from app.catalogue.taxonomy import BY_SLUG, validate_attributes


@pytest.fixture(autouse=True)
def clean():
    for store in (live._blocked, live._cache, live_registries._whole):
        store.clear()
    yield
    for store in (live._blocked, live._cache, live_registries._whole):
        store.clear()


def client(handler):
    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


LONG = "A description that is long enough to say what this entry is about."
HIT = {"objectID": "1", "title": "Show HN: Pidgeon – Email inboxes for AI agents", "url": "https://pidgeon.ai", "points": 10,
       "created_at": "2026-12-01T10:00:00Z", "created_at_i": 1796119200}
AGENT = {"id": "ms-agent/stock_data_agent", "owner": "ms-agent", "display_name": "Stock agent", "description": LONG, "framework": "ms-agent",
         "license": "Apache License 2.0", "categories": ["finance"], "custom_tags": None, "downloads": 3037, "created_at": "2026-08-28T05:59:57Z"}
SKILL = {"id": "@anthropics/skill-creator", "display_name": "skill-creator", "developer": "anthropics", "license": "", "category": "skill-management",
         "source_url": "https://github.com/anthropics/skills/tree/main/skill-creator", "downloads": 26390, "locales": {"en": {"description": LONG}}}
APP = {"id": "IndexTeam/IndexTTS-2.5", "display_name": "IndexTTS-2.5", "owner": "IndexTeam", "description": LONG, "likes": 1088, "status": "Running",
       "sdk_type": "gradio", "mcp_support": True, "license": "other"}
CORPUS = {"id": 23619, "resource_name": "DIALECT-COPA", "resource_type": "Corpus", "description": LONG, "source": "CLARIN.SI", "views": 241,
          "licences": ["Creative Commons Attribution Share Alike 4.0 International"], "languages": ["Slovenian"], "media_type": ["audio", "text"]}
DATASET = {"url": "https://paperswithcode.com/dataset/howsumm", "name": "HowSumm", "homepage": "https://github.com/odelliab/HowSumm", "description": LONG,
           "num_papers": 1, "license_name": "CC BY-NC-SA 3.0", "modalities": ["Texts"], "tasks": [{"task": "Document Summarization"}]}
BENCH = {"id": 18973, "title": "ICDAR 2027 Competition on License Plates", "description": LONG, "published": True, "participants_count": 51,
         "tags": [{"name": "Computer Vision"}], "created_when": "2026-12-01T00:00:00Z"}
MODEL = {"id": "inception/mercury-3", "name": "Mercury 3", "description": LONG, "tool_call": True, "limit": {"context": 1000000},
         "modalities": {"input": ["text"], "output": ["text"]}, "release_date": "2026-10-16"}
SAMPLES = [
    (wide.map_show_hn, "tools", HIT), (wide.map_ms_agent, "agents", AGENT), (wide.map_ms_skill, "skills", SKILL), (wide.map_ms_app, "tools", APP),
    (wide.map_elg, "datasets", CORPUS), (wide.map_pwc, "datasets", DATASET), (wide.map_codabench, "evaluation", BENCH), (wide.map_model, "models", MODEL),
    (wide.map_upscaler, "models", {"id": "4x-A", "name": "A", "scale": 4, "author": ["a", "b"], "license": "CC-BY-4.0", "tags": ["photo"], "date": "2020-10-20"}),
    (wide.map_vosk, "voice", {"name": "vosk-model-br-0.8", "lang_text": "Breton", "obsolete": "false", "size_text": "78.0MiB", "version": "0.8",
                              "url": "https://alphacephei.com/vosk/models/vosk-model-br-0.8.zip"}),
    (wide.map_joss, "tooling", {"title": "ollamar: An R package for running large language models", "state": "accepted", "doi": "10.21105/joss.07211",
                                "software_repository": "https://github.com/hauselin/ollama-r", "authors": [{"given_name": "H", "last_name": "Lin"}]}),
]


@pytest.mark.parametrize("mapper,category,raw", SAMPLES, ids=[f"{m.__name__}-{i}" for i, (m, _, _) in enumerate(SAMPLES)])
def test_every_mapper_gives_a_listing_with_its_source(mapper, category, raw):
    rec = mapper(raw, category)
    assert rec["resource_type"] == category and rec["name"] and rec["summary"] and rec["source_url"].startswith("https://")
    validate_attributes(rec["categories"], rec["attributes"])
    known = {service.slugify(s) for s in BY_SLUG[category].subcategories} | {"community", "hosted-demos"}
    assert set(service.prepare(rec)["subcategories"]) <= known
    assert mapper({}, category) is None


def test_licences_in_words_become_ids_only_when_they_are_clear():
    assert wide.written_out("Creative Commons Attribution Non Commercial Share Alike 4.0 International") == "cc-by-nc-sa-4.0"
    assert wide.written_out("CC BY-NC-SA 3.0") == "cc-by-nc-sa-3.0" and wide.written_out("Creative commons Attribution 4.0 International") == "cc-by-4.0"
    assert wide.written_out("MIT License") == "mit" and wide.written_out("CC0-1.0") == "cc0-1.0"
    for vague in ("CC BY", "Custom (research, non-commercial)", "other", "", None, "ELRA-END-USER-COMMERCIAL-1.0"):
        assert wide.written_out(vague) is None


def test_show_hn_entries_need_a_name_and_go_where_their_title_says():
    def place(title, **more):
        rec = wide.map_show_hn({**HIT, "title": f"Show HN: {title}", **more}, "")
        return rec and (rec["name"], rec["resource_type"])

    assert place("Pidgeon – Email inboxes for AI agents") == ("Pidgeon", "tools")
    assert place("Entity – an MCP server for AI apps") == ("Entity", "mcp-servers")
    assert place("Robin: An open-source AI agent that books travel") == ("Robin", "agents")
    assert place("KradleBench – AI evals in Minecraft") == ("KradleBench", "evaluation")
    assert place("Hall – Slack with an AI agent in every room") == ("Hall", "tools")
    assert place("I built an AI – it works really well") is None and place("AI-built browser games") is None
    assert place("Tables – a spreadsheet for the terminal") is None
    assert place("Pidgeon – Email inboxes for AI agents", url="https://a.dev/blog/pidgeon") is None
    assert place("Pidgeon – Email inboxes for AI agents", url=None) is None


def test_thin_entries_are_left_out():
    assert wide.map_ms_agent({**AGENT, "description": "I want you to act as a cyber security specialist."}, "agents") is None
    assert wide.map_ms_skill({**SKILL, "locales": {"zh": {"description": LONG}}}, "skills") is None
    assert wide.map_ms_app({**APP, "likes": 0}, "tools") is None and wide.map_ms_app({**APP, "status": "Stopped"}, "tools") is None
    assert wide.map_elg({**CORPUS, "source": "Zenodo"}, "datasets") is None and wide.map_elg({**CORPUS, "resource_name": "A (Processed)"}, "datasets") is None
    assert wide.map_elg({**CORPUS, "resource_type": "Tool/Service", "function_categories": ["Support operation Collection"]}, "tools") is None
    assert wide.map_pwc({**DATASET, "homepage": ""}, "datasets") is None
    assert wide.map_pwc({**DATASET, "name": "How do I change my Delta Airlines ticket?"}, "datasets") is None
    assert wide.map_codabench({**BENCH, "participants_count": 3}, "evaluation") is None
    assert wide.map_codabench({**BENCH, "title": "CENG466 Homework 4"}, "evaluation") is None
    assert wide.map_vosk({**SAMPLES[9][2], "obsolete": "true"}, "voice") is None


def test_language_resources_go_to_their_category():
    tool = {**CORPUS, "resource_type": "Tool/Service", "function_categories": ["Text Processing Collection"], "functions": ["Parsing"]}
    assert wide.map_elg(tool, "tools")["resource_type"] == "tools"
    speech = wide.map_elg({**tool, "function_categories": [wide.ELG_SPEECH], "access_rights": ["Licensed with a fee"]}, "tools")
    assert speech["resource_type"] == "voice" and speech["pricing"] == "paid"
    corpus = wide.map_elg(CORPUS, "datasets")
    assert corpus["license"] == "cc-by-sa-4.0" and corpus["attributes"]["modalities"] == ["audio", "text"] and corpus["subcategories"] == ["Speech"]


def test_hosted_models_are_joined_across_providers():
    rows = wide.slim_litellm({
        "sample_spec": {"mode": "one of: chat"}, "gpt-4": {"mode": "chat", "litellm_provider": "openai"},
        "gpt-image-1": {"mode": "image_generation", "litellm_provider": "openai", "input_cost_per_token": 5e-06, "source": "https://openai.com/p"},
        "azure/gpt-image-1": {"mode": "image_generation", "litellm_provider": "azure"},
        "low/1024-x-1024/gpt-image-1": {"mode": "image_generation", "litellm_provider": "openai"},
        "fal_ai/fal-ai/flux/dev": {"mode": "image_generation", "litellm_provider": "fal_ai"},
        "old-tts-1": {"mode": "audio_speech", "litellm_provider": "openai", "deprecation_date": "2025-01-01"},
        "elevenlabs/scribe_v3/keyterms": {"mode": "audio_transcription", "litellm_provider": "elevenlabs"},
        "deepgram/nova-3": {"mode": "audio_transcription", "litellm_provider": "deepgram"}}, date(2026, 12, 25))
    assert [(r["name"], r["hosts"], r["place"]) for r in rows] == [("gpt-image-1", ["OpenAI", "Azure"], "models"), ("nova-3", ["Deepgram"], "voice")]
    image, speech = (wide.map_litellm(r, r["place"]) for r in rows)
    [nano] = wide.slim_litellm({"assemblyai/nano": {"mode": "audio_transcription", "litellm_provider": "assemblyai"}})
    assert nano["name"] == "AssemblyAI nano"
    assert image["pricing"] == "usage-based" and image["website_url"] == "https://openai.com/p" and image["subcategories"] == ["Image generation"]
    assert speech["pricing"] == "unknown" and speech["categories"] == ["models", "voice"]
    for rec in (image, speech):
        validate_attributes(rec["categories"], rec["attributes"])


GALLERY = """
- name: qwen-tiny-q4
  description: A small language model for conversation and tool use.
  license: apache-2.0
  tags: [llm, gguf]
  urls: ["https://huggingface.co/Qwen/Tiny"]
- name: qwen-tiny-q8
  description: The same model in another size, left out as a repeat.
  tags: [llm]
  urls: ["https://huggingface.co/Qwen/Tiny"]
- name: chatter-tts
  description: Text-to-speech in twenty languages with voice cloning.
  tags: [tts]
  urls: ["https://github.com/a/chatter"]
"""


@pytest.mark.asyncio
async def test_the_gallery_is_split_between_models_and_voice():
    async with client(lambda _: httpx.Response(200, text=GALLERY)) as c:
        models, _ = await wide.MAKERS["localai"]([""], "models").read(c, "", None)
        voices, _ = await wide.MAKERS["localai"]([""], "voice").read(c, "", None)
    assert [m["name"] for m in models] == ["qwen-tiny-q4"] and models[0]["attributes"]["hf_id"] == "Qwen/Tiny"
    assert [v["name"] for v in voices] == ["chatter-tts"] and voices[0]["categories"] == ["models", "voice"] and voices[0]["license"] is None


def test_piper_lists_a_voice_once_with_its_sizes():
    lang = {"code": "en_GB", "family": "en", "name_english": "English", "country_english": "Great Britain"}
    [row] = wide.slim_piper({f"en_GB-alan-{q}": {"name": "alan", "language": lang, "quality": q, "num_speakers": 1} for q in ("low", "medium")})
    rec = wide.map_piper(row, "voice")
    assert rec["name"] == "Alan, English voice for Piper" and "Quality: low, medium." in rec["summary"]
    assert "license" not in rec  # each voice has terms of its own, which this file does not give


def test_unraid_keeps_ai_apps_without_their_databases():
    app = {"Name": "Paperless-GPT", "Overview": "Titles documents with AI, using a model of your own.", "Repository": "icereed/paperless-gpt:latest",
           "Project": "https://github.com/icereed/paperless-gpt", "downloads": 5, "FirstSeen": 1680365058, "CategoryList": ["Productivity"]}
    rows = wide.slim_unraid({"applist": [app, {**app, "Name": "AI postgres", "Repository": "postgres:16"}, {**app, "Deprecated": True, "Repository": "a/b"},
                                         {**app, "Name": "Jellyfin", "Overview": "Media server", "Repository": "j/j"}]})
    assert [r["image"] for r in rows] == ["icereed/paperless-gpt"]
    rec = wide.map_unraid(rows[0], "tools")
    assert rec["repo_url"] == "https://github.com/icereed/paperless-gpt" and rec["package"] == {"docker": "icereed/paperless-gpt"} and not rec.get("license")


def test_research_software_without_the_code_of_single_papers():
    row = {"slug": "spec2vec", "brand_name": "spec2vec", "short_statement": "Compares mass spectra.", "keyword_for_software": [{"keyword": {"value": "Machine learning"}}],
           "repository_url": [{"url": "https://github.com/iomega/spec2vec"}], "license_for_software": [{"license": "Apache-2.0"}]}
    rows = wide.slim_rsd([row, {**row, "brand_name": "Code supporting the paper: Deep learning"}, {**row, "keyword_for_software": []}])
    assert len(rows) == 1
    rec = wide.map_rsd(rows[0], "tools")
    assert rec["license"] == "apache-2.0" and rec["repo_url"] == "https://github.com/iomega/spec2vec"


def test_gpus_are_listed_once_per_cloud():
    table = ("InstanceType,AcceleratorName,AcceleratorCount,Region\nc1,,,eu\na,H100,1.0,eu\nb,H100,8.0,eu\nb,H100,8.0,us\n")
    [row] = wide.slim_gpus(table)
    rec = wide.map_gpu({**row, "cloud": "lambda"}, "compute")
    assert rec["name"] == "H100 on Lambda" and rec["summary"] == "H100 accelerators to rent on Lambda in 2 regions, 1 or 8 per machine."
    [tpu] = wide.slim_gpus("AcceleratorName,AcceleratorCount,Region\ntpu-v5p-8,1,us\ntpu-v5p-128,1,us\n")
    assert wide.map_gpu({**tpu, "cloud": "gcp"}, "compute")["summary"] == "TPU v5p accelerators to rent on Google Cloud, 8 or 128 per slice."


@pytest.mark.asyncio
async def test_show_hn_reads_below_the_last_date_and_then_the_next_word():
    asked = []

    def handler(req):
        asked.append((req.url.params["query"], req.url.params["numericFilters"]))
        first = len(asked) == 1
        return httpx.Response(200, json={"hits": [{**HIT, "objectID": str(i), "created_at_i": 1796119200 - i} for i in range(100 if first else 1)]})

    async with client(handler) as c:
        feed = wide.MAKERS["showhn"](["AI", "MCP"], "tools")
        rows, after = await feed.read(c, "", None)
        assert len(rows) == 100 and after == [0, 1796119101]
        _, after = await feed.read(c, "", after)
    assert after == [1, 0] and asked[1][1].endswith("created_at_i<1796119101")


@pytest.mark.asyncio
async def test_modelscope_lists_stop_at_the_limit_the_site_sets():
    async with client(lambda _: httpx.Response(200, json={"data": {"studios": [APP] * 50}})) as c:
        feed = wide.MAKERS["msapps"]([""], "tools")
        assert (await feed.read(c, "", [0, 58]))[1] == [0, 59] and (await feed.read(c, "", [0, 59]))[1] is None
    async with client(lambda _: httpx.Response(200, json={"data": {"agents": None}})) as c:
        assert await wide.MAKERS["msagents"]([""], "agents").read(c, "", None) == ([], None)


@pytest.mark.asyncio
async def test_hosted_models_that_openrouter_has_are_not_listed_again():
    def handler(req):
        if req.url.host == "openrouter.ai":
            return httpx.Response(200, json={"data": [{"id": "openai/gpt-6:free"}]})
        return httpx.Response(200, text=json.dumps({"inception/mercury-3": MODEL, "openai/gpt-6": {**MODEL, "id": "openai/gpt-6"}}))

    async with client(handler) as c:
        rows, _ = await wide.MAKERS["mdmodels"]([""], "models").read(c, "", None)
    assert [r["name"] for r in rows] == ["Mercury 3"] and rows[0]["attributes"]["context_window"] == 1000000


@pytest.mark.asyncio
async def test_speech_models_also_belong_to_voice():
    items = [{"id": "hexgrad/Kokoro-82M", "pipeline_tag": "text-to-speech", "downloads": 10, "tags": []}]
    nxt = {"Link": '<https://huggingface.co/api/models?cursor=abc>; rel="next"'}
    async with client(lambda _: httpx.Response(200, json=items, headers=nxt)) as c:
        rows, after = await wide.MAKERS["hfvoice"](["text-to-speech", "automatic-speech-recognition"], "voice").read(c, "", None)
    assert rows[0]["categories"] == ["models", "voice"] and after == [1, None]  # hardly used from here on


def test_every_source_is_wired():
    used = {key for keys in wide.LOOKUPS.values() for key in keys}
    assert used == set(wide.MAKERS) and set(wide.LOOKUPS) <= set(BY_SLUG)
    whole = live_lists.whole()
    assert {"agents:msagents", "voice:hfvoice", ":showhn", "datasets:elg"} <= set(whole) and "tools:showhn" not in whole
    assert "elg" not in live_lists.feeds("datasets") and "pwc" in live_lists.feeds("datasets")
