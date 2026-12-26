"""More lists: hosted models of four gateways, Docker's MCP catalog, code guides, add-ons for school, office and map software,
and curated lists that sort their entries well.

All of them are public files or APIs that answer without a key and whose robots.txt allows reading. Curated lists are used only
when their licence allows it (CC0 or MIT). Left out because robots.txt or a login says no: NanoGPT, MetaCPAN and JuliaHub.
"""

from __future__ import annotations

import asyncio
import re
import xml.etree.ElementTree as ET
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

import httpx
import yaml

from app.arena.identity import norm
from app.catalogue.live import Feed, _json, _rows
from app.catalogue.live_more import RAW, Row, _curated, _decent, _published, _tags, about_ai, map_curated
from app.catalogue.live_registries import (
    FILE_SECONDS, Rows, _all_at_once, _file, _licence, _link, _plain, _record, _repo, _slice, _text, _walk, _when,
)


# ----------------------------------------------------------- hosted models --
def _moment(seconds: Any) -> datetime | None:
    """A Unix time in seconds or milliseconds."""
    if not isinstance(seconds, (int, float)) or seconds < 10**9:
        return None
    return datetime.fromtimestamp(seconds / 1000 if seconds > 10**11 else seconds, UTC)


def _hosted(where: str, mid: str, name: Any, about: Any, kind: Any, url: str, **more: Any) -> Row:
    return {"where": where, "id": mid, "name": _text(name, 150) or mid.split("/")[-1], "description": _text(about), "kind": KINDS.get(str(kind)),
            "url": url, **more}


# What each gateway calls a model's job -> our topic and task.
KINDS: dict[str, tuple[str, str | None]] = {
    **dict.fromkeys(("language", "text", "text-generation"), ("Large language models", "chat")),
    **dict.fromkeys(("image", "text-to-image", "inpaint", "upscale"), ("Image generation", "image-generation")),
    **dict.fromkeys(("video", "text-to-video"), ("Video generation", "video-generation")),
    **dict.fromkeys(("embedding", "embeddings"), ("Embedding", "embedding")),
    **dict.fromkeys(("reranking", "reranker"), ("Reranking", "reranking")),
    **dict.fromkeys(("speech", "tts", "text-to-speech"), ("Text-to-speech", "tts")),
    **dict.fromkeys(("transcription", "asr", "automatic-speech-recognition"), ("Speech-to-text", "stt")),
    **dict.fromkeys(("music", "text-to-music"), ("Audio generation", None)),
    "realtime": ("Multimodal", None),
}
GIVES = {"Image generation": ["image"], "Video generation": ["video"], "Text-to-speech": ["text", "speech"], "Speech-to-text": ["speech", "text"],
         "Audio generation": ["audio"], "Embedding": ["embedding"], "Reranking": ["text"], "Large language models": ["text"], "Multimodal": ["multimodal"]}


def slim_vercel(data: Any) -> list[Row]:
    return [_hosted("Vercel AI Gateway", str(m["id"]), m.get("name"), m.get("description"), m.get("type"),
                    f"https://vercel.com/ai-gateway/models/{str(m['id']).split('/')[-1]}", maker=m.get("owned_by"), context=m.get("context_window"),
                    released=_moment(m.get("released")), open="open-weights" in (m.get("tags") or []), tools="tool-use" in (m.get("tags") or []),
                    fixed="structured-output" in (m.get("tags") or []), sees="image" in ((m.get("modalities") or {}).get("input") or []))
            for m in _rows(data, "data") if m.get("id")]


def slim_deepinfra(data: Any) -> list[Row]:
    return [_hosted("DeepInfra", str(m["model_name"]), str(m["model_name"]).split("/")[-1], m.get("description"), m.get("type"),
                    f"https://deepinfra.com/{m['model_name']}", maker=str(m["model_name"]).split("/")[0], context=m.get("max_tokens"),
                    tools="tools" in (m.get("tags") or []), fixed="structured-output" in (m.get("tags") or []))
            for m in _rows(data) if m.get("model_name") and not m.get("deprecated") and not m.get("private")]


