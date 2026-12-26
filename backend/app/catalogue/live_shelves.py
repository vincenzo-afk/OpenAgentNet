"""Lessons, tests, voices, models for the browser, apps to host yourself and fourteen more curated lists.

All of them are public files or documented APIs that answer without a key, under a licence or terms that allow reading. What was
looked at and not used is named with its reason in docs/CATALOGUE.md.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from typing import Any

import httpx

from app.catalogue import facts
from app.catalogue.live import Feed, _rows
from app.catalogue.live_extra import _yaml_file
from app.catalogue.live_more import RAW, Row, _decent, _published, _tags, about_ai, entries, map_curated
from app.catalogue.live_wide import written_out
from app.catalogue.live_registries import FILE_SECONDS, Rows, _all_at_once, _licence, _link, _plain, _record, _repo, _slice, _text, _walk


# ----------------------------------------------------------------- lessons --
LEARN = "https://learn.microsoft.com/api/catalog/?type=modules,learningPaths&locale=en-us&subject=artificial-intelligence"


def slim_learn(data: Any) -> list[Row]:
    rows = [{**{k: x.get(k) for k in ("uid", "url", "levels", "products", "roles", "last_modified")}, "name": x.get("title"), "description": _plain(x.get("summary")),
             "minutes": x.get("duration_in_minutes"), "path": kind == "learningPaths", "use": x.get("popularity") or 0}
            for kind in ("modules", "learningPaths") for x in (data.get(kind) or [])]
    return sorted(rows, key=lambda x: -x["use"])


def map_learn(x: Row, category: str) -> Row | None:
    """Free lessons. Their popularity is a share between nought and one, not a count, so none is recorded."""
    url = str(_link(x.get("url")) or "").split("?")[0]
    if not url or not x.get("uid") or not x.get("name") or len(x["description"]) < 25 or not about_ai(x["name"], x["description"]):
        return None  # lessons on databases and storage are filed under AI as well
    minutes = int(x.get("minutes") or 0)
    about = x["description"].rstrip(" .") + "." + (f" {'Course' if x['path'] else 'Lesson'} of about {minutes} minutes." if minutes else "")
    return _record("microsoft-learn", x["uid"], x["name"], category, url, website_url=url, docs_url=url, summary=about, publisher="Microsoft", pricing="free",
                   attributes={"platform": ["other"]}, tags=_tags("guide", "course" if x["path"] else "lesson", *(x.get("levels") or []),
                                                                 *(str(p).replace("-", " ") for p in x.get("products") or [])))


# ------------------------------------------------------------------- tests --
INSPECT = "https://ukgovernmentbeis.github.io/inspect_evals"


_ABOUT_TEST = re.compile(r"\b(benchmark|evaluat|test|measur|dataset|assess|task|question)", re.I)
_NOT_ABOUT = re.compile(r"^(⚠|Source:|Authors?\b|Contributed)|[†¶§]")  # notes for contributors and lists of authors


def slim_inspect(data: Any) -> list[Row]:
    """The first part of each test's own page; the rest of the index is how to run it."""
    seen: dict[str, Row] = {}
    for x in _rows(data):
        m = re.fullmatch(r"evals/([\w-]+)/index\.html", str(x.get("href")).split("#")[0])
        if m and not x.get("section") and m[1] not in seen:
            seen[m[1]] = {"id": m[1], "name": _text(x.get("title"), 200), "description": next((p for part in str(x.get("text") or "").split("\n\n") if (p := _text(part)) and _ABOUT_TEST.search(p) and not _NOT_ABOUT.search(p)), "")}
    return list(seen.values())


def map_inspect(x: Row, category: str) -> Row | None:
    if not x["name"] or len(x["description"]) < 40:
        return None
    url = f"{INSPECT}/evals/{x['id']}/"
    return _record("inspect-evals", x["id"], x["name"], category, url, website_url=url, docs_url=url, repo_url=None, summary=x["description"], pricing="free",
                   tags=_tags("benchmark", "inspect", "evaluation"))


