"""Wider lists: community apps and agents, language resources, benchmarks, voices, hosted models and rented GPUs.

Every source is a public API without a key or a file its project publishes for reading. Where a site limits how far
its lists can be read (ModelScope), reading stops there. Left out because their terms or robots.txt say no: Devpost,
Open WebUI's community, HOL's agent registry, Railway, Zeabur, Y Combinator, Atlassian Marketplace and Grand Challenge.
"""

from __future__ import annotations

import csv
import io
import re
from collections.abc import Callable
from datetime import UTC, date, datetime
from typing import Any

import httpx
import yaml

from app.catalogue.connectors import HuggingFaceModels
from app.catalogue.live import Feed, Page, _json, _kept, _rows
from app.catalogue.live_agents import worth_listing
from app.catalogue.live_more import _ADULT, RAW, Row, _decent, _published, _tags, about_ai
from app.catalogue.live_registries import (
    FILE_SECONDS, Rows, _all_at_once, _licence, _link, _plain, _record, _repo, _slice, _text, _walk, _when,
)

# ----------------------------------------------------------------- licences --
_PLAIN_TERMS = {"mit license": "mit", "mit": "mit", "apache license 2.0": "apache-2.0", "apache-2.0": "apache-2.0",
                "gnu general public license v3.0 only": "gpl-3.0", "gnu general public license v2.0 only": "gpl-2.0",
                "gnu affero general public license v3.0 only": "agpl-3.0", "gnu lesser general public license v3.0 only": "lgpl-3.0",
                "bsd 3-clause \"new\" or \"revised\" license": "bsd-3-clause", "bsd-3-clause": "bsd-3-clause", "gpl-3.0": "gpl-3.0"}


def written_out(terms: Any) -> str | None:
    """The id of a licence that a source writes in words. Without a version, or with words of its own, it stays unknown."""
    text = " ".join(str(terms or "").lower().split())
    if text in _PLAIN_TERMS:
        return _PLAIN_TERMS[text]
    if re.fullmatch(r"(creative commons (zero|cc0).*|cc0.{0,25})", text):
        return "cc0-1.0"
    m = re.fullmatch(r"(creative commons |cc[ -])(?P<kind>[a-z -]+?)[ -]?(?P<version>[1-4]\.\d)( (international|unported|generic|license|licence|deed))*", text)
    if not m or not re.search(r"attribution|\bby\b", m["kind"]):
        return None
    parts = ("by", *(short for short, words in (("nc", r"non-? ?commercial|\bnc\b"), ("sa", r"share-? ?alike|\bsa\b"),
                                                 ("nd", r"no-? ?deriv\w*|\bnd\b")) if re.search(words, m["kind"])))
    return f"cc-{'-'.join(parts)}-{m['version']}"


# -------------------------------------------------- what people have built --
HN = "https://hn.algolia.com/api/v1/search_by_date"
HN_WORDS = ["AI", "LLM", "agent", "MCP", "GPT", "Claude", "speech", "RAG"]
HN_SINCE = 1669852800  # December 2022: most demos from before are gone
# The first that fits decides. Something made *for* agents is not an agent, so "agents" needs a clear sentence.
HN_PLACES = [(place, re.compile(words, re.I)) for place, words in (
    ("mcp-servers", r"\bmcp\b[^.]{0,20}\bservers?\b|\bmcp for\b"),
    ("skills", r"\b(agent|claude|codex) skills?\b"),
    ("voice", r"\b(text[- ]to[- ]speech|speech[- ]to[- ]text|speech recognition|tts|voice (ai|agents?|assistant|cloning|typing)|dictation|transcri\w+)\b"),
    ("evaluation", r"\b(benchmark(s|ing)?|evals?|leaderboard)\b"),
    ("memory", r"\bmemory (layer |system |engine )?for\b|\b(agent|ai|llm|long-term|persistent) memory\b"),
    ("harness", r"\bsandbox(es|ed|ing)?\b|\bharness\b"),
    ("rag", r"\brag\b|\bretrieval[- ]augmented\b"),
    ("coding-agents", r"\bcoding agent\b(?! for)|\bai (code editor|ide|pair programmer|code review\w*)\b"),
    ("observability", r"\b(observability|tracing|token usage|cost tracking)\b"),
    ("local-inference", r"\brun (local )?(llms?|models?)[^.]{0,20}\blocal(ly)?\b|\binference (engine|server)\b"),
    ("frameworks", r"\bframework\b"),
    ("orchestration", r"\borchestrat\w+\b"),
    ("agents", r"\b(ai|autonomous|open[- ]source|local|browser|research|personal) agents? (that|which|to|who|in your|on your)\b|"
               r"(?<!with )(?<!for )(?<!from )(?<!by )\ban? ([\w-]+ ){0,4}agent\b(?! (platform|builder|sdk|gateway|runtime|tool|monitor|writes|wrote|edits|runs))"),
)]
_HN_NAME = re.compile(r"^(.{2,60}?)\s*(?: [-–—] |[–—]|: |, (?=an? |the |your |open))\s*(.{12,})$")
_HN_TALK = re.compile(r"^(i|i'm|i've|we|we're|my|our|how|why|what|when|an?|the|using|building|built|made|show|ask|free|open[- ]source)\b", re.I)
_ARTICLE = re.compile(r"(^|\.)(arxiv\.org|medium\.com|substack\.com|youtube\.com|youtu\.be|twitter\.com|x\.com|docs\.google\.com|reddit\.com|"
                      r"linkedin\.com|dev\.to|notion\.site)$")


