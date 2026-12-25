"""Hubs where people share prompts, Claude Code parts, ComfyUI nodes, one-click AI apps, training environments and maps of the Earth,
and a few more long lists.

All of them are public files or APIs that answer without a key and whose robots.txt and terms do not forbid reading. What the hubs
themselves mark as risky, broken or archived is left out, and so are adverts and entries that say nothing about themselves. The
sources that were looked at and not used are named with their reasons in docs/CATALOGUE.md.
"""

from __future__ import annotations

import os.path
import re
from collections.abc import Callable
from typing import Any

import httpx
import yaml

from app.catalogue.live import Feed, _json, _kept, _rows
from app.catalogue.live_extra import _moment, _yaml_file
from app.catalogue.live_more import RAW, Row, _decent, _published, _tags, about_ai, entries, map_curated, map_listed_mcp
from app.catalogue.live_registries import FILE_SECONDS, Rows, _all_at_once, _licence, _link, _plain, _repo, _record, _slice, _text, _walk, _when
from app.catalogue.live_wide import _placed, written_out


# ----------------------------------------------------------------- prompts --
def _langhub(words: list[str], category: str) -> Feed:
    """Public prompts of the LangChain Hub. Its list shows no use counts without an account, so none are recorded."""
    async def read(client: httpx.AsyncClient, q: str, token: Any):
        data, _ = await _json(client, "LangChain Hub", "https://api.smith.langchain.com/repos", {
            "is_public": "true", "is_archived": "false", "page_size": 50, **({"query": q} if q else {}), **({"cursor": str(token)} if token else {})})
        return _kept([_decent(map_langhub)(p, category) for p in _rows(data, "repos")]), data.get("next_cursor") or None
    return Feed("LangChain Hub", "api.smith.langchain.com", read)


_EXERCISE = re.compile(r"bug[-_]?to[-_]?user[-_]?story", re.I)  # one course has its students publish this prompt: over 600 copies


def map_langhub(p: Row, category: str) -> Row | None:
    full, about, tags = p.get("full_name"), _text(p.get("description")), p.get("tags") or []
    # The prompts tagged "apify", about 250, promote scrapers and come mostly from one account.
    if not full or p.get("repo_type") != "prompt" or p.get("restricted_mode") or len(about) < 40 or "apify" in tags or _EXERCISE.search(full):
        return None
    if p.get("original_repo_id") or p.get("upstream_repo_id"):
        return None  # a copy of another prompt of the hub
    url = f"https://smith.langchain.com/hub/{full}"
    return _record("langchain-hub", full, str(p.get("repo_handle")).replace("-", " ").replace("_", " "), category, url, website_url=url, summary=about, publisher=p.get("owner"),
                   pricing="free", released_at=_when(p.get("created_at")), attributes={"skill_format": "prompt"}, tags=_tags("prompt", "langchain", *tags))


# ------------------------------------------------------- Claude Code parts --
PARTS: dict[str, tuple[str, str, Row]] = {  # their name -> our category, a word for it, attributes
    "agents": ("coding-agents", "subagent", {"surfaces": ["terminal"]}),
    "commands": ("skills", "slash command", {"skill_format": "prompt", "supported_agents": ["claude-code"]}),
    "skills": ("skills", "agent skill", {"skill_format": "agent-skills", "supported_agents": ["claude-code"]}),
    "mcps": ("mcp-servers", "mcp", {"clients": ["claude-code"]}),
    "hooks": ("plugins", "hook", {"host": ["claude"]}),
    "plugins": ("plugins", "plugin", {"host": ["claude"]}),
}


def slim_claude_parts(data: Any) -> list[Row]:
    """Without the parts that their own security scan rates high or critical."""
    out = []
    for kind, (place, _, _) in PARTS.items():
        for x in _rows(data, kind):
            about = _text(re.split(r"\\n|\n\s*\n|<example>|Examples?:", str(x.get("description") or ""))[0])
            if x.get("path") and x.get("name") and len(about) >= 25 and (x.get("skillspector") or {}).get("severity") not in ("HIGH", "CRITICAL"):
                out.append({**{k: x.get(k) for k in ("path", "category", "downloads", "version", "license", "repo", "author", "keywords")},
                            "name": str(x["name"]).replace("-", " "), "description": about, "kind": kind, "place": place})
    return out