# ------------------------------------------------------------------ voices --
_LANGUAGE = {"en": "English", "de": "German", "fr": "French", "es": "Spanish", "it": "Italian", "nl": "Dutch", "pt": "Portuguese", "pl": "Polish", "tr": "Turkish", "uk": "Ukrainian",
             "ja": "Japanese", "zh-CN": "Chinese", "ca": "Catalan", "fa": "Persian", "bn": "Bengali", "be": "Belarusian", "cs": "Czech", "da": "Danish", "el": "Greek", "et": "Estonian",
             "fi": "Finnish", "ga": "Irish", "hr": "Croatian", "hu": "Hungarian", "lt": "Lithuanian", "lv": "Latvian", "mt": "Maltese", "ro": "Romanian", "sk": "Slovak",
             "sl": "Slovenian", "sv": "Swedish", "bg": "Bulgarian", "multilingual": "Multilingual", "universal": "Any language",
             "ewe": "Ewe", "hau": "Hausa", "lin": "Lingala", "tw_akuapem": "Akuapem Twi", "tw_asante": "Asante Twi", "yor": "Yoruba"}
_COQUI = {"tts_models": ("Text-to-speech voice", "Speech synthesis"), "voice_conversion_models": ("Voice conversion model", "Voice cloning")}  # vocoders are parts, not voices


def slim_coqui(data: Any) -> list[Row]:
    return [{"id": f"{kind}/{lang}/{corpus}/{model}", "kind": kind, "lang": lang, "corpus": corpus, "model": model, "name": f"{model} {corpus} {lang}", "description": _text(m.get("description")),
             "license": m.get("license"), "author": m.get("author")}
            for kind in _COQUI for lang, sets in (data.get(kind) or {}).items() for corpus, models in sets.items() for model, m in models.items()]


def map_coqui(x: Row, category: str) -> Row | None:
    what, shelf = _COQUI[x["kind"]]
    language = _LANGUAGE.get(x["lang"])
    if not language:
        return None
    url = "https://github.com/coqui-ai/TTS"
    terms = str(x.get("license") or "").lower().strip()
    own = f" {x['description'].rstrip('.')}." if len(x["description"]) > 15 else ""
    return _record("coqui-tts", x["id"], f"{re.sub(r'[_ ]|--', ' ', x['model'])} ({language}, {x['corpus'].replace('_', ' ')})", category, url, website_url=url, publisher="Coqui",
                   summary=f"{what} for the Coqui TTS toolkit, which runs on your own computer. Language: {language}.{own}", license=written_out(terms) or (_licence({"apache 2.0": "apache-2.0"}.get(terms, terms)) if re.fullmatch(r"[a-z0-9. -]{3,20}", terms) else None),
                   install=f"tts --model_name {x['id']}", pricing="free", subcategories=[shelf], attributes={"deployment": ["local"]},
                   tags=_tags("coqui", "tts", "offline", language))


# ------------------------------------------------ models that run in a browser --
_WEB_MODEL = re.compile(r'model:\s*"(https://huggingface\.co/[^"]+)",\s*model_id:\s*"([^"]+)"(.*?)\n    \}', re.S)
_PACKED = re.compile(r"-(q\d+f\d+(_\d)?|b\d+|q\d+)(?=-|$).*$", re.I)


def slim_webllm(text: str) -> list[Row]:
    """One entry per model: the list has one for every way of packing it. The smallest decides the memory."""
    models: dict[str, Row] = {}
    for at, mid, rest in _WEB_MODEL.findall(text):
        base, need = _PACKED.sub("", mid), re.search(r"vram_required_MB:\s*([\d.]+)", rest)
        row = models.setdefault(base, {"id": base, "name": re.sub(r"(?<=\d)_(?=\d)", ".", base.replace("-MLC", "")), "description": "", "url": at.split("/resolve/")[0].rstrip("/"), "mb": None, "kinds": 0,
                                       "embeds": "ModelType.embedding" in rest, "sees": "ModelType.VLM" in rest})
        row["kinds"] += 1
        if need and (row["mb"] is None or float(need[1]) < row["mb"]):
            row.update(mb=float(need[1]), url=at.split("/resolve/")[0].rstrip("/"))
    return list(models.values())