def map_show_hn(h: Row, _: str) -> Row | None:
    """Projects shown on Hacker News as "Show HN: name – what it does". Articles and titles without a name are left out."""
    url, title = _link(h.get("url")), re.sub(r"^show hn:\s*", "", _text(h.get("title"), 200), flags=re.I)
    m = _HN_NAME.match(title)
    if not url or not h.get("objectID") or not m or len(m[1].split()) > 5 or _HN_TALK.match(m[1]) or not about_ai(m[1], m[2]):
        return None
    where = httpx.URL(url)
    if _ARTICLE.search(where.host) or re.search(r"/(blog|posts?|articles?|news)/|\.pdf$", where.path):
        return None
    place = next((p for p, words in HN_PLACES if words.search(title)), "tools")
    about = re.sub(r"\s*\((yc [a-z]\d\d|\d{4}|open[- ]source)\)$", "", m[2], flags=re.I)
    return _record("show-hn", str(h["objectID"]), m[1], place, f"https://news.ycombinator.com/item?id={h['objectID']}", website_url=url,
                   repo_url=_repo(url), summary=about[:1].upper() + about[1:], popularity=int(h.get("points") or 0),
                   released_at=_when(h.get("created_at")), tags=["show hn"])


def _show_hn(words: list[str], category: str) -> Feed:
    """A search shows 1,000 results, so each page starts below the date of the last one."""
    async def read(client: httpx.AsyncClient, q: str, token: Any) -> Page:
        k, before = token if isinstance(token, list) and len(token) == 2 else (0, 0)
        k = int(k)
        if k >= len(words):
            return [], None
        data, _ = await _json(client, "Hacker News", HN, {
            "query": f"{words[k]} {q}".strip(), "tags": "show_hn", "hitsPerPage": 100, "typoTolerance": "false",
            "restrictSearchableAttributes": "title",
            "numericFilters": f"points>4,created_at_i>{HN_SINCE}" + (f",created_at_i<{int(before)}" if before else "")})
        hits = _rows(data, "hits")
        rows = [r for r in _kept([_decent(map_show_hn)(h, category) for h in hits]) if category in ("", r["resource_type"])]
        if len(hits) == 100:
            return rows, [k, int(hits[-1]["created_at_i"])]
        return rows, [k + 1, 0] if k + 1 < len(words) else None
    return Feed("Hacker News", "hn.algolia.com", read)


# --------------------------------------------------------------- ModelScope --
MS = "https://modelscope.cn/openapi/v1"


def _english(x: Row) -> str:
    return _text(((x.get("locales") or {}).get("en") or {}).get("description"))


def _ms(kind: str, title: str, size: int, limit: int, mapper: Callable[[Row, str], Row | None]):
    """ModelScope shows the first ``limit`` entries of a list."""
    def make(words: list[str], category: str) -> Feed:
        async def fetch(client: httpx.AsyncClient, _: str, q: str, page: int) -> Rows:
            data, _resp = await _json(client, title, f"{MS}/{kind}", {
                "page_size": size, "page_number": page + 1, **({"search": q} if q else {})})
            rows = [x for x in (data.get("data") or {}).get(kind) or [] if isinstance(x, dict)]  # null after the last page
            # Some publishers upload one skill dozens of times under other names.
            kept = worth_listing([{**x, "name": x.get("id"), "description": _english(x)} for x in rows]) if kind == "skills" else rows
            return [_decent(mapper)(x, category) for x in kept], len(rows) == size and (page + 2) * size <= limit
        return _walk(title, "modelscope.cn", words, fetch)
    return make


def map_ms_agent(a: Row, category: str) -> Row | None:
    aid, about = str(a.get("id") or ""), _plain(a.get("description"))
    if "/" not in aid or a.get("private") or len(about) < 25 or re.match(r"I want you to act as\b", about):
        return None  # the last are single prompts from a list we already have
    url = f"https://modelscope.cn/agents/{aid}"
    return _record("modelscope-agents", aid, a.get("display_name") or a.get("name"), category, url, website_url=url, summary=about,
                   publisher=str(a.get("owner") or "").lstrip("@") or None, license=written_out(a.get("license")),
                   popularity=int(a.get("downloads") or 0), released_at=_when(a.get("created_at")), subcategories=["Specialised"],
                   tags=_tags(a.get("framework"), *(str(c).replace("-", " ") for c in a.get("categories") or []), *(a.get("custom_tags") or [])))


def map_ms_skill(s: Row, category: str) -> Row | None:
    """Only skills with an English description; most of the others are in Chinese alone."""
    sid, about = str(s.get("id") or ""), _english(s)
    if "/" not in sid or len(about) < 25:
        return None
    url, code = f"https://modelscope.cn/skills/{sid}", _link(s.get("source_url"))
    return _record("modelscope-skills", sid, s.get("display_name") or sid.split("/")[-1], category, url, website_url=code or url,
                   repo_url=_repo(code), summary=about, publisher=s.get("developer") or sid.split("/")[0].lstrip("@"),
                   license=written_out(s.get("license")), popularity=int(s.get("downloads") or 0),
                   attributes={"skill_format": "agent-skills"}, tags=_tags("agent skill", str(s.get("category") or "").replace("-", " ")))


def map_ms_app(s: Row, category: str) -> Row | None:
    """Running demos that somebody liked. Thousands more are coursework without a description."""
    sid, about = str(s.get("id") or ""), _plain(s.get("description"))
    if "/" not in sid or s.get("private") or s.get("status") != "Running" or len(about) < 15 or int(s.get("likes") or 0) < 2:
        return None
    url = f"https://modelscope.cn/studios/{sid}"
    return _record("modelscope-studios", sid, s.get("display_name") or sid.split("/")[-1], category, url, website_url=url, summary=about,
                   publisher=s.get("owner") or sid.split("/")[0], license=written_out(s.get("license")), subcategories=["Hosted demos"],
                   popularity=int(s["likes"]), released_at=_when(s.get("created_at")),
                   tags=_tags("modelscope", s.get("sdk_type"), "mcp" if s.get("mcp_support") else None))