def slim_venice(data: Any) -> list[Row]:
    out = []
    for m in _rows(data, "data"):
        spec = m.get("model_spec") or {}
        can = spec.get("capabilities") or {}
        if m.get("id") and not spec.get("offline"):
            out.append(_hosted("Venice", str(m["id"]), spec.get("name"), spec.get("description"), m.get("type"), "https://docs.venice.ai/models/overview",
                               context=m.get("context_length"), released=_moment(m.get("created")), tools=bool(can.get("supportsFunctionCalling")),
                               fixed=bool(can.get("supportsResponseSchema")), sees=bool(can.get("supportsVision"))))
    return out


def slim_poe(data: Any) -> list[Row]:
    out = []
    for m in _rows(data, "data"):
        shape, meta = m.get("architecture") or {}, m.get("metadata") or {}
        gives = shape.get("output_modalities") or []
        kind = "video" if "video" in gives else "image" if "image" in gives else "tts" if gives == ["audio"] else "text" if gives == ["text"] else None
        if m.get("id") and m.get("owned_by") and m["id"] != "assistant":
            out.append(_hosted("Poe", str(m["id"]), str(meta.get("display_name") or m["id"]), m.get("description"), kind,
                               _link(meta.get("url")) or "https://poe.com", maker=m["owned_by"], context=m.get("context_length"),
                               tools="tools" in (m.get("supported_features") or []), sees="image" in (shape.get("input_modalities") or [])))
    return out


GATEWAYS: tuple[tuple[str, str, Callable[[Any], list[Row]]], ...] = (
    ("Vercel AI Gateway", "https://ai-gateway.vercel.sh/v1/models", slim_vercel),
    ("DeepInfra", "https://api.deepinfra.com/models/list", slim_deepinfra),
    ("Venice", "https://api.venice.ai/api/v1/models?type=all", slim_venice),
    ("Poe", "https://api.poe.com/v1/models", slim_poe),
)


def join_hosted(lists: list[list[Row]], known: set[str]) -> list[Row]:
    """One row per model, whoever hosts it, without the models in ``known``. The first gateway that describes it is the source."""
    out: dict[str, Row] = {}
    for m in (m for rows in lists for m in rows):
        key = norm(m["id"].split("/")[-1])
        if not m["kind"] or not key or key in known:
            continue
        have = out.setdefault(key, {**m, "hosts": []})
        if m["where"] not in have["hosts"]:
            have["hosts"].append(m["where"])
        if len(have["description"]) < 25 <= len(m["description"]):
            have.update({k: m[k] for k in ("where", "id", "url", "description", "name")})
        for k in ("maker", "context", "released", "open", "tools", "fixed", "sees"):
            have[k] = have.get(k) or m.get(k)
    return list(out.values())


def _gateways(words: list[str], category: str) -> Feed:
    async def fetch(client: httpx.AsyncClient, _: str, q: str, page: int) -> Rows:
        got = await asyncio.gather(_all_at_once(client, "OpenRouter", "https://openrouter.ai/api/v1/models"),
                                   *(_all_at_once(client, name, url, slim, FILE_SECONDS) for name, url, slim in GATEWAYS), return_exceptions=True)
        if isinstance(got[0], BaseException):  # without it every model would be listed twice
            raise got[0]
        lists = [x for x in got[1:] if not isinstance(x, BaseException)]
        if not lists:
            raise got[1]
        known = {norm(str(m.get("id")).split(":")[0].split("/")[-1]) for m in _rows(got[0], "data")}
        rows, more = _slice(join_hosted(lists, known), q, page)
        return [_decent(map_hosted)(x, category) for x in rows], more
    return _walk("Hosted model lists", "ai-gateway.vercel.sh", words, fetch)