def map_claude_part(x: Row, category: str) -> Row | None:
    _, word, attributes = PARTS[x["kind"]]
    url = f"https://github.com/davila7/claude-code-templates/tree/main/cli-tool/components/{x['kind']}/{x['path']}"
    return _record("claude-templates", f"{x['kind']}/{x['path']}", x["name"], category, url, website_url=_link(x.get("repo")) or url, summary=x["description"],
                   publisher=x.get("author") or None, version=x.get("version") or None, license=_licence(x.get("license")), popularity=int(x.get("downloads") or 0), pricing="free",
                   attributes=attributes, tags=_tags("claude code", word, x.get("category"), *(x.get("keywords") or [])))


# ------------------------------------------------------- ComfyUI, Pinokio --
_UNSAFE = re.compile(r"\b(unsafe|removed|deprecated|obsolete|do not use)\b", re.I)


def slim_comfy_manager(data: Any) -> list[Row]:
    return [{"id": x["reference"], "name": x.get("title"), "description": _plain(str(x.get("description") or "").replace("[a/", "[")), "maker": x.get("author")}
            for x in _rows(data, "custom_nodes") if _repo(x.get("reference")) and not _UNSAFE.search(f"{x.get('title')} {x.get('description')}")]


def map_comfy_manager(x: Row, category: str) -> Row | None:
    repo = _repo(x["id"])
    if not x.get("name") or not repo or len(x["description"]) < 25:
        return None
    return _record("comfyui-manager", repo.removeprefix("https://"), x["name"], category, x["id"], website_url=x["id"], repo_url=repo, summary=x["description"],
                   publisher=x.get("maker") or None, pricing="free", tags=_tags("comfyui", "custom nodes"))


_MAKES = re.compile(r"\b(comfyui|gradio|diffusion|flux|lora|gguf|tts|text[- ]to[- ]\w+|image[- ]to[- ]\w+|voice clon\w+|face[- ]?(swap\w*|fusion)|upscal\w+|whisper|"
                    r"(image|video|music) generat\w+|speech|transcri\w+)\b", re.I)


def _pinokio(words: list[str], category: str) -> Feed:
    """AI apps that Pinokio installs with one click, most used first."""
    async def fetch(client: httpx.AsyncClient, _: str, q: str, page: int) -> Rows:
        data, _resp = await _json(client, "Pinokio", "https://api.pinokio.co/apps", {"sort": "popular", "perPage": 100, "page": page + 1, **({"q": q} if q else {})})
        return [_decent(map_pinokio)(x, category) for x in _rows(data, "items")], page + 1 < int(data.get("totalPages") or 0)
    return _walk("Pinokio", "api.pinokio.co", words, fetch)


def map_pinokio(x: Row, category: str) -> Row | None:
    repo, name, about = _repo(x.get("repoUrl")), str(x.get("title") or ""), _text(_plain(x.get("description")))
    if not x.get("slug") or not repo or not x.get("pinokio") or not x.get("listed") or x.get("status") != "active" or len(about) < 25:
        return None  # without a launcher it is only a repository that somebody pasted
    if not about_ai(name, about) and not _MAKES.search(f"{name} {about}"):
        return None
    url = f"https://pinokio.co/apps/{x['slug']}"
    return _record("pinokio", x["slug"], name, category, url, website_url=url, repo_url=repo, summary=about, publisher=repo.split("/")[3], pricing="free",
                   popularity=int(x.get("checkinsCount") or 0), attributes={"self_hostable": True},
                   tags=_tags("local", "one-click install", *(str(t.get("tag")).lstrip("#") for t in (x.get("tags") or [])[:6] if isinstance(t, dict) and int(t.get("count") or 0) > 1)))