# ---------------------------------------------------- European Language Grid --
ELG = "https://live.european-language-grid.eu"
ELG_PATHS = {"Corpus": "corpus", "Tool/Service": "tool-service", "Lexical/Conceptual resource": "lcr", "Model": "ld"}
_ELG_COPIES = {"Hugging Face", "Zenodo", "Quantum Stat Datasets"}  # read directly, or a list of links to the first
ELG_SPEECH = "Speech Processing Collection"
_ELG_LANGUAGE = {ELG_SPEECH, "Text Processing Collection", "Translation Technologies Collection", "Natural Language Generation Collection",
                 "Information Extraction and Information Retrieval Collection", "Image / Video Processing Collection", "Human Computer Interaction Collection"}


def _elg(words: list[str], category: str) -> Feed:
    """The words are the kinds of entries, or a group of functions."""
    async def fetch(client: httpx.AsyncClient, kind: str, q: str, page: int) -> Rows:
        data, _ = await _json(client, "European Language Grid", f"{ELG}/catalogue_backend/api/registry/search/", {
            "resource_type__term" if kind in ELG_PATHS else "function_categories__term": kind, "page": page + 1, **({"search": q} if q else {})})
        rows = [_decent(map_elg)(x, category) for x in _rows(data, "results")]
        return [r for r in rows if r and r["resource_type"] == category], bool(data.get("next")) and page < 498
    return _walk("European Language Grid", "live.european-language-grid.eu", words, fetch)


def map_elg(x: Row, category: str) -> Row | None:
    kind, about = str(x.get("resource_type")), _text(x.get("description"))
    name = _text(x.get("resource_name"), 200)
    if (not x.get("id") or kind not in ELG_PATHS or not name or len(about) < 40 or x.get("source") in _ELG_COPIES or x.get("under_construction")
            or name.endswith("(Processed)")):  # the same text once more, cleaned
        return None
    does = set(x.get("function_categories") or [])
    if kind == "Tool/Service" and not does & _ELG_LANGUAGE:  # search pages of dictionaries and archives
        return None
    speech = ELG_SPEECH in does
    place = "voice" if speech else {"Tool/Service": "tools", "Model": "models"}.get(kind, "datasets")
    url, terms, access = f"{ELG}/catalogue/{ELG_PATHS[kind]}/{x['id']}", x.get("licences") or [], " ".join(x.get("access_rights") or [])
    languages = [str(v) for v in x.get("languages") or []]
    more: Row = {}
    if place == "datasets":
        kinds = [m for m in x.get("media_type") or [] if m in ("text", "audio", "video", "image")]
        more = {"subcategories": ["Speech" if "audio" in kinds else "Training"],
                "attributes": {**({"modalities": kinds} if kinds else {}), **({"languages": [v.lower() for v in languages[:12]]} if languages else {})}}
    elif place == "models":
        more = {"subcategories": ["Domain-specific"]}
    functions = [f for f in x.get("functions") or [] if f not in ("undefined", "unspecified")]
    return _record("elg", str(x["id"]), name, place, url, website_url=url, summary=about, license=written_out(terms[0]) if len(terms) == 1 else None,
                   pricing="paid" if access == "Licensed with a fee" else "unknown", popularity=int(x.get("views") or 0),
                   released_at=_when(x.get("creation_date")), tags=_tags("language technology", *functions, *languages[:6]), **more)


# ------------------------------------------------- Papers with Code (archive) --
PWC = "https://huggingface.co/datasets/pwc-archive/datasets"
PWC_MODES = {"Images": "image", "Texts": "text", "Videos": "video", "Audio": "audio", "Speech": "audio", "Tabular": "tabular",
             "Time series": "timeseries", "3D": "3d", "Point cloud": "3d", "Medical": "image"}


def _pwc(words: list[str], category: str) -> Feed:
    async def fetch(client: httpx.AsyncClient, _: str, q: str, page: int) -> Rows:
        which = {"dataset": "pwc-archive/datasets", "config": "default", "split": "train", "offset": page * 100, "length": 100}
        data, _resp = await _json(client, "Papers with Code", f"https://datasets-server.huggingface.co/{'search' if q else 'rows'}",
                                  {**which, **({"query": q} if q else {})})
        rows = [x.get("row") or {} for x in _rows(data, "rows")]
        return [_decent(map_pwc)(x, category) for x in rows], len(rows) == 100
    return _walk("Papers with Code", "datasets-server.huggingface.co", words, fetch)


def map_pwc(d: Row, category: str) -> Row | None:
    """The site closed in 2025 and left its lists under CC BY-SA. Entries need a home page: the rest was mostly spam."""
    home, about = _link(d.get("homepage")), _plain(d.get("short_description") or d.get("description"))
    key = str(d.get("url") or "").rstrip("/").split("/")[-1]
    if not home or not key or not d.get("name") or len(about) < 40 or re.search(r"\b(airlines?|refund|customer service|toll[- ]free)\b", f"{d['name']} {about[:200]}", re.I):
        return None
    modes = list(dict.fromkeys(PWC_MODES[m] for m in d.get("modalities") or [] if m in PWC_MODES and m != "Medical"))
    sub = "Speech" if "audio" in modes else "Multimodal" if len(modes) > 1 else "Vision" if modes and modes[0] in ("image", "video", "3d") else "Training"
    return _record("papers-with-code", key, d["name"], category, PWC, website_url=home, repo_url=_repo(home), summary=about,
                   license=written_out(d.get("license_name")), popularity=int(d.get("num_papers") or 0), released_at=_when(d.get("introduced_date")),
                   subcategories=[sub], attributes={"modalities": modes} if modes else {},
                   tags=_tags(*((t or {}).get("task") for t in d.get("tasks") or []), *(d.get("modalities") or [])))