def map_hosted(m: Row, category: str) -> Row | None:
    if len(m["description"]) < 25:
        return None
    topic, task = m["kind"]
    if topic == "Large language models" and m.get("sees"):
        topic = "Vision-language models"
    context = m.get("context")
    facts = {**({"context_window": context} if isinstance(context, int) and context > 0 and task == "chat" else {}),
             **({"tool_calling": True} if m.get("tools") else {}), **({"structured_output": True} if m.get("fixed") else {}),
             **({"tasks": [task, *(["vision"] if m.get("sees") and task == "chat" else [])]} if task else {})}
    modes = GIVES.get(topic, ["text", "image"])
    return _record(norm(m["where"]), m["id"], m["name"], category, m["url"], website_url=m["url"], summary=m["description"], publisher=m.get("maker"),
                   subcategories=[topic], pricing="usage-based", released_at=m.get("released"), tags=_tags("hosted", *m["hosts"]),
                   attributes={"availability": ["hosted", *(["open-weight"] if m.get("open") else [])], "modalities": modes, "hosted_by": m["hosts"], **facts})


# ------------------------------------------------------------- MCP servers --
def slim_docker_mcp(text: str) -> list[Row]:
    keep = ("description", "title", "type", "source", "upstream", "dateAdded", "metadata", "image", "icon")
    found = (yaml.safe_load(text) or {}).get("registry") or {}
    return [{**{k: s.get(k) for k in keep}, "id": key, "name": s.get("title") or key, "tools": len(s.get("tools") or [])}
            for key, s in found.items() if isinstance(s, dict)]


def map_docker_mcp(s: Row, category: str) -> Row | None:
    if not s.get("description"):
        return None
    meta, source, remote = s.get("metadata") or {}, str(s.get("source") or ""), s.get("type") == "remote"
    whole = _repo(s.get("upstream")) if not re.search(r"/tree/[^/]+/.+", source) else None  # many servers share one repository
    page, image = f"https://hub.docker.com/mcp/server/{s['id']}/overview", str(s.get("image") or "").split("@")[0]
    return _record("docker-mcp", s["id"], s["name"], category, page, website_url=_link(s.get("upstream")) or page, docs_url=page, repo_url=whole,
                   summary=_text(s["description"]), publisher=_text(meta.get("owner"), 100) or None, license=_licence(meta.get("license")),
                   popularity=int(meta.get("githubStars") or 0), released_at=_when(s.get("dateAdded")),
                   package={"docker": image} if image and not remote else {}, install=f"docker mcp server enable {s['id']}",
                   attributes={"install": ["remote" if remote else "docker"], **({"remote": True} if remote else {"transports": ["stdio"]})},
                   tags=_tags("mcp", "docker", meta.get("category"), *(meta.get("tags") or [])))


# ------------------------------------------------------------------ guides --
def _guides(repo: str, branch: str, maker: str) -> Callable[[list[str], str], Feed]:
    """Worked examples that an AI company publishes with a list of their titles and descriptions."""
    def slim(text: str) -> list[Row]:
        return [{**{k: g.get(k) for k in ("path", "date", "description")}, "name": g.get("title"), "topics": g.get("tags") or g.get("categories") or [],
                 "repo": repo, "branch": branch, "maker": maker}
                for g in yaml.safe_load(text) or [] if isinstance(g, dict) and g.get("path") and g.get("title") and not g.get("archived")]

    def make(words: list[str], category: str) -> Feed:
        async def fetch(client: httpx.AsyncClient, _: str, q: str, page: int) -> Rows:
            rows, more = _slice(await _all_at_once(client, f"{maker} guides", f"{RAW}/{repo}/{branch}/registry.yaml", slim, FILE_SECONDS, text=True), q, page)
            return [map_guide(x, category) for x in rows], more
        return _walk(f"{maker} guides", "raw.githubusercontent.com", words, fetch)
    return make