# --------------------------------------------------- training environments --
def _prime(words: list[str], category: str) -> Feed:
    async def fetch(client: httpx.AsyncClient, _: str, q: str, page: int) -> Rows:
        data, _resp = await _json(client, "Environments Hub", "https://api.primeintellect.ai/api/v1/environmentshub/",
                                  {"limit": 100, "offset": page * 100, **({"search": q} if q else {})})
        rows = _rows(data, "data")
        return [_decent(map_prime)(x, category) for x in rows], len(rows) == 100
    return _walk("Environments Hub", "api.primeintellect.ai", words, fetch)


def map_prime(x: Row, category: str) -> Row | None:
    owner, name, about = (x.get("owner") or {}).get("name"), x.get("name"), _text(x.get("description"))
    if not owner or not name or x.get("visibility") != "PUBLIC" or len(about) < 40:
        return None
    url = f"https://app.primeintellect.ai/dashboard/environments/{owner}/{name}"
    return _record("environments-hub", f"{owner}/{name}", name.replace("-", " ").replace("_", " "), category, url, website_url=url, summary=about, publisher=owner,
                   version=x.get("latest_version"), popularity=int(x.get("stars") or 0), released_at=_when(x.get("created_at")), subcategories=["Agent evaluations"],
                   tags=_tags("environment", "reinforcement learning", *(x.get("tags") or [])))


# -------------------------------------------------------------- benchmarks --
def tables(text: str) -> list[Row]:
    """Every ``| [name](link) | description |`` row with the two headings above it, shaped like ``entries``."""
    out, top, under = [], "", ""
    for line in text.splitlines():
        if line.startswith("#"):
            under = line.lstrip("# ").strip().lower()
            top = under if line.startswith("## ") else top
        elif m := re.match(r"\|\s*\[([^\[\]]+)\]\(([^)\s]+)\)\s*\|([^|]*)\|([^|]*)", line):
            out.append({"name": _text(m[1], 150), "url": m[2], "description": _plain(m[3]), "next": _plain(m[4]), "marks": "", "top": top, "under": under})
    return out


def _kind_of_test(text: str) -> str:
    return "Coding benchmarks" if re.search(r"\bcod(e|ing)\b|program", text, re.I) else "Reasoning" if re.search(r"reason|math", text, re.I) else "Model benchmarks"


LMEVAL = "https://github.com/EleutherAI/lm-evaluation-harness/blob/main/lm_eval/tasks/"


def slim_lmeval(text: str) -> list[Row]:
    return [{"id": t["name"], "name": t["name"], "description": t["description"], "url": LMEVAL + t["url"], "languages": t["next"]}
            for t in tables(text) if re.fullmatch(r"[\w./-]+", t["url"])]


def map_lmeval(t: Row, category: str) -> Row | None:
    if len(t["description"]) < 25:
        return None
    spoken = [x.strip() for x in re.split(r"[,/]", t["languages"]) if x.strip()]
    return _record("lm-eval", t["id"], t["name"].replace("_", " "), category, t["url"], website_url=t["url"], docs_url=t["url"], summary=t["description"], pricing="free",
                   subcategories=[_kind_of_test(f"{t['name']} {t['description']}")], tags=_tags("benchmark", "lm-evaluation-harness", *(spoken[:4])))


def slim_helm(text: str) -> list[Row]:
    """The tests themselves, without groups of tests and those that are only planned ("Currently, we ...")."""
    return [{"id": g["name"], "name": g["display_name"], "description": _plain(g.get("description")), "task": (g.get("taxonomy") or {}).get("task"),
             "paper": next(iter(re.findall(r"\]\((https://[^)\s]+)\)", str(g.get("description")))), None)}
            for g in (yaml.safe_load(text) or {}).get("run_groups") or []
            if g.get("name") and g.get("display_name") and not g.get("subgroups") and not str(g.get("description")).startswith("Currently")]