# --------------------------------------------------------------- benchmarks --
_COURSEWORK = re.compile(r"\b(homework|assignment|coursework|course|class project|exam|exercise|tutorial|hw\d|the\d|lab \d|demo|test competition|"
                         r"[a-z]{2,5} ?\d{3,4}[a-z]?)\b|作业|课程|期末|实验|练习", re.I)
_VENUE = re.compile(r"\b(cvpr|iccv|eccv|icml|iclr|neurips|acl|emnlp|naacl|coling|icassp|interspeech|miccai|isbi|icdar|semeval|clef|wmt|ntire|kdd|"
                    r"aaai|ijcai|iros|icra|aim|mobile ai|vlsp|iberlef|lrec|eacl|bea|smm4h) ?'?(20)?\d\d\b", re.I)


def _codabench(words: list[str], category: str) -> Feed:
    async def fetch(client: httpx.AsyncClient, _: str, q: str, page: int) -> Rows:
        data, _resp = await _json(client, "Codabench", "https://www.codabench.org/api/competitions/public/", {
            "page": page + 1, **({"search": q} if q else {})})
        return [_decent(map_codabench)(x, category) for x in _rows(data, "results")], bool(data.get("next"))
    return _walk("Codabench", "www.codabench.org", words, fetch)


def map_codabench(b: Row, category: str) -> Row | None:
    """Benchmarks that at least twenty people joined. Many others are homework of one class."""
    name, about, people = _text(b.get("title"), 200), _text(b.get("description")), int(b.get("participants_count") or 0)
    if not b.get("id") or not b.get("published") or people < 20 or len(about) < 40 or (_COURSEWORK.search(name) and not _VENUE.search(name)):
        return None
    url = f"https://www.codabench.org/competitions/{b['id']}/"
    return _record("codabench", str(b["id"]), name, category, url, website_url=url, summary=about, subcategories=["Model benchmarks"],
                   publisher=b.get("owner_display_name") or None, popularity=people, released_at=_when(b.get("created_when")),
                   tags=_tags("benchmark", *((t or {}).get("name") for t in b.get("tags") or [])))


# ------------------------------------------------------------------- models --
LITELLM = f"{RAW}/BerriAI/litellm/main/model_prices_and_context_window.json"
# mode -> category, topic, task, what it takes or gives. Chat models come from sources that describe them.
MODES = {"image_generation": ("models", "Image generation", "image-generation", "image"), "image_edit": ("models", "Image generation", "image-generation", "image"),
         "video_generation": ("models", "Video generation", "video-generation", "video"), "embedding": ("models", "Embedding", "embedding", "embedding"),
         "rerank": ("models", "Reranking", "reranking", "text"), "ocr": ("models", "OCR", "ocr", "image"),
         "audio_speech": ("voice", "Text-to-speech", "tts", "speech"), "audio_transcription": ("voice", "Speech-to-text", "stt", "speech")}
MODE_NAMES = {"image_edit": "Image editing", "rerank": "Reranking", "ocr": "Text recognition (OCR)", "audio_speech": "Text-to-speech",
              "audio_transcription": "Speech recognition"}
VOICE_TOPICS = {"tts": "Speech synthesis", "stt": "Speech recognition"}
HOSTS = {"openai": "OpenAI", "azure": "Azure", "azure_ai": "Azure AI", "bedrock": "Amazon Bedrock", "vertex_ai": "Google Vertex AI", "gemini": "Gemini API",
         "xai": "xAI", "together_ai": "Together AI", "fireworks_ai": "Fireworks AI", "elevenlabs": "ElevenLabs", "aws_polly": "Amazon Polly",
         "nvidia_nim": "NVIDIA NIM", "aiml": "AI/ML API", "runwayml": "Runway", "deepgram": "Deepgram", "assemblyai": "AssemblyAI"}


def slim_litellm(data: Row, today: date | None = None) -> list[Row]:
    """One row per model with everyone who offers it. Two hosts are skipped because their own terms rule out such lists."""
    now, out = (today or datetime.now(UTC).date()).isoformat(), {}
    for key, m in data.items():
        if not isinstance(m, dict) or m.get("mode") not in MODES or m.get("litellm_provider") in (None, "fal_ai", "replicate"):
            continue
        parts = key.split("/")
        if str(m.get("deprecation_date") or "9999") <= now or any(re.match(r"\d+(-x-|x)\d+$|(low|medium|high|hd|standard|auto|\d+-steps|max-x.*)$", p) for p in parts):
            continue  # gone, or a price for one picture size
        name = re.sub(r"^(us|eu|apac|global)\.", "", parts[-1])
        if len(parts) > 2 and not re.search(r"[\d-]", name):
            continue  # "schnell" or "keyterms" alone says nothing
        row = out.setdefault((m["mode"], name.lower()), {"id": name, "name": name, "mode": m["mode"], "hosts": [], "link": None,
                                                          "paid": False, "place": MODES[m["mode"]][0],
                                                          "description": MODE_NAMES.get(m["mode"], m["mode"].replace("_", " "))})
        host = str(m["litellm_provider"]).split("-")[0]
        host = HOSTS.get(host) or host.replace("_", " ").title()
        if not row["hosts"] and not re.search(r"\d", name) and host.lower().split()[0] not in name.lower():
            row["name"] = f"{host} {name}"  # "nano" needs its maker beside it
        if host not in row["hosts"]:
            row["hosts"].append(host)
        row["link"] = row["link"] or _link(m.get("source"))
        row["paid"] = row["paid"] or any("cost" in k and isinstance(v, (int, float)) and v > 0 for k, v in m.items())
    return list(out.values())