def map_guide(g: Row, category: str) -> Row | None:
    about = _text(g.get("description"))
    if len(about) < 25:
        return None
    url = f"https://github.com/{g['repo']}/blob/{g['branch']}/{g['path']}"
    return _record(f"{g['maker'].lower()}-guides", str(g["path"]), g["name"], category, url, website_url=url, summary=about, publisher=g["maker"], license="mit",
                   pricing="free", released_at=_when(g.get("date")), attributes={"platform": ["other"], "languages": ["python"]} if str(g["path"]).endswith((".ipynb", ".py"))
                   else {"platform": ["other"]}, tags=_tags("guide", "example code", *(str(t).replace("-", " ") for t in g["topics"])))


# ------------------------------------------------ add-ons for other software --
def slim_langchain(text: str) -> list[Row]:
    rows = [p for p in (yaml.safe_load(text) or {}).get("packages") or [] if isinstance(p, dict) and p.get("integration") is not False]
    return sorted(({"name": p["name"], "title": p.get("name_title"), "repo": p.get("repo"), "path": p.get("path"), "downloads": int(p.get("downloads") or 0)}
                   for p in rows if p.get("name") and p.get("repo") and int(p.get("downloads") or 0) >= 1000), key=lambda p: -p["downloads"])


def map_langchain(p: Row, category: str) -> Row | None:
    what = p.get("title") or re.sub(r"^langchain[-_]|[-_]langchain$", "", p["name"]).replace("-", " ").title()
    alone = p.get("path") in (None, "", ".", "/")
    where = f"https://github.com/{p['repo']}" + ("" if alone else f"/tree/HEAD/{p['path']}")
    return _record("langchain-packages", p["name"], f"{what} for LangChain", category, where, website_url=where, repo_url=_repo(where) if alone else None,
                   summary=f"Python package that lets agents and apps built with LangChain use {what}.", publisher=p["repo"].split("/")[0],
                   popularity=p["downloads"], package={"pypi": p["name"]}, install=f"pip install {p['name']}", pricing="free",
                   attributes={"languages": ["python"]}, tags=_tags("langchain", "python", what))


def slim_nextcloud(data: Any) -> list[Row]:
    out = []
    for a in _rows(data):
        words = (a.get("translations") or {}).get("en") or {}
        name, about = _text(words.get("name"), 150), _text(words.get("summary")) or _plain(words.get("description"))
        if a.get("id") and a.get("releases") and ("ai" in (a.get("categories") or []) or about_ai(name, about)):
            last = a["releases"][0]
            out.append({"id": a["id"], "name": name, "description": about, "site": a.get("website"), "docs": a.get("userDocs"), "at": a.get("created"),
                        "version": last.get("version"), "license": (last.get("licenses") or [None])[0], "kinds": a.get("categories") or []})
    return out


def map_nextcloud(a: Row, category: str) -> Row | None:
    if len(a["description"]) < 20:
        return None
    page = f"https://apps.nextcloud.com/apps/{a['id']}"
    return _record("nextcloud", a["id"], a["name"], category, page, website_url=page, docs_url=_link(a.get("docs")), repo_url=_repo(a.get("site")),
                   summary=f"For Nextcloud: {_text(a['description'], 400)}", version=a.get("version"), released_at=_when(a.get("at")), pricing="free",
                   license="agpl-3.0" if a.get("license") == "agpl" else _licence(a.get("license")), attributes={"host": ["other"]},
                   tags=_tags("nextcloud", "self-hosted", *a["kinds"]))


MOODLE_KINDS = {"mod": "Activity", "block": "Block", "qtype": "Question type", "aiprovider": "AI provider", "aiplacement": "AI feature", "tiny": "Editor add-on",
                "report": "Report", "qbank": "Question bank tool", "assignfeedback": "Assignment feedback", "tool": "Admin tool", "local": "Add-on"}


def slim_moodle(data: Any) -> list[Row]:
    return [{k: p.get(k) for k in ("name", "component", "source", "doc", "isPaid", "timelastreleased")} for p in _rows(data, "plugins")
            if p.get("component") and (about_ai(p.get("name"), "") or str(p["component"]).startswith("ai"))]