def map_webllm(x: Row, category: str) -> Row | None:
    size, gb = facts.size_in_name(x["name"]), round(x["mb"] / 1024, 1) if x.get("mb") else None
    what = "Embedding model" if x["embeds"] else "Model for text and pictures" if x["sees"] else "Language model"
    small = size is not None and size <= 4
    return _record("webllm", x["id"], f"{x['name']} for the browser", category, "https://github.com/mlc-ai/web-llm", website_url=x["url"], docs_url="https://webllm.mlc.ai/docs/",
                   publisher=x["url"].split("/")[3], pricing="free",
                   summary=f"{what} that runs inside a web browser with WebLLM and WebGPU, without a server." + (f" Needs about {gb:g} GB of graphics memory." if gb else ""),
                   subcategories=["Embedding" if x["embeds"] else "Vision-language models" if x["sees"] else "Small language models" if small else "Large language models"],
                   attributes={"availability": ["open-weight"], "modalities": ["embedding"] if x["embeds"] else ["text", "image"] if x["sees"] else ["text"],
                               "tasks": ["embedding"] if x["embeds"] else ["chat"], **({"parameters_b": size} if size else {}), **({"min_vram_gb": gb} if gb else {})},
                   tags=_tags("webgpu", "browser", "webllm", "local"))


# -------------------------------------------------- servers and skills packed --
def slim_toolhive(data: Any) -> list[Row]:
    return [{"id": x.get("name"), "name": x.get("title") or str(x.get("name")).split("/")[-1], "description": _text(x.get("description")), "repo": (x.get("repository") or {}).get("url"),
             "remote": next((r.get("url") for r in x.get("remotes") or [] if isinstance(r, dict)), None),
             "image": next((p.get("identifier") for p in x.get("packages") or [] if p.get("registryType") == "oci"), None), "status": x.get("status"), "place": place,
             "folder": next((f"{p['url'].removesuffix('.git')}/tree/{p['ref']}/{p['subfolder'].strip('/')}" for p in x.get("packages") or [] if p.get("url") and p.get("ref") and p.get("subfolder")), None)}
            for kind, place in (("servers", "mcp-servers"), ("skills", "skills")) for x in _rows((data.get("data") or {}), kind) if x.get("name")]


def map_toolhive(x: Row, category: str) -> Row | None:
    repo, code = _repo(x.get("repo")), _link(x.get("folder") if category == "skills" else x.get("repo"))
    if len(x["description"]) < 25 or not (code or x.get("remote")) or x.get("status") not in (None, "active"):
        return None
    more: Row = ({"attributes": {"skill_format": "agent-skills"}} if category == "skills" else
                 {"attributes": {"install": ["remote"], "remote": True} if x.get("remote") else {"install": ["docker"]}, "package": {"docker": x["image"]} if x.get("image") else {}})
    # Many skills share one repository, so only a server may be recognised by it.
    return _record("toolhive", f"{x['place']}/{x['id']}", x["name"], category, "https://github.com/stacklok/toolhive-catalog", website_url=code or x["remote"],
                   repo_url=repo if category == "mcp-servers" else None, summary=x["description"], tags=_tags("toolhive", "mcp" if category == "mcp-servers" else "agent skill"), **more)


def _toolhive(words: list[str], category: str) -> Feed:
    async def fetch(client: httpx.AsyncClient, _: str, q: str, page: int) -> Rows:
        rows = await _all_at_once(client, "ToolHive", f"{RAW}/stacklok/toolhive-catalog/main/pkg/catalog/toolhive/data/registry-upstream.json", slim_toolhive, FILE_SECONDS)
        rows, more = _slice([r for r in rows if r["place"] == category], q, page)
        return [_decent(map_toolhive)(x, category) for x in rows], more
    return _walk("ToolHive", "raw.githubusercontent.com", words, fetch)