def map_litellm(m: Row, category: str) -> Row | None:
    place, topic, task, mode = MODES[m["mode"]]
    page, hosts = "https://github.com/BerriAI/litellm/blob/main/model_prices_and_context_window.json", m["hosts"]
    what = MODE_NAMES.get(m["mode"], m["mode"].replace("_", " ").capitalize())
    return _record("litellm", f"{m['mode']}/{m['id']}", m["name"], "models", page, website_url=m.get("link") or page,
                   categories=["models", "voice"] if place == "voice" else ["models"],
                   subcategories=[topic, *([VOICE_TOPICS[task]] if place == "voice" else [])],
                   summary=f"{what} model offered through {', '.join(hosts[:4])}{' and others' if len(hosts) > 4 else ''}.",
                   attributes={"availability": ["hosted"], "tasks": [task], "modalities": [mode]}, pricing="usage-based" if m.get("paid") else "unknown",
                   tags=_tags(what, "hosted", *hosts))


def _models_dev(words: list[str], category: str) -> Feed:
    """Models that OpenRouter does not have, so that hosted models are not listed twice."""
    async def fetch(client: httpx.AsyncClient, _: str, q: str, page: int) -> Rows:
        data = await _all_at_once(client, "models.dev", "https://models.dev/models.json", lambda d: list(d.values()), FILE_SECONDS)
        known = await _all_at_once(client, "OpenRouter", "https://openrouter.ai/api/v1/models")
        have = {str(x.get("id")).split(":")[0].split("/")[-1].lower() for x in _rows(known, "data")}
        rows, more = _slice([m for m in data if str(m.get("id")).split("/")[-1].lower() not in have], q, page)
        return [map_model(x, category) for x in rows], more
    return _walk("models.dev", "models.dev", words, fetch)


def map_model(m: Row, category: str) -> Row | None:
    mid, about = str(m.get("id") or ""), _text(m.get("description"))
    if "/" not in mid or not m.get("name") or not about:
        return None
    gives, takes = ((m.get("modalities") or {}).get(k) or [] for k in ("output", "input"))
    topic = ("Embedding" if re.search(r"\bembed", f"{mid} {about}", re.I) else "Reranking" if "rerank" in mid.lower()
             else "Video generation" if "video" in gives else "Image generation" if "image" in gives
             else "Text-to-speech" if gives == ["audio"] else "Speech-to-text" if takes == ["audio"]
             else "Vision-language models" if "image" in takes else "Large language models")
    url, size = f"https://models.dev/models/{mid}", (m.get("limit") or {}).get("context")
    modes = [x for x in dict.fromkeys([*takes, *gives]) if x in ("text", "image", "audio", "video")]
    facts = {**({"context_window": size} if isinstance(size, int) and size > 0 else {}),
             **{ours: True for ours, theirs in (("tool_calling", "tool_call"), ("structured_output", "structured_output")) if m.get(theirs)}}
    return _record("models-dev-models", mid, m["name"], category, url, website_url=url, summary=about, publisher=mid.split("/")[0], subcategories=[topic],
                   attributes={"availability": ["hosted", *(["open-weight"] if m.get("open_weights") else [])], "modalities": modes, **facts},
                   released_at=_when(m.get("release_date")), tags=_tags("hosted", m.get("family"), "reasoning" if m.get("reasoning") else None))


_SPEECH_TAGS = {"tts": "tts", "text-to-speech": "tts", "asr": "stt", "stt": "stt", "speech-recognition": "stt", "speech-to-text": "stt"}


def slim_localai(text: str) -> list[Row]:
    """One row per model page: the gallery has an entry for every size and quantization. Piper's voices are read from Piper."""
    out: dict[str, Row] = {}
    for m in yaml.load(text, Loader=getattr(yaml, "CSafeLoader", yaml.SafeLoader)) or []:  # noqa: S506  # nosec B506 - both loaders are safe
        if not isinstance(m, dict) or not m.get("name") or not m.get("description") or "piper" in (m.get("tags") or []):
            continue
        link = next((u for u in m.get("urls") or [] if _link(u)), None)
        if link:
            tags = [str(t).lower() for t in m.get("tags") or []]
            task = next((_SPEECH_TAGS[t] for t in tags if t in _SPEECH_TAGS), None)
            out.setdefault(link.rstrip("/").lower(), {"name": str(m["name"]), "description": _plain(m["description"]), "link": link, "tags": tags,
                                                      "task": task, "place": "voice" if task else "models", "license": m.get("license")})
    return list(out.values())


def map_localai(m: Row, category: str) -> Row | None:
    task = m.get("task")
    if len(m["description"]) < 40:
        return None
    where = httpx.URL(m["link"])
    parts = where.path.strip("/").split("/")
    hub = "/".join(parts) if where.host == "huggingface.co" and len(parts) == 2 else None
    topics = {"tts": "Text-to-speech", "stt": "Speech-to-text"}
    return _record("localai", m["name"], m["name"], "models", "https://github.com/mudler/LocalAI/blob/master/gallery/index.yaml", website_url=m["link"],
                   categories=["models", "voice"] if task else ["models"],
                   subcategories=[topics[task], VOICE_TOPICS[task]] if task else ["Vision-language models" if "vision" in m["tags"] else "Large language models"
                                                                                  if "llm" in m["tags"] else "Domain-specific"],
                   summary=m["description"], publisher=parts[0] if hub else None, license=_licence(m.get("license")), pricing="free",
                   install=f"local-ai run {m['name']}" if re.fullmatch(r"[\w.:+-]+", m["name"]) else None,
                   attributes={"availability": ["open-weight"], **({"tasks": [task], "modalities": ["speech"]} if task else {}), **({"hf_id": hub} if hub else {})},
                   tags=_tags("localai", *m["tags"]))


def slim_upscalers(data: Row) -> list[Row]:
    keep = ("name", "author", "license", "tags", "description", "date", "architecture", "scale")
    return [{**{k: m.get(k) for k in keep}, "id": k} for k, m in data.items() if isinstance(m, dict)]