def map_helm(g: Row, category: str) -> Row | None:
    if len(g["description"]) < 25:
        return None
    page = "https://github.com/stanford-crfm/helm/blob/main/src/helm/benchmark/static/schema_classic.yaml"
    task = g["task"] if g.get("task") != "?" else None
    return _record("helm", g["id"], g["name"], category, page, website_url=g.get("paper") or page, docs_url=g.get("paper"), summary=g["description"], pricing="free",
                   subcategories=[_kind_of_test(f"{g['name']} {g['description']}")], tags=_tags("benchmark", "helm", task))


# ------------------------------------------------------------------ models --
BIOIMAGE = {"model": "models", "dataset": "datasets"}


def slim_bioimage(data: Any) -> list[Row]:
    out = []
    for x in _rows(data):
        m = x.get("manifest") or {}
        if x.get("type") in BIOIMAGE and x.get("alias") and m.get("name") and not x.get("staging"):
            out.append({"id": x["alias"], "name": m["name"], "description": _text(m.get("description")), "place": BIOIMAGE[x["type"]], "license": m.get("license"),
                        "maker": ", ".join(a["name"] for a in (m.get("authors") or [])[:3] if a.get("name")), "tags": m.get("tags"),
                        "downloads": x.get("download_count"), "at": x.get("created_at")})
    return out


def map_bioimage(x: Row, category: str) -> Row | None:
    if len(x["description"]) < 25:
        return None
    url = f"https://bioimage.io/#/artifacts/{x['id']}"
    more: Row = {"availability": ["open-weight"], "modalities": ["image"], "tasks": ["vision"]} if category == "models" else {"modalities": ["image"], "access": "open"}
    return _record("bioimage", x["id"], x["name"], category, url, website_url=url, summary=x["description"], publisher=x["maker"][:200] or None, license=_licence(x.get("license")),
                   popularity=int(x.get("downloads") or 0), released_at=_moment(x.get("at")), subcategories=["Domain-specific"], pricing="free", attributes=more,
                   tags=_tags("microscopy", "biology", *(x.get("tags") or [])))


def map_argos(p: Row, category: str) -> Row | None:
    code, one, other = p.get("code"), p.get("from_name"), p.get("to_name")
    if not code or not one or not other or not p.get("links"):
        return None
    page = "https://github.com/argosopentech/argospm-index"
    return _record("argos-translate", code, f"Argos Translate {one} to {other}", category, page, website_url="https://www.argosopentech.com/argospm/index/", publisher="Argos Open Technologies",
                   summary=f"Translation model from {one} to {other} that runs offline on your own computer with Argos Translate.", version=p.get("package_version"), pricing="free",
                   subcategories=["Translation"], install=f"argospm install {code}", tags=_tags("translation", "offline", one, other),
                   attributes={"availability": ["open-weight"], "modalities": ["text"], "tasks": ["translation"]})


def map_kernel(k: Row, category: str) -> Row | None:
    """Fast GPU routines that ``kernels`` loads from Hugging Face. They carry no description, only the hardware they are built for."""
    kid, runs = str(k.get("id") or ""), [str(x) for x in k.get("supportedDriverFamilies") or []]
    if "/" not in kid or k.get("private") or not runs or not int(k.get("downloads") or 0):
        return None
    url = f"https://huggingface.co/kernels/{kid}"
    terms = next((t[8:] for t in k.get("tags") or [] if str(t).startswith("license:")), None)
    return _record("huggingface-kernels", kid, kid.split("/")[1], category, url, website_url=url, publisher=kid.split("/")[0], license=_licence(terms), pricing="free",
                   summary=f"Compute kernel for {', '.join(runs)}, shared on Hugging Face for use with the kernels library.", popularity=int(k.get("likes") or 0),
                   released_at=_when(k.get("createdAt")), subcategories=["Inference optimization"], tags=_tags("kernel", "gpu", *runs))


# ---------------------------------------------------------------- datasets --
def _title(names: list[str]) -> str:
    """What the layers of one dataset are called together, else the first of them."""
    shared = re.sub(r"[\s:(_–-]+$", "", re.sub(r"\w+$", "", os.path.commonprefix(names)) if len(set(names)) > 1 else names[0])
    return shared if len(shared.split()) > 1 or len(shared) >= 8 else names[0]