# ---------------------------------------------------- apps to host yourself --
_SOURCE = re.compile(r"\[Source Code\]\((https?://[^)\s]+)\)")


def slim_selfhosted(text: str) -> list[Row]:
    """The part about generative AI, and whatever else says that it has to do with AI."""
    out = []
    for line, e in ((line, e) for line in text.splitlines() if line.startswith("- [") for e in entries(line)):
        about = re.split(r"\s*\((?:\[?(?:Demo|Source Code|Clients)\b)|\s*`", e["description"])[0].strip()
        code = _SOURCE.search(line)
        terms = re.findall(r"`([^`]+)`", line.replace("`⚠`", ""))
        out.append({"name": e["name"], "url": e["url"], "description": about, "code": code[1] if code else None, "license": terms[0] if terms else None})
    heading = re.search(r"^### Generative Artificial Intelligence.*?(?=^### )", text, re.M | re.S)
    named = set(re.findall(r"^- \[[^\]]+\]\((\S+?)\)", heading[0], re.M)) if heading else set()
    return [x for x in out if x["url"].startswith("http") and (x["url"] in named or about_ai(x["name"], x["description"]))]


def map_selfhosted(x: Row, category: str) -> Row | None:
    url, code = _link(x.get("url")), _link(x.get("code"))
    if not url or len(x["description"]) < 20:
        return None
    where = httpx.URL(url)
    return _record("awesome-selfhosted", f"{where.host.removeprefix('www.')}{where.path.rstrip('/')}".lower(), x["name"], category, "https://github.com/awesome-selfhosted/awesome-selfhosted",
                   website_url=url, repo_url=_repo(code or url), summary=x["description"], license=_licence(x.get("license")), tags=_tags("self-hosted"))


# ----------------------------------------------------------- curated lists --
DEVTOOLS = {**dict.fromkeys(("sdks", "javascript/typescript", "python", "java", "go", "rust", "kotlin", "c#/.net", "scala", "dart", "ruby", "elixir", "c/c++", "swift", "bash", "common lisp",
                             "libraries"), "sdks"),
            "frameworks": "frameworks", "testing tools": "evaluation", "authorization testing": "security", "proxies and gateways": "tooling", "development tools": "tooling", "utilities": "tooling",
            "hosting": "tooling"}
GENERATIVE = {"vibe coding": "coding-agents", "ai-powered code generation": "coding-agents", "running llms locally": "local-inference", "retrieval-augmented generation (rag)": "rag",
              "retrieval-augmented generation": "rag", "embeddings and semantic search": "vector-databases", "autonomous llm agents": "agents", "multi-agents": "frameworks", "llm evaluation": "evaluation",
              "llmops": "tooling", "programming frameworks for llms": "frameworks", "attacks on llms": "security", "model context protocol": "tools", "everything to markdown to llms": "tools",
              "online tools and applications": "tools", "text-related generative tools": "tools", "ai tools for research": "research", "ai tools for searching": "tools",
              "image synthesis": "tools", "image upscaling": "tools", "image restoration": "tools", "video and animation": "tools", "audio and music": "voice", "speech": "voice",
              "text-to-speech and avatars": "voice", "text-to-speech": "voice", "speech-to-text": "voice", "speech-to-text and spoken content analysis": "voice", "podcast generators": "voice"}
LLMOPS = {"inference engine": "local-inference", "agent framework": "frameworks", "application framework": "frameworks", "llm router": "providers", "ai gateway": "providers",
          "observation": "observability", "chatbot": "ui", "inference platform": "compute", "finetune": "tooling", "framework": "tooling", "benchmark": "evaluation", "evaluation": "evaluation",
          "rag": "rag", "sandbox": "harness", "workflow": "workflows", "ai terminal": "coding-agents", "code agent": "coding-agents", "database": "vector-databases", "ai agent": "agents",
          "memory": "memory", "middleware": "local-inference", "guardrails": "security", "browser": "browsers", "tool": "tools", "data": "tooling", "alignment": "tooling"}