def map_upscaler(m: Row, category: str) -> Row | None:
    if not m.get("id") or not m.get("name"):
        return None
    url, makers, kind = f"https://openmodeldb.info/models/{m['id']}", m.get("author"), str(m.get("architecture") or "")
    about = re.sub(r"^(Purpose|Category|Pretrained): ", "", _plain(m.get("description")))
    what = f"{m.get('scale')}x image upscaling model" if int(m.get("scale") or 1) > 1 else "Image restoration model"
    return _record("openmodeldb", m["id"], m["name"], category, url, website_url=url, summary=_text(f"{what}. {about}"),
                   publisher=", ".join(makers) if isinstance(makers, list) else makers, license=_licence(m.get("license")), pricing="free",
                   subcategories=["Image generation"], attributes={"availability": ["open-weight"], "modalities": ["image"]},
                   released_at=_when(m.get("date")), tags=_tags("upscaling", kind, *(m.get("tags") or [])))


# -------------------------------------------------------------------- voice --
def _hub_voice(words: list[str], category: str) -> Feed:
    """Hugging Face's speech models, most downloaded first. They are saved as models that also belong to voice."""
    topics = {"text-to-speech": "Speech synthesis", "automatic-speech-recognition": "Speech recognition"}

    async def read(client: httpx.AsyncClient, q: str, token: Any) -> Page:
        k, cursor = token if isinstance(token, list) and len(token) == 2 else (0, None)
        k = int(k)
        if k >= len(words):
            return [], None
        params: dict[str, Any] = {"pipeline_tag": words[k], "sort": "downloads", "direction": "-1", "limit": 100,
                                  "expand[]": list(HuggingFaceModels.EXPAND), **({"search": q} if q else {}), **({"cursor": cursor} if cursor else {})}
        data, resp = await _json(client, "Hugging Face", "https://huggingface.co/api/models", params)
        rows = [r for r in _kept([HuggingFaceModels.map(x) for x in _rows(data)]) if not _ADULT.search(r["name"])]
        for r in rows:
            r["categories"], r["subcategories"] = ["models", "voice"], [*r["subcategories"], *([topics[words[k]]] if words[k] in topics else [])]
        after = resp.links.get("next", {}).get("url")
        # Sorted by downloads, so everything after the first unused model is a test upload or a copy.
        used = bool(rows) and int(rows[-1]["popularity"] or 0) >= 50
        cursor = httpx.URL(after).params.get("cursor") if after and used else None
        return rows, [k, cursor] if cursor else [k + 1, None] if k + 1 < len(words) else None
    return Feed("Hugging Face", "huggingface.co", read)


def slim_piper(data: Row) -> list[Row]:
    """One row per voice; its sizes are named in the summary."""
    out: dict[str, Row] = {}
    for key, v in data.items():
        lang = v.get("language") or {}
        row = out.setdefault(f"{lang.get('code')}-{v.get('name')}", {"id": key.rsplit("-", 1)[0], "name": v.get("name"), "language": lang.get("name_english"),
                                                                    "country": lang.get("country_english"), "code": lang.get("code"), "family": lang.get("family"),
                                                                    "speakers": v.get("num_speakers"), "sizes": [], "description": lang.get("name_english")})
        row["sizes"].append(str(v.get("quality")).replace("_", " "))
    return list(out.values())


def map_piper(v: Row, category: str) -> Row | None:
    if not v.get("id") or not v.get("name") or not v.get("language"):
        return None
    url = f"https://huggingface.co/rhasspy/piper-voices/tree/main/{v['family']}/{v['code']}/{v['name']}"
    many = int(v.get("speakers") or 1)
    name = str(v["name"]).replace("_", " ")
    return _record("piper-voices", v["id"], f"{name[:1].upper() + name[1:]}, {v['language']} voice for Piper", category, url, website_url=url, publisher="Piper",
                   summary=f"{v['language']} ({v['country']}) voice for the Piper text-to-speech engine, which runs offline. "
                           f"Quality: {', '.join(v['sizes'])}.{f' {many} speakers.' if many > 1 else ''}",
                   subcategories=["Speech synthesis"], attributes={"deployment": ["local"]}, tags=_tags("piper", "tts", "offline", v["language"], v["code"]))


def map_vosk(m: Row, category: str) -> Row | None:
    if m.get("obsolete") != "false" or not m.get("name") or not m.get("lang_text"):
        return None
    url = "https://alphacephei.com/vosk/models"
    speaker = m.get("type") == "spk" or "spk" in m["name"]
    what = "Speaker identification model" if speaker else f"{m['lang_text']} speech recognition model"
    return _record("vosk", m["name"], m["name"], category, url, website_url=url, download_url=_link(m.get("url")), publisher="Alpha Cephei",
                   summary=f"{what} for the Vosk toolkit, which runs offline. Download size: {m.get('size_text')}.", version=m.get("version"),
                   subcategories=["Diarization" if speaker else "Speech recognition"], attributes={"deployment": ["local"]},
                   tags=_tags("vosk", "asr", "offline", None if speaker else m["lang_text"]))


# ------------------------------------------------------------- applications --
def slim_unraid(data: Row) -> list[Row]:
    keep = ("Name", "Repository", "Project", "Support", "FirstSeen", "downloads", "CategoryList")
    out = {}
    for a in _rows(data, "applist"):
        about = _plain(re.sub(r"\[/?\w+\]", " ", str(a.get("Overview") or "")))
        if a.get("Blacklist") or a.get("Deprecated") or a.get("Plugin") or not a.get("Repository") or not about_ai(a.get("Name"), about[:300]):
            continue
        image = str(a["Repository"]).split(":")[0].lower()
        if "/" not in image or image.startswith("library/") or re.search(r"postgres|redis|mariadb|mysql", str(a.get("Name")), re.I):  # a plain database that some AI app needs
            continue
        out.setdefault(image, {**{k: a.get(k) for k in keep}, "image": image, "name": str(a["Name"]), "description": about})
    return sorted(out.values(), key=lambda a: -int(a.get("downloads") or 0))