def map_moodle(p: Row, category: str) -> Row | None:
    page, kind = f"https://moodle.org/plugins/{p['component']}", MOODLE_KINDS.get(str(p["component"]).split("_")[0], "Add-on")
    return _record("moodle", p["component"], p["name"], category, page, website_url=page, docs_url=_link(p.get("doc")), repo_url=_repo(p.get("source")),
                   summary=f"{kind} for Moodle, the online learning platform: {_text(p['name'], 150)}.", pricing="paid" if p.get("isPaid") else "unknown",
                   released_at=_moment(p.get("timelastreleased")), attributes={"host": ["other"]}, tags=_tags("moodle", "education", kind))


def slim_qgis(text: str) -> list[Row]:
    if "<!ENTITY" in text.upper() or "<!DOCTYPE" in text[:2000].upper():
        raise ValueError("the list declares entities; refused")
    out: dict[str, Row] = {}
    for p in ET.fromstring(text.encode()):  # nosec B314
        get = {c.tag: (c.text or "").strip() for c in p}
        if get.get("deprecated") == "True" or not about_ai(p.get("name"), get.get("description")):
            continue
        out[str(p.get("name"))] = {"name": p.get("name"), "id": p.get("plugin_id"), "version": p.get("version"), "description": _plain(get.get("description")),
                                   "maker": get.get("author_name"), "repo": get.get("repository"), "at": get.get("create_date"),
                                   "downloads": int(get["downloads"]) if get.get("downloads", "").isdigit() else 0,
                                   "file": get.get("download_url")}
    return sorted(out.values(), key=lambda p: -p["downloads"])


def map_qgis(p: Row, category: str) -> Row | None:
    page = str(p.get("file") or "").split("/version/")[0] + "/"
    if len(p["description"]) < 25 or not page.startswith("https://plugins.qgis.org/"):
        return None
    return _record("qgis", str(p["id"]), p["name"], category, page, website_url=page, repo_url=_repo(p.get("repo")), publisher=_text(p.get("maker"), 100) or None,
                   summary=_text(p["description"]), version=p.get("version"), popularity=p["downloads"], released_at=_when(p.get("at")), pricing="free",
                   attributes={"host": ["other"], "languages": ["python"]}, tags=_tags("qgis", "maps", "geospatial"))


def slim_yunohost(data: Any) -> list[Row]:
    out = []
    for a in ((data or {}).get("apps") or {}).values():
        m = a.get("manifest") or {}
        up, about = m.get("upstream") or {}, _text((m.get("description") or {}).get("en"))
        if a.get("state") == "working" and m.get("id") and about_ai(m.get("name"), about):
            out.append({"id": m["id"], "name": m.get("name"), "description": about, "code": up.get("code"), "site": up.get("website"),
                        "license": up.get("license"), "package": (a.get("git") or {}).get("url"), "at": a.get("added_in_catalog")})
    return out


def map_yunohost(a: Row, category: str) -> Row | None:
    page = f"https://apps.yunohost.org/app/{a['id']}"
    return _record("yunohost", a["id"], a["name"], category, page, website_url=_link(a.get("site")) or page, repo_url=_repo(a.get("code")), summary=a["description"],
                   license=_licence(a.get("license")), pricing="free", released_at=_moment(a.get("at")), attributes={"self_hostable": True},
                   tags=_tags("self-hosted", "yunohost")) if a["description"] else None


# ---------------------------------------------------------------- packages --
def _platformio(words: list[str], category: str) -> Feed:
    async def fetch(client: httpx.AsyncClient, word: str, q: str, page: int) -> Rows:
        data, _ = await _json(client, "PlatformIO", "https://api.registry.platformio.org/v3/search", {"query": f"{word} {q}".strip(), "page": page + 1})
        rows = _rows(data, "items")
        return [_decent(map_platformio)(x, category) for x in rows], bool(rows) and int(data.get("total") or 0) > (page + 1) * int(data.get("limit") or 10)
    return _walk("PlatformIO", "api.registry.platformio.org", words, fetch)