HARNESS = {"coding-agent harnesses": "coding-agents", "runtime foundations & control layers": "harness", "sandboxes & execution infrastructure": "harness", "multi-agent orchestration": "orchestration",
           "workflow, profiles & asset management": "skill-packaging", "browser, mcp & tool integration": "browsers", "memory & knowledge systems": "memory",
           "telemetry, tracing & performance": "observability", "security, authorization & policy": "security", "verification & quality gates": "evaluation", "web, gui & computer use": "evaluation",
           "tools, apis & mcp": "evaluation", "multi-agent, general & interactive": "evaluation", "coding & terminal agents": "evaluation"}
PRODUCTION = {"llm application / rag": "rag", "llm serving / inference": "local-inference", "llm training / finetuning": "tooling", "llm data preprocessing": "tooling",
              "llm evaluation framework": "evaluation", "llm testing / monitoring": "observability", "llm agent benchmarks": "evaluation", "llm guardrails / security": "security"}
CODING = {"developer productivity tools": "coding-agents", "coding agents": "coding-agents", "cli tools": "coding-agents", "mcp servers and directories": "mcp-servers",
          "code review and refactoring": "coding-agents", "app builders": "low-code", "testing and qa": "evaluation", "code editors and assistants": "coding-agents", "security": "security",
          "ai frameworks and sdks": "frameworks", "devops and infrastructure": "tooling", "ui generators": "ui", "documentation": "tools", "code search and navigation": "coding-agents",
          "local llm tools": "local-inference", "code completion": "coding-agents", "database and api tools": "integrations"}
BUILDING = {"workflows": "workflows", "tools": "tools", "testing": "evaluation", "benchmarks": "evaluation", "security": "security", "frameworks": "frameworks", "datasets": "datasets"}
_READING = re.compile(r"(^|\.)(arxiv\.org|medium\.com|towardsdatascience\.com|substack\.com|youtube\.com|youtu\.be|twitter\.com|x\.com|reddit\.com|docs\.google\.com|"
                      r"linkedin\.com|wikipedia\.org|discord\.(gg|com)|amazon\.com)$")
_POST = re.compile(r"/(blog|posts?|articles?|news|papers?|abs|courses?|guides?|tutorials?)/|\.pdf$|/(collections|datasets)/", re.I)


def _tool(e: Row) -> bool:
    """Lists mix tools with things to read; those have pages of their own here."""
    url = httpx.URL(e["url"]) if e["url"].startswith("https://") else None
    return bool(url) and not re.match(r"(introducing|announcing|how to|what is|why) ", e["name"], re.I) and not _READING.search(url.host) and not _POST.search(url.path) and len(e["description"]) >= 25