def map_unraid(a: Row, category: str) -> Row | None:
    if len(a.get("description") or "") < 25:
        return None
    home, seen = _link(a.get("Project")), a.get("FirstSeen")
    page = "https://github.com/Squidly271/AppFeed"
    rec = _record("unraid", a["image"], re.sub(r"[-_]+", " ", a["name"]), category, page, website_url=home or _link(a.get("Support")) or page,
                  repo_url=_repo(home), summary=_text(a["description"]), popularity=int(a.get("downloads") or 0),
                  package={"docker": a["image"]}, install=f"docker pull {a['Repository']}", attributes={"self_hostable": True},
                  released_at=datetime.fromtimestamp(seen, UTC) if isinstance(seen, int) and seen > 10**9 else None,
                  tags=_tags("self-hosted", "unraid", "docker", *(str(c).replace("-", " ") for c in a.get("CategoryList") or [])))
    if re.search(r"\bmcp([ -]server)?\b", rec["name"], re.I):
        rec["categories"] = [category, "mcp-servers"]
    return rec


# ----------------------------------------------------------------- research --
def _joss(words: list[str], category: str) -> Feed:
    async def fetch(client: httpx.AsyncClient, word: str, q: str, page: int) -> Rows:
        data, _ = await _json(client, "Journal of Open Source Software", "https://joss.theoj.org/papers/search.json", {
            "q": f"{word} {q}".strip(), "page": page + 1})
        rows = _rows(data)
        return [map_joss(x, category) for x in rows], len(rows) == 10
    return _walk("Journal of Open Source Software", "joss.theoj.org", words, fetch)


def map_joss(p: Row, category: str) -> Row | None:
    """Software that was reviewed. Its title reads "name: what it does"."""
    name, sep, about = _text(p.get("title"), 300).partition(": ")
    code = _link(p.get("software_repository"))
    if not p.get("doi") or p.get("state") != "accepted" or not sep or len(name) > 60 or not code or not about_ai(name, f"{about}. {p.get('tags')}"):
        return None
    people = [" ".join(filter(None, (a.get("given_name"), a.get("last_name")))) for a in p.get("authors") or []]
    return _record("joss", p["doi"], name, category, f"https://joss.theoj.org/papers/{p['doi']}", website_url=code, repo_url=_repo(code),
                   docs_url=f"https://doi.org/{p['doi']}", summary=about[:1].upper() + about[1:], publisher="; ".join(people[:3])[:200] or None,
                   released_at=_when(p.get("published_at")), pricing="free", tags=_tags("peer-reviewed", *str(p.get("tags") or "").split(",")))


RSD = ("https://research-software-directory.org/api/v1/software?select=slug,brand_name,short_statement,get_started_url,"
       "repository_url(url),keyword_for_software(keyword(value)),license_for_software(license)&is_published=eq.true&limit=5000")
_PAPER_CODE = re.compile(r"\b(code|data|scripts?|codebase|software)\b.{0,40}\b(for|underlying|supporting|publication|paper|thesis|article)\b|- code$", re.I)


def slim_rsd(data: Any) -> list[Row]:
    out = []
    for x in _rows(data):
        words = [w for k in x.get("keyword_for_software") or [] if (w := ((k or {}).get("keyword") or {}).get("value"))]
        name, about = str(x.get("brand_name") or ""), _text(x.get("short_statement"))
        if name and about and len(name) <= 60 and not _PAPER_CODE.search(name) and about_ai(name, f"{about}. {'. '.join(words)}"):
            out.append({"slug": x.get("slug"), "name": name, "description": about, "keywords": words, "start": x.get("get_started_url"),
                        "repo": x.get("repository_url"), "licenses": [k.get("license") for k in x.get("license_for_software") or [] if k]})
    return out


def map_rsd(x: Row, category: str) -> Row | None:
    if not x.get("slug"):
        return None
    repo = x.get("repo")
    repo = next((r.get("url") for r in repo if isinstance(r, dict)), None) if isinstance(repo, list) else (repo or {}).get("url")
    url = f"https://research-software-directory.org/software/{x['slug']}"
    return _record("research-software", x["slug"], x["name"], category, url, website_url=_link(x.get("start")) or url, repo_url=_repo(repo),
                   summary=x["description"], license=_licence(x["licenses"][0]) if len(x["licenses"]) == 1 else None,
                   tags=_tags("science", *x["keywords"]))


# ------------------------------------------------------------- GPUs to rent --
CLOUDS = {"aws": ("AWS", "https://aws.amazon.com/ec2/"), "azure": ("Azure", "https://azure.microsoft.com/"), "gcp": ("Google Cloud", "https://cloud.google.com/gpu"),
          "lambda": ("Lambda", "https://lambda.ai/"), "runpod": ("RunPod", "https://www.runpod.io/"), "nebius": ("Nebius", "https://nebius.com/"),
          "oci": ("Oracle Cloud", "https://www.oracle.com/cloud/"), "hyperstack": ("Hyperstack", "https://www.hyperstack.cloud/"),
          "paperspace": ("Paperspace", "https://www.paperspace.com/"), "cudo": ("CUDO Compute", "https://www.cudocompute.com/"),
          "verda": ("Verda", "https://verda.com/"), "seeweb": ("Seeweb", "https://www.seeweb.it/")}