def map_platformio(p: Row, category: str) -> Row | None:
    about, owner = _text(p.get("description")), (p.get("owner") or {}).get("username")
    if not owner or p.get("type") != "library" or len(about) < 25 or not about_ai(p.get("name"), f"{about} {' '.join(p.get('keywords') or [])}"):
        return None
    page = f"https://registry.platformio.org/libraries/{owner}/{p['name']}"
    return _record("platformio", f"{owner}/{p['name']}", p["name"], category, page, website_url=page, summary=about, publisher=owner,
                   license=_licence(p.get("license")), version=(p.get("version") or {}).get("name"), popularity=int(p.get("stars_count") or 0), pricing="free",
                   install=f"pio pkg install --library \"{owner}/{p['name']}\"", attributes={"registry": ["other"], "languages": ["c++"]},
                   tags=_tags("microcontroller", "embedded", *(p.get("keywords") or [])))


def _clojars(words: list[str], category: str) -> Feed:
    async def fetch(client: httpx.AsyncClient, word: str, q: str, page: int) -> Rows:
        data, _ = await _json(client, "Clojars", "https://clojars.org/search", {"q": f"{word} {q}".strip(), "format": "json", "page": page + 1})
        rows = _rows(data, "results")
        return [map_clojars(x, category) for x in rows], bool(rows) and int(data.get("total-hits") or 0) > (page + 1) * int(data.get("results-per-page") or 24)
    return _walk("Clojars", "clojars.org", words, fetch)


def map_clojars(p: Row, category: str) -> Row | None:
    group, name, about = p.get("group_name"), p.get("jar_name"), _text(p.get("description"))
    if not group or not name or len(about) < 25 or not about_ai(name, about):
        return None
    page = f"https://clojars.org/{group}/{name}" if group != name else f"https://clojars.org/{name}"
    return _record("clojars", f"{group}/{name}", name, category, page, website_url=page, summary=about, publisher=group, version=p.get("version"), pricing="free",
                   attributes={"registry": ["other"], "languages": ["other"]}, tags=_tags("clojure", "jvm"))