def slim_gee(data: Any) -> list[Row]:
    """One entry per dataset: the file has one for every layer, up to a thousand for a single dataset."""
    sets: dict[str, list[Row]] = {}
    for x in _rows(data):
        if _link(x.get("docs")) and x.get("title") and "insiders" not in str(x.get("thematic_group")).lower():
            sets.setdefault(x["docs"], []).append(x)
    return [{"id": url.rstrip("/").split("/")[-1], "name": _title([str(x["title"]) for x in rows]), "description": ", ".join(topics), "url": url, "layers": len(rows),
             "group": rows[0].get("thematic_group"), "maker": rows[0].get("provider"), "license": rows[0].get("license") if len({x.get("license") for x in rows}) == 1 else None}
            for url, rows in sets.items() if (topics := list(dict.fromkeys(t.strip() for t in str(rows[0].get("tags") or "").split(",") if t.strip()))[:10])]


def map_gee(x: Row, category: str) -> Row | None:
    layers = f"{x['layers']} layers" if x["layers"] > 1 else "one layer"
    return _record("gee-community", x["id"], x["name"], category, x["url"], website_url=x["url"], docs_url=x["url"], publisher=_text(x.get("maker"), 200) or None,
                   summary=f"Open map data ({layers}) for Google Earth Engine, from its community catalogue. Topics: {x['description']}.", license=written_out(x.get("license")),
                   subcategories=["Domain-specific"], pricing="free", attributes={"access": "open", "modalities": ["geospatial"]}, tags=_tags("earth engine", "maps", x.get("group"), *x["description"].split(", ")))


def slim_earth(data: Any) -> list[Row]:
    return [{"id": x["id"], "name": x["title"], "description": str(x.get("tags") or ""), "url": x.get("asset_url"), "maker": x.get("provider"), "from": x.get("startyear"), "to": x.get("endyear")}
            for x in _rows(data) if x.get("id") and x.get("title") and "deprecated" not in x["title"].lower()]


def map_earth(x: Row, category: str) -> Row | None:
    url, topics = _link(x.get("url")), [t.strip().replace("-", " ") for t in x["description"].split(",") if t.strip()]
    if not url or not topics:
        return None
    years = f", {x['from']} to {x['to']}" if x.get("from") and x.get("to") and x["from"] != x["to"] else f", {x['from']}" if x.get("from") else ""
    return _record("earth-engine", x["id"], x["name"], category, url, website_url=url, docs_url=url, publisher=_text(x.get("maker"), 200) or None, subcategories=["Domain-specific"],
                   summary=f"Satellite and map data in Google Earth Engine{years}. Topics: {', '.join(topics[:10])}.", attributes={"modalities": ["geospatial"]},
                   tags=_tags("earth engine", "maps", *topics))


_DATASET = re.compile(r"^\* \|OK_ICON\| `(?P<name>[^`]+?)(?: - (?P<about>[^`]+?))? <(?P<url>https://[^>\s`]+)>`_")


def slim_public_data(text: str) -> list[Row]:
    """Entries the list's own check found working. It cuts long descriptions with ``[...]``."""
    out, group, before = [], "", ""
    for line in text.splitlines():
        if re.fullmatch(r"-{4,}", line):
            group = before
        elif (m := _DATASET.match(line.strip())) and m["about"]:
            out.append({"id": m["url"], "name": m["name"], "description": _text(m["about"]).replace(" [...]", "…"), "group": group})
        before = line.strip() or before
    return out


def map_public_data(x: Row, category: str) -> Row | None:
    at = httpx.URL(x["id"])
    if len(x["description"]) < 25:
        return None
    return _record("public-datasets", f"{at.host.removeprefix('www.')}{at.path.rstrip('/')}".lower(), x["name"], category, "https://github.com/awesomedata/awesome-public-datasets",
                   website_url=x["id"], summary=x["description"], subcategories=["Domain-specific"], tags=_tags("public data", x["group"]))