LISTS: dict[str, tuple[str, str, Callable[[Row], str | None]]] = {  # repository -> branch, file, and where its headings belong
    "filipecalegario/awesome-generative-ai": ("main", "README.md", lambda e: GENERATIVE.get(e["under"])),
    "keon/awesome-nlp": ("main", "README.md", lambda e: "tooling" if e["top"] == "libraries" or e["under"] in ("annotation tools", "services") else None),
    "n2cholas/awesome-jax": ("main", "readme.md", lambda e: "tooling" if e["top"] in ("libraries", "new libraries") or e["under"] in ("libraries", "new libraries") else None),
    "jtoy/awesome-tensorflow": ("master", "README.md", lambda e: "tooling" if e["top"] in ("libraries", "tools/utilities") else None),
    "punkpeye/awesome-mcp-devtools": ("main", "README.md", lambda e: DEVTOOLS.get(e["under"])),
}
LISTS |= {
    "ai-for-developers/awesome-ai-coding-tools": ("main", "README.md", lambda e: CODING.get(e["under"])),
    "jim-schwoebel/awesome_ai_agents": ("main", "README.md", lambda e: "agents" if e["top"] == "learning" and e["under"] == "repositories" else BUILDING.get(e["under"]) if e["top"] == "building" else None),
    "hashgraph-online/awesome-codex-plugins": ("main", "README.md", lambda e: "plugins" if e["top"] == "community plugins" else None),
    "InftyAI/Awesome-LLMOps": ("main", "README.md", lambda e: LLMOPS.get(e["under"]) if e["top"] in ("inference", "orchestration", "runtime", "training") else None),
    "walkinglabs/awesome-harness-engineering": ("main", "README.md", lambda e: HARNESS.get(e["under"])),
    "jihoo-kim/awesome-production-llm": ("main", "README.md", lambda e: PRODUCTION.get(e["top"])),
    "DavidZWZ/Awesome-Deep-Research": ("main", "README.md", lambda e: "research" if e["top"] == "open-source implementations" else None),
    "dangkhoasdc/awesome-vector-database": ("main", "README.md", lambda e: "vector-databases" if e["top"].startswith("multidimensional") else None),
    "awesome-mlops/awesome-ml-monitoring": ("main", "README.md", lambda e: "observability"),
}
LISTED = ["tools", "tooling", "voice", "coding-agents", "agents", "frameworks", "sdks", "local-inference", "rag", "vector-databases", "evaluation", "security", "research", "plugins", "providers", "observability", "ui", "compute", "harness",
          "workflows", "memory", "browsers", "orchestration", "skill-packaging", "low-code", "mcp-servers", "integrations", "datasets"]


def _lists(words: list[str], category: str) -> Feed:
    async def fetch(client: httpx.AsyncClient, full: str, q: str, page: int) -> Rows:
        branch, file, place = LISTS[full]

        def slim(text: str) -> list[Row]:
            return [{**e, "list": full, "branch": branch, "place": where} for e in entries(text) if _tool(e) and (where := place(e))]
        rows = await _all_at_once(client, "Curated lists", f"{RAW}/{full}/{branch}/{file}", slim, FILE_SECONDS, text=True)
        rows, more = _slice([r for r in rows if category in ("", r["place"])], q, page)
        return [_decent(map_curated)(x, x["place"]) for x in rows], more
    return _walk("Curated lists", "raw.githubusercontent.com", list(LISTS), fetch)


# ------------------------------------------------------------------ wiring --
MAKERS: dict[str, Callable[[list[str], str], Feed]] = {
    "mslearn": _published("Microsoft Learn", LEARN, slim_learn, map_learn),
    "inspect": _published("Inspect Evals", f"{INSPECT}/search.json", slim_inspect, map_inspect),
    "coqui": _published("Coqui TTS", f"{RAW}/coqui-ai/TTS/dev/TTS/.models.json", slim_coqui, map_coqui),
    "webllm": _yaml_file("WebLLM", f"{RAW}/mlc-ai/web-llm/main/src/config.ts", slim_webllm, map_webllm),
    "toolhive": _toolhive,
    "selfhosted": _yaml_file("Awesome Self-Hosted", f"{RAW}/awesome-selfhosted/awesome-selfhosted/master/README.md", slim_selfhosted, map_selfhosted),
    "morelists": _lists,
}
LOOKUPS: dict[str, dict[str, list[str]]] = {
    "workflows": {"mslearn": [""]}, "evaluation": {"inspect": [""]}, "voice": {"coqui": [""]}, "models": {"webllm": [""]},
    "mcp-servers": {"toolhive": [""]}, "skills": {"toolhive": [""]}, "tools": {"selfhosted": [""]},
}
MIXED = {"morelists": LISTED}
for _key, _categories in MIXED.items():
    for _category in _categories:
        LOOKUPS.setdefault(_category, {})[_key] = [""]
BACKGROUND = {"inspect"}  # two megabytes: read in the background only