# ----------------------------------------------------------- curated lists --
# Heading in the list -> our category. Headings that are not named here (courses, books, papers) are left out.
SHELVES: dict[str, str] = {head: shelf for shelf, heads in {
    "tooling": ("deep learning frameworks", "high-performance compute libraries", "rust ml frameworks", "julia ml frameworks", "nlp & transformers",
                "data processing & manipulation", "classical ml & gradient boosting", "data engineering & feature stores", "data quality & validation",
                "data labeling & annotation", "automl & hyperparameter optimization", "interactive ml apps & notebooks", "model training & optimization utilities",
                "quantization, distillation & optimization", "full training frameworks", "lora / peft tools", "synthetic data generation", "distributed training",
                "model quantization & optimization", "experiment tracking & versioning", "model hubs & registries", "model packaging & deployment",
                "deployment & orchestration", "feature engineering & data preparation", "alignment & rlhf tools", "interpretability & explainability",
                "ml frameworks & platforms", "deployment & serving", "llm training frameworks", "reinforcement learning & robotics", "computer vision",
                "time series & scientific ai", "probabilistic programming & bayesian ml"),
    "local-inference": ("local / on-device inference", "high-performance serving & api servers", "additional inference engines", "inference kernels & runtime primitives",
                        "edge / on-device ai", "run models locally", "llm inference"),
    "frameworks": ("single-agent frameworks", "agent frameworks", "llm application frameworks", "other llm frameworks", "ports to other languages"),
    "orchestration": ("multi-agent orchestration", "agent protocols & standards"),
    "memory": ("agent context, memory & knowledge", "agent memory & state"),
    "coding-agents": ("autonomous coding agents", "ai-native ides & development environments", "ai coding assistants", "ai editors & ide assistants",
                      "coding agents & clis", "code review, testing & qa", "browser-based tools", "ides and code editors", "command line tools",
                      "task management for ai coding"),
    "agents": ("domain-specific agents", "personal & general-purpose agents", "openclaw ecosystem", "tools > agents"),
    "vector-databases": ("vector databases & search engines", "vector databases", "vector search libraries and tools", "relational database extensions"),
    "rag": ("embedding models", "rag frameworks & advanced retrieval tools", "knowledge graphs for rag", "web data ingestion", "document conversion & preprocessing",
            "rag, memory & data", "frameworks that facilitate rag", "knowledge management"),
    "voice": ("speech & audio model codebases", "voice & text-to-speech", "transcription & dictation"),
    "tools": ("image generation & editing", "face swap & deepfake", "video generation", "audio / music / voice generation", "3d & creative tools",
              "local ai chat uis & personal assistants", "desktop & mobile ai apps", "full self-hosted ai platforms", "general assistants", "answer engines",
              "papers & literature", "summarizers & reading", "image generators", "photo editing & enhancement", "avatars, headshots & portraits",
              "specialized image tools", "video generators", "avatars & presenters", "editing & repurposing", "video utilities", "music generation",
              "audio editing & mastering", "writing assistants", "marketing & social content", "translation & localization", "seo & ai visibility", "meetings & notes",
              "presentations & documents", "tasks & knowledge", "email & communication", "everyday utilities", "design & branding", "3d & games",
              "comics & storytelling", "data & analytics", "sales, marketing & support", "careers & hiring", "study & tutoring tools", "ai content detection",
              "legal & compliance", "interfaces & creative toolkits", "specialized ai apis", "creative writing & narrative ai", "hr & recruiting ai",
              "legal ai & contract analysis", "finance & quantitative ai", "medical imaging & healthcare ai"),
    "observability": ("monitoring, evaluation & observability", "observability & evaluation", "billing & cost tracking"),
    "security": ("guardrails & safety tools", "adversarial & red-teaming tools", "responsible ai development", "privacy-preserving ai", "ai security & guardrails",
                 "adversarial ml & classical models", "llm & genai red teaming", "agentic ai & mcp attack tools", "ai-assisted offensive security",
                 "input/output guardrails", "agent runtime security & sandboxing", "mcp security", "model & artifact scanning", "ai-assisted defensive security",
                 "privacy & confidential computing", "data & supply chain security"),
    "evaluation": ("benchmark suites", "evaluation frameworks", "safety evaluation frameworks", "embedding benchmarks", "benchmarks & leaderboards",
                   "llm evaluation:", "benchmarks & evaluations", "metrics & evaluation > tools"),
    "datasets": ("high-quality open datasets & data tools",),
    "ui": ("ui components & chat libraries",),
    "plugins": ("ide plugins & extensions", "browser extensions", "plugins and extensions"),
    "sdks": ("sdks & api development tools", "cli tools & api clients"),
    "providers": ("model developers", "inference platforms & model hubs", "gateways & routers"),
    "compute": ("gpu clouds & compute", "edge ai & dev boards"),
    "low-code": ("chatbot builders", "app & website builders", "tools > low-code"),
    "workflows": ("workflow automation",),
    "browsers": ("browser & web agents", "autonomous web agents", "computer-use agents", "ai web automation tools", "dev tools", "ai web scrapers/crawlers",
                 "web search & query tools", "tools > ai"),
}.items() for head in heads}
LISTS = {"alvinunreal/awesome-opensource-ai": "HEAD", "eudk/awesome-ai-tools": "HEAD", "ottosulin/awesome-ai-security": "HEAD",
         "kyrolabs/awesome-langchain": "HEAD", "steel-dev/awesome-web-agents": "HEAD", "angrykoala/awesome-browser-automation": "HEAD",
         "filipecalegario/awesome-vibe-coding": "HEAD", "Hannibal046/Awesome-LLM": "HEAD", "Danielskry/Awesome-RAG": "HEAD"}