# ------------------------------------------------------ plugins, libraries --
DRUPAL_AI = 204588  # their module category "Artificial Intelligence (AI)"


def _drupal(words: list[str], category: str) -> Feed:
    async def fetch(client: httpx.AsyncClient, _: str, q: str, page: int) -> Rows:
        if q:  # its list cannot be searched
            return [], False
        data, _resp = await _json(client, "Drupal", "https://www.drupal.org/api-d7/node.json",
                                  {"type": "project_module", "taxonomy_vocabulary_3": DRUPAL_AI, "limit": 50, "page": page})
        return [_decent(map_drupal)(x, category) for x in _rows(data, "list")], bool(data.get("next"))
    return _walk("Drupal", "www.drupal.org", words, fetch)


def map_drupal(x: Row, category: str) -> Row | None:
    name, body = x.get("field_project_machine_name"), x.get("body") if isinstance(x.get("body"), dict) else {}
    about = _text(body.get("summary")) or _text(body.get("value"))
    if not name or not x.get("title") or x.get("field_project_type") != "full" or len(about) < 25 or not about_ai(x["title"], about):
        return None
    url, used = f"https://www.drupal.org/project/{name}", x.get("project_usage")
    terms = str((x.get("field_project_license") or {}).get("title") if isinstance(x.get("field_project_license"), dict) else "")
    return _record("drupal", name, x["title"], category, url, website_url=url, summary=about, pricing="free", license="gpl-2.0-or-later" if terms == "GNU General Public License, version 2 or later" else None, install=f"composer require drupal/{name}",
                   popularity=sum(int(n) for n in used.values()) if isinstance(used, dict) else 0, released_at=_moment(int(x.get("created") or 0)),
                   attributes={"host": ["other"]}, tags=_tags("drupal", "cms"))


def _jsr(words: list[str], category: str) -> Feed:
    async def fetch(client: httpx.AsyncClient, word: str, q: str, page: int) -> Rows:
        data, _ = await _json(client, "JSR", "https://api.jsr.io/packages", {"query": f"{word} {q}".strip(), "limit": 100, "page": page + 1})
        rows = _rows(data, "items")
        return [_decent(map_jsr)(x, category) for x in rows], (page + 1) * 100 < int(data.get("total") or 0)
    return _walk("JSR", "api.jsr.io", words, fetch)


def map_jsr(p: Row, category: str) -> Row | None:
    full, about, code = f"@{p.get('scope')}/{p.get('name')}", _text(p.get("description")), p.get("githubRepository") or {}
    if not p.get("scope") or not p.get("name") or not p.get("latestVersion") or p.get("isArchived") or len(about) < 25 or not about_ai(p["name"], about):
        return None
    url = f"https://jsr.io/{full}"
    return _record("jsr", full, full, category, url, website_url=url, repo_url=_repo(f"https://github.com/{code['owner']}/{code['name']}") if code.get("owner") and code.get("name") else None,
                   summary=about, publisher=p["scope"], version=p["latestVersion"], pricing="free", released_at=_when(p.get("createdAt")), install=f"npx jsr add {full}",
                   attributes={"registry": ["other"], "languages": ["typescript"]}, tags=_tags("jsr", "typescript"))


# ----------------------------------------------------------- curated lists --
INDEX = "TensorBlock/awesome-mcp-servers"
TOPICS: dict[str, str | None] = {  # their file -> our subcategory
    "ai--llm-integration": "AI models", "art-culture--media": None, "browser-automation--web-scraping": "Browser", "build--deployment-tools": "Developer tools",
    "cloud-platforms--services": "Cloud services", "code-analysis--quality": "Developer tools", "code-execution": "Developer tools", "communication--messaging": "Communication",
    "content-management-systems-cms": None, "data-analysis--business-intelligence": None, "databases": "Databases", "developer-productivity--utilities": "Developer tools",
    "filesystems": "File system", "finance--crypto": None, "frameworks": "Developer tools", "gaming": None, "hardware--iot": None, "healthcare--life-sciences": None,
    "infrastructure": "Cloud services", "it--device-management": None, "knowledge-management--memory": "Productivity", "location--maps": None, "marketing-sales--crm": None,
    "monitoring--observability": "Developer tools", "multimedia-processing": None, "operating-system--command-line": "File system", "project--task-management": "Productivity",
    "real-estate--home-services": None, "science--research": None, "search": "Search", "security": "Security", "social-media--content-platforms": "Communication", "sport": None,
    "travel--transportation": None, "utilities--helpers": None, "version-control": "Developer tools"}