def slim_gpus(text: str) -> list[Row]:
    """One row per accelerator of a cloud, with the numbers of them that one machine can have."""
    out: dict[str, Row] = {}
    for x in csv.DictReader(io.StringIO(text)):
        name = str(x.get("AcceleratorName") or "").strip()
        try:
            count = float(x.get("AcceleratorCount") or 0)
        except ValueError:
            continue
        if tpu := re.fullmatch(r"(tpu-.+?)-(\d+)", name):  # every slice size is written as a chip of its own
            name, count = tpu[1], float(tpu[2])
        if name and count > 0:
            row = out.setdefault(name.lower(), {"name": name, "counts": set(), "regions": set(), "description": name})
            row["counts"].add(count)
            row["regions"].add(x.get("Region"))
    return [{**r, "counts": sorted(r["counts"]), "regions": len(r["regions"] - {None, ""})} for r in out.values()]


def _sky(clouds: list[str], category: str) -> Feed:
    async def fetch(client: httpx.AsyncClient, cloud: str, q: str, page: int) -> Rows:
        url = f"{RAW}/skypilot-org/skypilot-catalog/master/catalogs/v8/{cloud}/vms.csv"
        rows, more = _slice(await _all_at_once(client, "SkyPilot catalog", url, slim_gpus, FILE_SECONDS, text=True), q, page)
        return [map_gpu({**x, "cloud": cloud}, category) for x in rows], more
    return _walk("SkyPilot catalog", "raw.githubusercontent.com", clouds, fetch)


def map_gpu(x: Row, category: str) -> Row | None:
    where, home = CLOUDS[x["cloud"]]
    chip = re.sub(r"^tpu\b", "TPU", re.sub(r"[-_]+", " ", x["name"]))
    counts = [f"{c:g}" for c in x["counts"]]
    listed = counts[0] if len(counts) == 1 else f"{', '.join(counts[:-1])} or {counts[-1]}" if len(counts) < 9 else f"{counts[0]} to {counts[-1]}"
    places = f" in {x['regions']} regions" if x["regions"] > 1 else ""
    return _record("skypilot", f"{x['cloud']}/{x['name']}", f"{chip} on {where}", category,
                   f"https://github.com/skypilot-org/skypilot-catalog/blob/master/catalogs/v8/{x['cloud']}/vms.csv", website_url=home, publisher=where,
                   summary=f"{chip} accelerators to rent on {where}{places}, {listed} per {'slice' if chip.startswith('TPU') else 'machine'}.", subcategories=["GPU clouds"],
                   pricing="usage-based", tags=_tags("gpu", "cloud", chip, where))


# ------------------------------------------------------------------- wiring --
def _placed(source: str, url: str, slim: Callable[[Any], list[Row]], mapper: Callable[[Row, str], Row | None], text: bool = False):
    """A file whose rows belong to several categories: each category pages through its own."""
    def make(words: list[str], category: str) -> Feed:
        async def fetch(client: httpx.AsyncClient, _: str, q: str, page: int) -> Rows:
            rows, more = _slice([r for r in await _all_at_once(client, source, url, slim, FILE_SECONDS, text=text)
                                 if r["place"] == category], q, page)
            return [_decent(mapper)(x, category) for x in rows], more
        return _walk(source, httpx.URL(url).host, words, fetch)
    return make


MAKERS: dict[str, Callable[[list[str], str], Feed]] = {
    "showhn": lambda words, category: _show_hn(words if words != [""] else HN_WORDS, category),
    "msagents": _ms("agents", "ModelScope agents", 100, 10_000, map_ms_agent),
    "msskills": _ms("skills", "ModelScope skills", 100, 2400, map_ms_skill),
    "msapps": _ms("studios", "ModelScope studios", 50, 3000, map_ms_app),
    "elg": _elg, "pwc": _pwc, "codabench": _codabench,
    "litellm": _placed("LiteLLM", LITELLM, slim_litellm, map_litellm),
    "mdmodels": _models_dev,
    "localai": _placed("LocalAI gallery", f"{RAW}/mudler/LocalAI/master/gallery/index.yaml", slim_localai, map_localai, text=True),
    "upscalers": _published("OpenModelDB", "https://openmodeldb.info/api/v1/models.json", slim_upscalers, map_upscaler),
    "hfvoice": _hub_voice,
    "piper": _published("Piper voices", "https://huggingface.co/rhasspy/piper-voices/resolve/main/voices.json", slim_piper, map_piper),
    "vosk": _published("Vosk", "https://alphacephei.com/vosk/models/model-list.json",
                       lambda d: [{**m, "description": m.get("lang_text")} for m in _rows(d)], map_vosk),
    "unraid": _published("Unraid Community Apps", f"{RAW}/Squidly271/AppFeed/master/applicationFeed.json", slim_unraid, map_unraid),
    "joss": _joss,
    "rsd": _published("Research Software Directory", RSD, slim_rsd, map_rsd),
    "sky": _sky,
}

LOOKUPS: dict[str, dict[str, list[str]]] = {
    "models": {"litellm": [""], "mdmodels": [""], "localai": [""], "upscalers": [""], "elg": ["Model"]},
    "voice": {"hfvoice": ["text-to-speech", "automatic-speech-recognition", "voice-activity-detection"], "litellm": [""], "localai": [""],
              "piper": [""], "vosk": [""], "elg": [ELG_SPEECH]},
    "agents": {"msagents": [""]},
    "skills": {"msskills": [""]},
    "tools": {"msapps": [""], "unraid": [""], "rsd": [""], "elg": ["Tool/Service"]},
    "tooling": {"joss": ["machine learning", "deep learning", "neural network", "language model"]},
    "datasets": {"pwc": [""], "elg": ["Corpus", "Lexical/Conceptual resource"]},
    "evaluation": {"codabench": [""]},
    "compute": {"sky": list(CLOUDS)},
}
MIXED = {"showhn": ["tools", *(place for place, _ in HN_PLACES)]}
for _key, _categories in MIXED.items():
    for _category in _categories:
        LOOKUPS.setdefault(_category, {})[_key] = [""]
# Slow answers, or an address that redirects, which only the background reader follows.
BACKGROUND = {"elg", "piper", "localai"}