def shelf(e: Row) -> str | None:
    """The category for a heading. Where one word means different things in different lists, the heading above it decides."""
    return SHELVES.get(f"{e['top']} > {e['under']}") or SHELVES.get(e["under"])


def map_skill_link(e: Row, category: str) -> Row | None:
    """A skill in somebody's repository; "maker/skill" is how the list writes the name."""
    maker, _, name = str(e.get("name") or "").rpartition("/")
    rec = map_curated({**e, "name": name.replace("-", " ").strip().capitalize() or e.get("name")}, category)
    return rec and {**rec, "publisher": maker or rec.get("publisher"), "tags": ["agent skill"]}


# ------------------------------------------------------------------- wiring --
def _yaml_file(source: str, url: str, slim: Callable[[Any], list[Row]], mapper: Callable[[Row, str], Row | None]):
    """Like ``_published`` for files that are not JSON."""
    def make(words: list[str], category: str) -> Feed:
        async def fetch(client: httpx.AsyncClient, _: str, q: str, page: int) -> Rows:
            rows, more = _slice(await _all_at_once(client, source, url, slim, FILE_SECONDS, text=True), q, page)
            return [_decent(mapper)(x, category) for x in rows], more
        return _walk(source, httpx.URL(url).host, words, fetch)
    return make


MAKERS: dict[str, Callable[[list[str], str], Feed]] = {
    "gateways": _gateways,
    "dockermcp": _yaml_file("Docker MCP Catalog", "https://desktop.docker.com/mcp/catalog/v3/catalog.yaml", slim_docker_mcp, map_docker_mcp),
    "oaiguides": _guides("openai/openai-cookbook", "main", "OpenAI"),
    "anthguides": _guides("anthropics/claude-cookbooks", "main", "Anthropic"),
    "lcpackages": _yaml_file("LangChain packages", f"{RAW}/langchain-ai/docs/main/packages.yml", slim_langchain, map_langchain),
    "nextcloud": _published("Nextcloud", "https://apps.nextcloud.com/api/v1/apps.json", slim_nextcloud, map_nextcloud),
    "moodle": _file("Moodle", "download.moodle.org", "https://download.moodle.org/api/1.3/pluglist.php", slim_moodle, map_moodle),
    "qgis": _yaml_file("QGIS", "https://plugins.qgis.org/plugins/plugins.xml?qgis=3.40", slim_qgis, map_qgis),
    "yunohost": _published("YunoHost", "https://apps.yunohost.org/default/v3/apps.json", slim_yunohost, map_yunohost),
    "platformio": _platformio, "clojars": _clojars,
    "morelinks": _curated("Curated lists", LISTS, shelf, map_curated),
    "skilllinks": _curated("Awesome Agent Skills", {"VoltAgent/awesome-agent-skills": "HEAD", "heilcheng/awesome-agent-skills": "HEAD"},
                           lambda e: "skills" if e["under"].endswith("skills") or e["top"] == "official skill directories"
                           or e["under"].startswith("official skills") else None, map_skill_link),
}
LOOKUPS: dict[str, dict[str, list[str]]] = {
    "models": {"gateways": [""]},
    "mcp-servers": {"dockermcp": [""]},
    "workflows": {"oaiguides": [""], "anthguides": [""]},
    "integrations": {"lcpackages": [""]},
    "plugins": {"nextcloud": [""], "moodle": [""], "qgis": [""]},
    "tools": {"yunohost": [""]},
    "sdks": {"platformio": ["tensorflow", "machine learning", "neural network", "openai", "llm", "chatgpt", "edge impulse"],
             "clojars": ["llm", "openai", "mcp", "claude", "machine learning"]},
    "skills": {"skilllinks": [""]},
}
MIXED = {"morelinks": sorted(set(SHELVES.values()))}
for _key, _categories in MIXED.items():
    for _category in _categories:
        LOOKUPS.setdefault(_category, {})[_key] = [""]
# Files of ten megabytes and more: read in the background only.
BACKGROUND = {"nextcloud", "moodle", "qgis"}