def _listed_mcp(e: Row, category: str) -> Row | None:
    rec = _decent(map_listed_mcp)(e, category)
    return rec and {**rec, "subcategories": ["Community", *([e["shelf"]] if e.get("shelf") else [])], "tags": _tags("mcp", e.get("under"))}


def _mcp_index(words: list[str], category: str) -> Feed:
    """The words are the files of the index, one per topic."""
    async def fetch(client: httpx.AsyncClient, topic: str, q: str, page: int) -> Rows:
        rows = await _all_at_once(client, "TensorBlock MCP Index", f"{RAW}/{INDEX}/main/docs/{topic}.md", entries, FILE_SECONDS, text=True)
        rows, more = _slice([e for e in rows if len(e["description"]) >= 25], q, page)
        return [_listed_mcp({**e, "list": INDEX, "branch": "main", "shelf": TOPICS[topic]}, category) for e in rows], more
    return _walk("TensorBlock MCP Index", "raw.githubusercontent.com", words, fetch)


def slim_best_mcp(text: str) -> list[Row]:
    data = yaml.safe_load(text) or {}
    titles = {c["category"]: str(c.get("title") or "").lower() for c in data.get("categories") or [] if c.get("category")}
    return [{"name": str(p.get("name") or p["github_id"]), "url": f"https://github.com/{p['github_id']}", "description": _text(p.get("description")), "marks": "",
             "under": titles.get(p.get("category")), "list": "tolkonepiu/best-of-mcp-servers", "branch": "main"}
            for p in data.get("projects") or [] if p.get("github_id") and len(p.get("description") or "") >= 25]


OPS = {**dict.fromkeys(("large model serving", "frameworks/servers for serving"), "local-inference"), "frameworks for llm security": "security", "observability": "observability",
       "llmops": "tooling", **dict.fromkeys(("hybrid search", "vector search"), "vector-databases"), "code ai": "coding-agents",
       **dict.fromkeys(("ides and workspaces", "foundation model fine tuning", "frameworks for training", "experiment tracking", "visualization", "model editing", "data management",
                        "data storage", "data tracking", "feature engineering", "data/feature enrichment", "ml platforms", "workflow", "scheduling", "model management", "ml compiler",
                        "profiling", "automl", "optimizations", "federated ml"), "tooling")}
FINANCE = {"agents": "agents", "skills": "skills", "mcp servers": "mcp-servers"}
LISTS: dict[str, tuple[str, Callable[[Row], str | None]]] = {  # repository -> branch, and where its headings belong
    "tensorchord/Awesome-LLMOps": ("main", lambda e: OPS.get(e["under"])),
    "georgezouq/awesome-ai-in-finance": ("main", lambda e: FINANCE.get(e["top"])),
    "rockerBOO/awesome-neovim": ("main", lambda e: "plugins" if e["top"] == "ai" else None),
    "public-apis/public-apis": ("master", lambda e: "integrations" if e["under"] == "machine learning" else None),
}
LISTED = ["tooling", "local-inference", "security", "observability", "vector-databases", "coding-agents", "agents", "skills", "mcp-servers", "plugins", "integrations"]


def _lists(words: list[str], category: str) -> Feed:
    async def fetch(client: httpx.AsyncClient, full: str, q: str, page: int) -> Rows:
        branch, place = LISTS[full]

        def slim(text: str) -> list[Row]:
            return [{**e, "list": full, "branch": branch, "place": where} for e in [*tables(text), *entries(text)] if len(e["description"]) >= 20 and (where := place(e))]
        rows = await _all_at_once(client, "Curated lists", f"{RAW}/{full}/{branch}/README.md", slim, FILE_SECONDS, text=True)
        rows, more = _slice([r for r in rows if category in ("", r["place"])], q, page)
        return [_decent(map_listed_mcp if x["place"] == "mcp-servers" else map_curated)(x, x["place"]) for x in rows], more
    return _walk("Curated lists", "raw.githubusercontent.com", list(LISTS), fetch)


# ------------------------------------------------------------------ wiring --
MAKERS: dict[str, Callable[[list[str], str], Feed]] = {
    "langhub": _langhub, "pinokio": _pinokio, "prime": _prime, "drupal": _drupal, "jsr": _jsr, "mcpindex": _mcp_index, "opslists": _lists,
    "claudeparts": _placed("Claude Code Templates", f"{RAW}/davila7/claude-code-templates/main/docs/components.json", slim_claude_parts, map_claude_part),
    "comfymanager": _published("ComfyUI-Manager", f"{RAW}/ltdrdata/ComfyUI-Manager/main/custom-node-list.json", slim_comfy_manager, map_comfy_manager),
    "lmeval": _yaml_file("LM Evaluation Harness", f"{RAW}/EleutherAI/lm-evaluation-harness/main/lm_eval/tasks/README.md", slim_lmeval, map_lmeval),
    "helmtests": _yaml_file("HELM", f"{RAW}/stanford-crfm/helm/main/src/helm/benchmark/static/schema_classic.yaml", slim_helm, map_helm),
    "bioimage": _placed("BioImage Model Zoo", "https://hypha.aicell.io/bioimage-io/artifacts/bioimage.io/children?limit=1000", slim_bioimage, map_bioimage),
    "argos": _published("Argos Translate", f"{RAW}/argosopentech/argospm-index/main/index.json", _rows, map_argos),
    "kernels": _published("Hugging Face kernels", "https://huggingface.co/api/kernels?limit=1000", _rows, map_kernel),
    "gee": _published("Earth Engine community catalogue", f"{RAW}/samapriya/awesome-gee-community-datasets/master/community_datasets.json", slim_gee, map_gee),
    "earth": _published("Google Earth Engine", f"{RAW}/samapriya/Earth-Engine-Datasets-List/master/gee_catalog.json", slim_earth, map_earth),
    "publicdata": _yaml_file("Awesome Public Datasets", f"{RAW}/awesomedata/awesome-public-datasets/master/README.rst", slim_public_data, map_public_data),
    "mcpbest": _yaml_file("Best of MCP Servers", f"{RAW}/tolkonepiu/best-of-mcp-servers/main/projects.yaml", slim_best_mcp, _listed_mcp),
}
LOOKUPS: dict[str, dict[str, list[str]]] = {
    "skills": {"langhub": [""], "claudeparts": [""]},
    "coding-agents": {"claudeparts": [""]},
    "mcp-servers": {"claudeparts": [""], "mcpindex": list(TOPICS), "mcpbest": [""]},
    "plugins": {"claudeparts": [""], "drupal": [""]},
    "workflows": {"comfymanager": [""]},
    "tools": {"pinokio": [""]},
    "evaluation": {"prime": [""], "lmeval": [""], "helmtests": [""]},
    "models": {"bioimage": [""], "argos": [""]},
    "datasets": {"bioimage": [""], "gee": [""], "earth": [""], "publicdata": [""]},
    "tooling": {"kernels": [""]},
    "sdks": {"jsr": ["llm", "ai", "mcp", "openai", "agent"]},
}
MIXED = {"opslists": LISTED}
for _key, _categories in MIXED.items():
    for _category in _categories:
        LOOKUPS.setdefault(_category, {})[_key] = [""]
# Files of several megabytes, and a hub whose pages take five seconds each: read in the background only.
BACKGROUND = {"claudeparts", "comfymanager", "gee", "langhub", "bioimage"}
