"""More open lists: prompts, workflow templates, curated link lists, app stores, model facts and dataset records.

Each one is a file its project publishes for reading, or a public API that answers without a key. General app stores
hold mostly things that have nothing to do with AI, so ``about_ai`` decides what is kept from them.
Left out because their terms or robots.txt say no: Raycast, fal.ai, NVIDIA NGC, the App Store, Snapcraft,
data.europa.eu and PyPI's JSON pages.
"""

from __future__ import annotations

import csv
import io
import json
import re
from collections.abc import Callable
from typing import Any

import httpx

from app.catalogue.connectors import SourceUnavailable, rate_limit_wait
from app.catalogue.live import Feed, RateLimited, _json, _rows
from app.catalogue.live_registries import (
    FILE_SECONDS, Rows, _all_at_once, _file, _licence, _link, _plain, _record, _repo, _slice, _text, _walk, _when, map_firefox,
)

RAW = "https://raw.githubusercontent.com"
Row = dict[str, Any]

# ------------------------------------------------------------- what to keep --
# "ai" in lower case is a word in several languages and the end of many web addresses, so in running text only "AI" counts.
_SAYS_AI = re.compile(
    r"(?<![.\w])(AI|A\.I\.)(?!\w)|\b(?i:llms?|(chat)?gpt(-?\d\w*)?|copilot|agentic|openai|ollama|anthropic|claude (code|desktop|ai)|"
    r"google gemini|gemini (api|ai|cli)|deepseek|mistral|mcp (servers?|clients?)|model context protocol|machine[- ]learning|"
    r"deep[- ]learning|(deep |convolutional )?neural net(work)?s?|large language models?|language models?|stable diffusion|"
    r"generative|whisper (model|speech|transcri\w+)|artificial intelligence)\b")
_NAMED_AI = re.compile(r"\b(ai|llms?|(chat)?gpt|copilot|agentic|openai|ollama|claude|mcp|codex|deepseek)\b", re.I)
_NOT_AI = re.compile(r"\b(without|no|zero|not|never|free of|instead of) (any |using |an? )?ai\b|\bai[- ](players?|opponents?|enem\w+)|"
                     r"\b(against|versus|vs\.?) (the |an? )?(ai|computer)\b|\bnon-ai\b|\b(chess|sudoku|checkers|gnugo)\b", re.I)
_ADULT = re.compile(r"\b(nsfw|porn\w*|hentai|nud(e|es|ity|ify)|undress\w*|erotic\w*|sex(y|ual|ting)?|xxx|waifus?|(ai )?(girl|boy)friends?|"
                    r"fetish|onlyfans|lewd|uncensored)\b", re.I)


def about_ai(name: Any, text: Any) -> bool:
    """Whether an entry of a general store says that it has to do with AI."""
    name = re.sub(r"[_\-/]+", " ", str(name or ""))
    text = str(text or "")
    if _SAYS_AI.search(f"{name}. {text}"):
        return not _NOT_AI.search(text)
    return bool(_NAMED_AI.search(name)) and not _NOT_AI.search(text)


def _decent(mapper: Callable[[Row, str], Row | None]) -> Callable[[Row, str], Row | None]:
    def checked(x: Row, category: str) -> Row | None:
        rec = mapper(x, category)
        return rec if rec and not _ADULT.search(f"{rec['name']} {rec.get('summary')} {' '.join(rec['tags'])}") else None
    return checked


def _published(source: str, url: str, slim: Callable[[Any], list[Row]], mapper: Callable[[Row, str], Row | None]):
    return _file(source, httpx.URL(url).host, url, slim, _decent(mapper))


def _tags(*values: Any) -> list[str]:
    return list(dict.fromkeys(t for v in values if (t := str(v or "").strip().lower()) and len(t) <= 40))[:12]


# ------------------------------------------------------------------ prompts --
def slim_prompts(data: Any) -> list[Row]:
    """Text prompts and skills. Picture and video prompts mostly describe one single picture."""
    return [{"id": p.get("id"), "slug": p.get("slug"), "name": p.get("title"), "description": _plain(p.get("description")),
             "kind": p.get("type"), "votes": p.get("voteCount"), "at": p.get("createdAt"),
             "author": (p.get("author") or {}).get("username"), "group": (p.get("category") or {}).get("name"),
             "tags": [t.get("name") for t in p.get("tags") or []]}
            for p in _rows(data, "prompts") if p.get("type") in ("TEXT", "STRUCTURED", "SKILL")]


def map_prompt(p: Row, category: str) -> Row | None:
    if not p.get("id") or not p.get("name") or not p.get("description"):
        return None
    url = f"https://prompts.chat/prompts/{p['id']}_{p.get('slug') or ''}".rstrip("_")
    skill = p.get("kind") == "SKILL"
    return _record("prompts-chat", p["id"], p["name"], category, url, website_url=url, summary=_text(p["description"]),
                   publisher=p.get("author"), license="cc0-1.0", pricing="free", popularity=int(p.get("votes") or 0),
                   attributes={"skill_format": "agent-skills" if skill else "prompt"}, released_at=_when(p.get("at")),
                   tags=_tags("agent skill" if skill else "prompt", p.get("group"), *(p.get("tags") or [])))


def map_fabric(p: Row, category: str) -> Row | None:
    name = p.get("patternName")
    if not name or not p.get("description"):
        return None
    url = f"https://github.com/danielmiessler/fabric/tree/main/data/patterns/{name}"
    return _record("fabric", name, name.replace("_", " ").capitalize(), category, url, website_url=url, publisher="Fabric",
                   summary=_text(p["description"]), license="mit", pricing="free", attributes={"skill_format": "prompt"},
                   tags=_tags("fabric", "prompt", *(p.get("tags") or [])))


def map_instruction(x: Row, category: str) -> Row | None:
    path = x.get("path")
    if not path or not x.get("title") or not x.get("description"):
        return None
    url = f"https://github.com/github/awesome-copilot/tree/main/{path}"
    more = ({"attributes": {"skill_format": "prompt", "supported_agents": ["other"]}} if category == "skills"
            else {"attributes": {"host": ["other"]}, "subcategories": ["Agent plugins"], "version": x.get("version")})
    return _record("awesome-copilot", path, x["title"], category, url, website_url=url, summary=_text(x["description"]),
                   publisher="GitHub Awesome Copilot", license="mit", released_at=_when(x.get("lastUpdated")),
                   tags=_tags("github copilot", *(x.get("tags") or [])), **more)


def _slim_copilot(data: Any) -> list[Row]:
    return [{"title": x.get("title") or x.get("name"), **{k: x.get(k) for k in ("name", "description", "path", "version", "tags", "lastUpdated")}}
            for x in _rows(data, "items")]


# ---------------------------------------------------------------- workflows --
def slim_comfy_templates(data: Any) -> list[Row]:
    keep = ("name", "title", "description", "tags", "models", "date", "usage", "openSource", "username")
    out = {}
    for group in _rows(data):
        for t in group.get("templates") or []:
            out.setdefault(t.get("name"), {**{k: t.get(k) for k in keep}, "group": group.get("title")})
    return sorted(out.values(), key=lambda t: -int(t["usage"] or 0))


def map_comfy_template(t: Row, category: str) -> Row | None:
    if not t.get("name") or not t.get("title") or not t.get("description"):
        return None
    url = f"https://github.com/Comfy-Org/workflow_templates/blob/main/templates/{t['name']}.json"
    return _record("comfy-templates", t["name"], t["title"], category, url, website_url=url, summary=_text(t["description"]),
                   publisher=t.get("username"), subcategories=["Content generation"], popularity=int(t.get("usage") or 0),
                   attributes={"platform": ["other"], "import_format": "json"}, released_at=_when(t.get("date")),
                   tags=_tags("comfyui", t.get("group"), *(t.get("tags") or []), *(t.get("models") or [])))


_AI_PIECE = re.compile(r"piece-(ai|openai|claude|google-gemini|google-vertexai|mistral-ai|groq|perplexity-ai|agent)\b")


def slim_piece_templates(data: Any) -> list[Row]:
    keep = ("id", "name", "author", "created", "categories", "pieces")
    return [{**{k: t.get(k) for k in keep}, "description": _plain(t.get("summary") or t.get("description"))}
            for t in _rows(data, "data") if t.get("status") == "PUBLISHED" and (
                _AI_PIECE.search(" ".join(t.get("pieces") or [])) or about_ai(t.get("name"), t.get("summary") or t.get("description")))]


def map_piece_template(t: Row, category: str) -> Row | None:
    if not t.get("id") or not t.get("name") or not t.get("description"):
        return None
    url = f"https://www.activepieces.com/templates/{t['id']}"
    apps = [str(p).removeprefix("@activepieces/piece-").replace("-", " ") for p in t.get("pieces") or []]
    return _record("activepieces-templates", t["id"], t["name"], category, url, website_url=url, summary=_text(t["description"]),
                   publisher=t.get("author"), subcategories=["Business automation"],
                   attributes={"platform": ["other"]}, released_at=_when(t.get("created")),
                   tags=_tags("activepieces", *(t.get("categories") or []), *apps))


def _kestra(words: list[str], category: str) -> Feed:
    async def fetch(client: httpx.AsyncClient, tag: str, q: str, page: int) -> Rows:
        data, _ = await _json(client, "Kestra", "https://api.kestra.io/v1/blueprints/versions/latest",
                              {"tags": tag, "size": 100, "page": page + 1, **({"q": q} if q else {})})
        rows = _rows(data, "results")
        return [map_kestra(x, category) for x in rows], len(rows) == 100
    return _walk("Kestra", "api.kestra.io", words, fetch)


def map_kestra(b: Row, category: str) -> Row | None:
    about = b.get("shortDescription") or b.get("metaDescription")
    if not b.get("id") or not b.get("title") or not about:
        return None
    url = f"https://kestra.io/blueprints/{b['id']}"
    return _record("kestra", b["id"], b["title"], category, url, website_url=url, summary=_text(about), publisher="Kestra",
                   attributes={"platform": ["other"], "import_format": "yaml"},
                   tags=_tags("kestra", *(b.get("tags") or []), *(str(t).replace("-", " ") for t in b.get("subTags") or [])))


def slim_azd(data: Any) -> list[Row]:
    return [{"name": x.get("title"), "description": x.get("description"), "url": x.get("source"), "author": x.get("author"),
             "tags": x.get("tags"), "languages": x.get("languages")}
            for x in _rows(data) if about_ai(x.get("title"), x.get("description"))]


def map_azd(x: Row, category: str) -> Row | None:
    url = _link(x.get("url"))
    if not url or not x.get("name") or not x.get("description"):
        return None
    where = httpx.URL(url)
    return _record("azd-templates", f"{where.host}{where.path}".lower(), x["name"], category, url, website_url=url,
                   repo_url=None if "/blob/" in url or "/tree/" in url else _repo(url), summary=_text(x["description"]),
                   publisher=x.get("author"), attributes={"platform": ["other"], "deployment": ["cloud"]},
                   tags=_tags("azure", "app template", *(t for t in x.get("tags") or [] if t not in ("msft", "community", "new", "popular"))))


# ------------------------------------------------------------- integrations --
def map_composio(t: Row, category: str) -> Row | None:
    tools, triggers = int(t.get("toolCount") or 0), int(t.get("triggerCount") or 0)
    if not t.get("slug") or not t.get("name") or not tools:
        return None
    url = f"https://composio.dev/toolkits/{t['slug']}"
    counts = [f"{n} {what if n != 1 else what[:-1]}" for n, what in ((tools, "actions"), (triggers, "triggers")) if n]
    return _record("composio", t["slug"], f"{_text(t['name'], 150)} for agents", category, url, website_url=url, publisher="Composio",
                   summary=f"Connects AI agents to {_text(t['name'], 150)} through Composio with {' and '.join(counts)}.",
                   subcategories=["API integration"], tags=_tags("composio", t.get("category")))


def slim_node_red(data: Any) -> list[Row]:
    return [{"id": m["id"], "name": m["id"], **{k: m.get(k) for k in ("description", "version", "keywords", "url", "downloads")}}
            for m in _rows(data, "modules") if m.get("id") and m.get("description") and about_ai(m["id"], m["description"])]


def map_node_red(m: Row, category: str) -> Row | None:
    url = _link(m.get("url"))
    if not m.get("id") or not url or not m.get("description"):
        return None
    return _record("node-red", m["id"], m["id"], category, url, website_url=url, summary=_text(m["description"]),
                   publisher=m["id"].split("/")[0].lstrip("@") if m["id"].startswith("@") else None,
                   subcategories=["Automation"], package={"npm": m["id"]}, install=f"npm install {m['id']}", version=m.get("version"),
                   popularity=int((m.get("downloads") or {}).get("week") or 0), tags=_tags("node-red", *(m.get("keywords") or [])))


def map_goose(x: Row, category: str) -> Row | None:
    link = _link(x.get("link"))
    if not x.get("id") or not x.get("name") or not link or not x.get("description"):
        return None
    deep = link.count("/") > 4
    return _record("goose", x["id"], x["name"], category, link, website_url=link, repo_url=None if deep else _repo(link),
                   summary=_text(x["description"]), install=x.get("command") or None, tags=["goose"])


# ------------------------------------------------------------------ plugins --
def map_cursor_plugin(p: Row, category: str) -> Row | None:
    path = p.get("source")
    if not p.get("name") or not isinstance(path, str) or not p.get("description"):
        return None
    url = f"https://github.com/cursor/plugins/tree/main/{path.removeprefix('./')}"
    return _record("cursor-plugins", p["name"], p["name"], category, url, website_url=url, summary=_text(p["description"]),
                   subcategories=["Agent plugins"], attributes={"host": ["other"]}, tags=["cursor"])


def slim_sd(data: Any) -> list[Row]:
    hidden = {"ads", "localization", "extras"}
    return sorted((x for x in _rows(data, "extensions") if not hidden & set(x.get("tags") or [])), key=lambda x: -int(x.get("stars") or 0))


def map_sd(x: Row, category: str) -> Row | None:
    repo = _repo(x.get("url"))
    if not repo or not x.get("name") or not x.get("description"):
        return None
    return _record("sd-webui", repo.removeprefix("https://"), f"{x['name']} for Stable Diffusion web UI", category, repo, repo_url=repo,
                   summary=_text(x["description"]), publisher=repo.split("/")[3], subcategories=["AI app plugins"],
                   attributes={"host": ["other"]}, popularity=int(x.get("stars") or 0), released_at=_when(x.get("added")),
                   tags=_tags("stable diffusion", "image generation", *(x.get("tags") or [])))


def slim_joplin(data: Row) -> list[Row]:
    return [p for p in data.values() if isinstance(p, dict) and not p.get("_obsolete") and about_ai(p.get("name"), p.get("description"))]


def map_joplin(p: Row, category: str) -> Row | None:
    if not p.get("id") or not p.get("name") or not p.get("description"):
        return None
    url = f"https://joplinapp.org/plugins/plugin/{p['id']}/"
    return _record("joplin", p["id"], f"{p['name']} for Joplin", category, url, website_url=url, repo_url=_repo(p.get("repository_url")),
                   summary=_text(p["description"]), publisher=re.sub(r"\s*<.*", "", str(p.get("author") or "")) or None,
                   version=p.get("version"), subcategories=["AI app plugins"], attributes={"host": ["other"]},
                   tags=_tags("joplin", *(p.get("categories") or [])))


def slim_logseq(data: Any) -> list[Row]:
    return [{**p, "name": p.get("title") or p.get("name")} for p in _rows(data, "packages")
            if about_ai(p.get("title") or p.get("name"), p.get("description"))]


def map_logseq(p: Row, category: str) -> Row | None:
    repo = _repo(f"https://github.com/{p['repo']}") if p.get("repo") else None
    if not p.get("id") or not p.get("name") or not repo or not p.get("description"):
        return None
    return _record("logseq", p["id"], f"{p['name']} for Logseq", category, repo, repo_url=repo, summary=_text(p["description"]),
                   publisher=p.get("author"), subcategories=["AI app plugins"], attributes={"host": ["other"]}, tags=["logseq"])


def slim_melpa(data: Row) -> list[Row]:
    return [{"name": k, "description": p.get("desc"), "url": (p.get("props") or {}).get("url"),
             "keywords": (p.get("props") or {}).get("keywords")} for k, p in data.items() if about_ai(k, p.get("desc"))]


def map_melpa(p: Row, category: str) -> Row | None:
    if not p.get("name") or not p.get("description"):
        return None
    url = f"https://melpa.org/#/{p['name']}"
    repo = _repo(p.get("url"))
    return _record("melpa", p["name"], f"{p['name']} for Emacs", category, url, website_url=url, repo_url=repo, package={"melpa": p["name"]},
                   summary=_text(p["description"]), publisher=repo.split("/")[3] if repo else None, pricing="free",
                   subcategories=["IDE plugins"], attributes={"host": ["other"]}, tags=_tags("emacs", *(p.get("keywords") or [])))


def slim_napari(data: Any) -> list[Row]:
    keep = ("name", "display_name", "version", "license", "author", "home_page")
    return [{**{k: p.get(k) for k in keep}, "description": p.get("summary")} for p in _rows(data)
            if about_ai(p.get("display_name"), p.get("summary"))]


def map_napari(p: Row, category: str) -> Row | None:
    if not p.get("name") or not p.get("description"):
        return None
    url, terms = f"https://napari-hub.org/plugins/{p['name']}.html", str(p.get("license") or "")
    return _record("napari", p["name"], f"{p.get('display_name') or p['name']} for napari", category, url, website_url=url,
                   repo_url=_repo(p.get("home_page")), summary=_text(p["description"]), publisher=_text(p.get("author"), 100) or None,
                   version=p.get("version"), package={"pypi": p["name"]}, install=f"pip install {p['name']}", pricing="free",
                   license=_licence(terms) if re.fullmatch(r"[\w.+ -]{2,30}", terms) else None,
                   subcategories=["AI app plugins"], attributes={"host": ["other"]}, tags=["napari", "image analysis"])


def _thunderbird(words: list[str], category: str) -> Feed:
    async def fetch(client: httpx.AsyncClient, word: str, q: str, page: int) -> Rows:
        data, _ = await _json(client, "Thunderbird Add-ons", "https://addons.thunderbird.net/api/v4/addons/search/", {
            "q": f"{word} {q}".strip()[:100], "type": "extension", "page_size": 25, "page": page + 1})
        return [_decent(map_thunderbird)(x, category) for x in _rows(data, "results")], bool(data.get("next"))
    return _walk("Thunderbird Add-ons", "addons.thunderbird.net", words, fetch)


def map_thunderbird(a: Row, category: str) -> Row | None:
    """The mail program's store runs the same software as Firefox's."""
    rec = map_firefox({**a, "categories": []}, category)
    return rec and {**rec, **{k: v for k, v in _record("thunderbird", a["slug"], rec["name"], category, rec["source_url"]).items()
                              if k in ("slug", "source", "source_id")},
                    "subcategories": ["AI app plugins"], "attributes": {"host": ["other"]}, "tags": ["thunderbird", "email"]}


def _gnome(words: list[str], category: str) -> Feed:
    async def fetch(client: httpx.AsyncClient, word: str, q: str, page: int) -> Rows:
        data, _ = await _json(client, "GNOME Extensions", "https://extensions.gnome.org/extension-query/", {
            "search": f"{word} {q}".strip(), "page": page + 1})
        return [_decent(map_gnome)(x, category) for x in _rows(data, "extensions")], page + 1 < int(data.get("numpages") or 0)
    return _walk("GNOME Extensions", "extensions.gnome.org", words, fetch)


def map_gnome(x: Row, category: str) -> Row | None:
    path = str(x.get("link") or "")
    if not x.get("uuid") or not x.get("name") or not path.startswith("/extension/") or not about_ai(x["name"], x.get("description")):
        return None
    url = f"https://extensions.gnome.org{path}"
    return _record("gnome-extensions", x["uuid"], f"{x['name']} for GNOME", category, url, website_url=url, repo_url=_repo(x.get("url")),
                   summary=_text(x.get("description")), publisher=x.get("creator"), popularity=int(x.get("downloads") or 0), pricing="free",
                   subcategories=["AI app plugins"], attributes={"host": ["other"]}, tags=["gnome", "linux"])


# --------------------------------------------------- apps for people to install --
BREW = "https://formulae.brew.sh"


def slim_brew(text: str) -> list[Row]:
    """The file has one package per line, so the 30 MB are never turned into objects at once."""
    out = []
    for line in text.splitlines():
        line = line.strip().rstrip(",")
        if not line.startswith("{") or not (_NAMED_AI.search(line) or _SAYS_AI.search(line)):
            continue
        p = json.loads(line)
        cask, key = "token" in p, p.get("token") or p.get("name")
        title = next(iter(p.get("name") or []), key) if cask else key
        if not p.get("deprecated") and not p.get("disabled") and about_ai(title, p.get("desc")):
            out.append({"id": key, "cask": cask, "name": title, "description": p.get("desc"), "home": p.get("homepage"), "license": p.get("license"),
                        "version": str(p.get("version")).split(",")[0] if cask else (p.get("versions") or {}).get("stable")})
    return out


def _brew(kinds: list[str], category: str) -> Feed:
    async def fetch(client: httpx.AsyncClient, kind: str, q: str, page: int) -> Rows:
        rows = await _all_at_once(client, "Homebrew", f"{BREW}/api/{kind}.json", slim_brew, FILE_SECONDS, text=True)
        if rows and "installs" not in rows[0]:
            stats = "cask-install" if kind == "cask" else "install-on-request"
            data, _ = await _json(client, "Homebrew", f"{BREW}/api/analytics/{stats}/365d.json", None)
            wanted = {r["id"] for r in rows}
            counts = {x[kind]: int(str(x["count"]).replace(",", "")) for x in _rows(data, "items") if x.get(kind) in wanted}
            for r in rows:
                r["installs"] = counts.get(r["id"], 0)
            rows.sort(key=lambda r: -r["installs"])
        found, more = _slice(rows, q, page)
        return [_decent(map_brew)(x, category) for x in found], more
    return _walk("Homebrew", "formulae.brew.sh", kinds, fetch)


def map_brew(p: Row, category: str) -> Row | None:
    if not p.get("id") or not p.get("description"):
        return None
    kind, home = "cask" if p.get("cask") else "formula", p.get("home")
    url, repo = f"{BREW}/{kind}/{p['id']}", _repo(home)
    rec = _record("homebrew", f"{kind}/{p['id']}", p.get("name") or p["id"], category, url, website_url=_link(home) or url, repo_url=repo,
                  summary=_text(p["description"]), package={"brew": p["id"]}, version=p.get("version"), license=_licence(p.get("license")),
                  install=f"brew install {'--cask ' if p.get('cask') else ''}{p['id']}", popularity=int(p.get("installs") or 0),
                  tags=["homebrew", "macos", "desktop app" if p.get("cask") else "command line"])
    if category == "tools" and re.search(r"\bmcp[ -]server\b", f"{rec['name']} {rec['summary']}", re.I):
        rec["categories"] = [category, "mcp-servers"]
    return rec


def _flathub(words: list[str], category: str) -> Feed:
    async def fetch(client: httpx.AsyncClient, word: str, q: str, page: int) -> Rows:
        try:
            resp = await client.post("https://flathub.org/api/v2/search", json={
                "query": f"{word} {q}".strip(), "filters": [], "page": page + 1, "hits_per_page": 100})
            if (wait := rate_limit_wait(resp)) is not None:
                raise RateLimited("Flathub", wait)
            rows = _rows(resp.raise_for_status().json(), "hits")
        except (httpx.HTTPError, ValueError) as exc:
            raise SourceUnavailable(f"Flathub: {exc.__class__.__name__}") from exc
        return [_decent(map_flathub)(x, category) for x in rows], len(rows) == 100 and page < 5
    return _walk("Flathub", "flathub.org", words, fetch)


def map_flathub(a: Row, category: str) -> Row | None:
    aid, about = a.get("app_id"), _text(a.get("description"))
    # Browsers, office suites and games mention AI somewhere too, so what the app says about itself first has to.
    if not aid or not a.get("name") or a.get("main_categories") == "game" or not about_ai(a["name"], f"{a.get('summary')}. {about[:200]}"):
        return None
    url = f"https://flathub.org/apps/{aid}"
    return _record("flathub", aid, a["name"], category, url, website_url=url, summary=_text(a.get("summary")), description=about or None,
                   publisher=a.get("developer_name"), license=_licence(a.get("project_license")), package={"flatpak": aid},
                   install=f"flatpak install flathub {aid}", popularity=int(a.get("installs_last_month") or 0),
                   released_at=None, tags=_tags("linux", "desktop app", *(a.get("keywords") or [])))


def slim_appimage(data: Any) -> list[Row]:
    return [{**{k: x.get(k) for k in ("name", "license", "authors", "links", "categories")}, "description": _text(x.get("description"))}
            for x in _rows(data, "items") if "Game" not in (x.get("categories") or []) and about_ai(x.get("name"), _text(x.get("description")))]


def map_appimage(x: Row, category: str) -> Row | None:
    if not x.get("name") or not x.get("description"):
        return None
    url = f"https://appimage.github.io/{x['name']}/"
    github = next((str(k.get("url")) for k in x.get("links") or [] if str(k.get("type")).lower() == "github"), None)
    return _record("appimage", x["name"], re.sub(r"[_-]+", " ", x["name"]), category, url, website_url=url, summary=x["description"],
                   repo_url=_repo(f"https://github.com/{github}") if github else None, license=_licence(x.get("license")),
                   publisher=next((a.get("name") for a in x.get("authors") or [] if a.get("name")), None),
                   tags=_tags("linux", "desktop app", *(x.get("categories") or [])))


def _fdroid(words: list[str], category: str) -> Feed:
    async def fetch(client: httpx.AsyncClient, word: str, q: str, page: int) -> Rows:
        data, _ = await _json(client, "F-Droid", "https://search.f-droid.org/api/search_apps", {"q": f"{word} {q}".strip()})
        return [_decent(map_fdroid)(x, category) for x in _rows(data, "apps")], False  # it gives the best matches only
    return _walk("F-Droid", "search.f-droid.org", words, fetch)


def map_fdroid(a: Row, category: str) -> Row | None:
    url = _link(a.get("url"))
    if not url or not a.get("name") or not about_ai(a["name"], a.get("summary")):
        return None
    return _record("f-droid", url.rstrip("/").split("/")[-1], a["name"], category, url, website_url=url, summary=_text(a.get("summary")),
                   pricing="free", tags=["android", "open source"])


def slim_coolify(data: Row) -> list[Row]:
    return [{"id": k, "name": k.replace("-", " "), "description": p.get("slogan"), "docs": p.get("documentation"), "tags": p.get("tags")}
            for k, p in data.items() if isinstance(p, dict) and (p.get("category") == "ai" or about_ai(k, p.get("slogan")))]


def map_coolify(x: Row, category: str) -> Row | None:
    if not x.get("id") or not x.get("description"):
        return None
    docs = re.sub(r"[?&]utm_source=[^&]*", "", str(x.get("docs") or ""))
    url = "https://github.com/coollabsio/coolify/blob/main/templates/service-templates.json"
    return _record("coolify", x["id"], x["name"][:1].upper() + x["name"][1:], category, url, website_url=_link(docs), repo_url=_repo(docs),
                   docs_url=_link(docs), summary=_text(x["description"]), attributes={"self_hostable": True},
                   tags=_tags("self-hosted", *(x.get("tags") or [])))


def slim_truenas(data: Row) -> list[Row]:
    keep = ("name", "title", "description", "home", "latest_app_version", "tags", "categories")
    return [{**{k: a.get(k) for k in keep}, "id": f"{key}_{train}"} for train, apps in data.items() if isinstance(apps, dict)
            for key, a in apps.items() if "ai" in (a.get("categories") or []) or about_ai(a.get("title"), a.get("description"))]


def map_truenas(a: Row, category: str) -> Row | None:
    if not a.get("id") or not a.get("title") or not a.get("description"):
        return None
    url, home = f"https://apps.truenas.com/catalog/{a['id']}/", _link(a.get("home"))
    return _record("truenas", a["id"], a["title"], category, url, website_url=home or url, repo_url=_repo(home), summary=_text(a["description"]),
                   version=a.get("latest_app_version"), attributes={"self_hostable": True}, tags=_tags("self-hosted", "truenas", *(a.get("tags") or [])))


# ------------------------------------------------------------ science tools --
def _biotools(words: list[str], category: str) -> Feed:
    async def fetch(client: httpx.AsyncClient, topic: str, q: str, page: int) -> Rows:
        data, _ = await _json(client, "bio.tools", "https://bio.tools/api/t", {
            "format": "json", "topic": f'"{topic}"', "per_page": 100, "page": page + 1, **({"q": q} if q else {})})
        return [map_biotool(x, category) for x in _rows(data, "list")], bool(data.get("next"))
    return _walk("bio.tools", "bio.tools", words, fetch)


def map_biotool(t: Row, category: str) -> Row | None:
    tid = t.get("biotoolsID")
    if not tid or not t.get("name") or not t.get("description"):
        return None
    url, home, terms = f"https://bio.tools/{tid}", _link(t.get("homepage")), t.get("license")
    price = {"Free of charge": "free", "Commercial": "paid"}.get(str(t.get("cost")), "unknown")
    return _record("bio-tools", tid, t["name"], category, url, website_url=home or url, repo_url=_repo(home), summary=_text(t["description"]),
                   license=_licence(terms) if terms not in ("Other", "Proprietary", "Not licensed") else None, pricing=price,
                   tags=_tags("science", *((x or {}).get("term") for x in t.get("topic") or []), *(t.get("toolType") or [])),
                   released_at=_when(t.get("additionDate")))


# --------------------------------------------------------- facts from Epoch AI --
EPOCH_OPEN = {"API access": ["hosted"], "Hosted access (no API)": ["hosted"], "Open weights (unrestricted)": ["open-weight"],
              "Open weights (restricted use)": ["open-weight"], "Open weights (non-commercial)": ["open-weight"]}
EPOCH_MODES = {"Language": "text", "Vision": "image", "Image generation": "image", "Video": "video", "Speech": "speech", "Audio": "audio",
               "Multimodal": "multimodal", "3D modeling": "3d"}


def _number(value: Any) -> float:
    try:
        return max(0.0, float(value or 0))
    except ValueError:
        return 0.0


def slim_epoch_models(text: str) -> list[Row]:
    rows = [{"name": m.get("Model"), "maker": m.get("Organization"), "domains": m.get("Domain"), "description": m.get("Task"),
             "link": (m.get("Link") or "").split(), "at": m.get("Publication date"), "size": m.get("Parameters"),
             "citations": m.get("Citations"), "access": m.get("Model accessibility")}
            for m in csv.DictReader(io.StringIO(text)) if m.get("Model accessibility") in EPOCH_OPEN]
    return sorted(rows, key=lambda m: m["at"] or "", reverse=True)


def map_epoch_model(m: Row, category: str) -> Row | None:
    """Models that someone can use. Unreleased ones and those without a stated access are left out."""
    name, link = m.get("name"), next((u for u in m.get("link") or [] if _link(u)), None)
    if not name or not link or m.get("access") not in EPOCH_OPEN:
        return None
    domains = [d.strip() for d in str(m.get("domains") or "").split(",") if d.strip()]
    tasks = [t.strip() for t in str(m.get("description") or "").split(",") if t.strip()]
    makers = [o.strip() for o in str(m.get("maker") or "").split(",") if o.strip()]
    size, where = _number(m.get("size")), httpx.URL(link)
    parts = where.path.strip("/").split("/")
    on_hub = where.host == "huggingface.co" and len(parts) == 2 and parts[0] not in ("papers", "blog", "spaces", "datasets", "collections")
    attrs = {"availability": EPOCH_OPEN[m["access"]], "modalities": list(dict.fromkeys(EPOCH_MODES[d] for d in domains if d in EPOCH_MODES)),
             **({"parameters_b": round(size / 1e9, 3 if size < 1e9 else 1)} if size else {}), **({"hf_id": "/".join(parts)} if on_hub else {})}
    what = f"{domains[0]} model" if domains else "Model"
    return _record("epoch-ai", name, name, category, "https://epoch.ai/data/ai-models", website_url=link, publisher=", ".join(makers[:3]) or None,
                   summary=_text(f"{what}{' by ' + ', '.join(makers[:3]) if makers else ''}{' for ' + ', '.join(tasks[:4]).lower() if tasks else ''}. "
                                 f"{m['access']}."),
                   subcategories=[], attributes=attrs, popularity=int(_number(m.get("citations"))), released_at=_when(m.get("at")),
                   tags=_tags(*domains, *tasks))


def slim_epoch_chips(text: str) -> list[Row]:
    return [{"name": h.get("Hardware name"), "maker": h.get("Manufacturer"), "type": h.get("Type"), "at": h.get("Release date"),
             "memory": h.get("Memory (bytes)"), "watts": h.get("TDP (W)"), "link": (h.get("Link to datasheet") or "").split(),
             "description": f"{h.get('Manufacturer')} {h.get('Type')}"} for h in csv.DictReader(io.StringIO(text))]


def map_epoch_chip(h: Row, category: str) -> Row | None:
    if not h.get("name") or not h.get("maker"):
        return None
    page, sheet = "https://epoch.ai/data/machine-learning-hardware", next((u for u in h.get("link") or [] if _link(u)), None)
    memory, watts = _number(h.get("memory")), _number(h.get("watts"))
    facts = [f"{memory / 1e9:.0f} GB of memory" if memory else "", f"{watts:.0f} W" if watts else ""]
    return _record("epoch-hardware", h["name"], h["name"], category, page, website_url=sheet or page, docs_url=sheet, publisher=h["maker"],
                   summary=f"{h.get('type') or 'Accelerator'} by {h['maker']} for machine learning"
                           + (f" with {' and '.join(f for f in facts if f)}." if any(facts) else "."),
                   subcategories=["Accelerators"], released_at=_when(h.get("at")), tags=_tags(h.get("type"), h["maker"], "hardware"))


def _csv(source: str, url: str, slim: Callable[[str], list[Row]], mapper: Callable[[Row, str], Row | None]):
    def make(words: list[str], category: str) -> Feed:
        async def fetch(client: httpx.AsyncClient, _: str, q: str, page: int) -> Rows:
            rows, more = _slice(await _all_at_once(client, source, url, slim, FILE_SECONDS, text=True), q, page)
            return [mapper(x, category) for x in rows], more
        return _walk(source, httpx.URL(url).host, words, fetch)
    return make


# ----------------------------------------------------------------- datasets --
# Repositories where researchers deposit data. Zenodo is read directly and Harvard Dataverse is left alone.
_SUBJECTS = '("machine learning" OR "deep learning" OR "computer vision" OR "natural language processing")'
DATACITE = ("client.id:(cern.zenodo OR bl.mendeley OR ieee.dataport OR cnic.sciencedb OR dryad.dryad OR figshare.ars OR delft.data4tu) AND "
            "titles.title:(dataset OR corpus OR benchmark) AND (titles.title:(\"machine learning\" OR \"deep learning\" OR \"computer vision\" OR "
            "\"natural language processing\" OR \"object detection\" OR \"language model\" OR \"image classification\" OR \"speech recognition\") "
            f"OR subjects.subject:{_SUBJECTS})")
# Figures and tables of a paper are deposited as "datasets" too.
_SUPPLEMENT = re.compile(r"^(additional file|supplementa|supporting|data sheet|table|figure|fig\.|image|s\d+ )|\b(systematic|literature) review\b", re.I)


def _datacite(words: list[str], category: str) -> Feed:
    async def fetch(client: httpx.AsyncClient, _: str, q: str, page: int) -> Rows:
        data, _resp = await _json(client, "DataCite", "https://api.datacite.org/dois", {
            "query": DATACITE, "resource-type-id": "dataset", "sort": "-created", "page[size]": 100, "page[number]": page + 1,
            "fields[dois]": "doi,titles,publisher,creators,subjects,rightsList,descriptions,citationCount,created"})
        rows = _rows(data, "data")
        return [map_datacite(x, category) for x in rows], page + 1 < min(100, int((data.get("meta") or {}).get("totalPages") or 0))  # it stops at 10,000
    return _walk("DataCite", "api.datacite.org", words, fetch)


def map_datacite(x: Row, category: str) -> Row | None:
    a = x.get("attributes") or {}
    title = _text(next((t.get("title") for t in a.get("titles") or [] if t.get("title")), ""), 200)
    about = _text(next((d.get("description") for d in a.get("descriptions") or [] if d.get("description")), ""))
    if not a.get("doi") or not title or len(about) < 40 or _SUPPLEMENT.search(title):
        return None
    doi = str(a["doi"]).lower()
    work = re.sub(r"\.v\d+$", "", doi) if "figshare" in doi else re.sub(r"\.\d+$", "", doi) if doi.startswith("10.17632/") else doi  # one listing for all versions
    lic = next((r.get("rightsIdentifier") for r in a.get("rightsList") or [] if r.get("rightsIdentifier")), None)
    people = [c["name"] for c in a.get("creators") or [] if isinstance(c, dict) and c.get("name")]
    url = f"https://doi.org/{doi}"
    return _record("datacite", work, title, category, url, website_url=url, summary=about, license=_licence(lic),
                   publisher="; ".join(people[:3])[:200] or None, popularity=int(a.get("citationCount") or 0), released_at=_when(a.get("created")),
                   tags=_tags(a.get("publisher"), *(s.get("subject") for s in a.get("subjects") or [])))


def slim_physionet(data: Any) -> list[Row]:
    keep = ("slug", "topics", "access_policy", "publish_date", "source_url")
    return [{**{k: p.get(k) for k in keep}, "name": p.get("title"), "license": (p.get("license") or {}).get("name"),
             "description": _text(p.get("abstract"))}
            for p in _rows(data) if p.get("is_latest_version") and p.get("resource_type") in ("Database", "Challenge")
            and about_ai(p.get("title"), f"{_text(p.get('abstract'), 5000)} {' '.join(p.get('topics') or [])}")]


def map_physionet(p: Row, category: str) -> Row | None:
    if not p.get("slug") or not p.get("name") or not p.get("description"):
        return None
    url = f"https://physionet.org/content/{p['slug']}/"
    return _record("physionet", p["slug"], p["name"], category, url, website_url=url, summary=p["description"], publisher="PhysioNet",
                   subcategories=["Domain-specific"], attributes={"access": "open" if p.get("access_policy") == "Open" else "gated"},
                   license=_licence(p.get("license")), released_at=_when(p.get("publish_date")), tags=_tags("health", *(p.get("topics") or [])))


# ------------------------------------------------- lists that people maintain --
# Heading in the list -> our category. Headings that are not named here (news, courses, papers) are left out.
SHELVES: dict[str, str] = {
    **dict.fromkeys(("chatbots", "search engines", "local search engines", "writing assistants", "productivity", "meeting assistants",
                     "academia", "customer support", "other text generators", "services", "graphic design", "video", "avatars", "animation",
                     "music", "ai music generators", "audio", "marketing ai tools", "phone calls", "playgrounds", "database & sql",
                     "snippet & utility tools", "desktop & mobile applications", "documentation generation", "standalone apps & tools"), "tools"),
    **dict.fromkeys(("coding assistants", "code", "ai-native ides", "terminal agents", "cli utilities", "coding agents", "codebase intelligence",
                     "pr & code review bots", "ci/cd & testing automation", "git & commit helpers"), "coding-agents"),
    **dict.fromkeys(("autonomous agents", "custom assistants", "agents", "starter ai agents", "always-on agents", "multi-agent teams",
                     "voice ai agents", "autonomous game-playing agents", "mcp ai agents"), "agents"),
    **dict.fromkeys(("text-to-speech", "speech-to-text", "speech", "ai voice cloning"), "voice"),
    **dict.fromkeys(("chatgpt extensions", "ide extensions", "coding agent plugins"), "plugins"),
    **dict.fromkeys(("app builders", "low-code"), "low-code"),
    "ui generators": "ui", "generative ui and agentic frontends": "ui", "custom interfaces": "ui", "local llm deployment": "local-inference",
    "multi-agent orchestration": "orchestration", "sandboxing & isolation": "harness", "configuration & context management": "harness",
    "usage analytics & cost tracking": "observability", "rag": "rag", "agent skills": "skills",
}
MCP_SHELVES = {"browser automation": "Browser", "cloud platforms": "Cloud services", "communication": "Communication", "databases": "Databases",
               "developer tools": "Developer tools", "file systems": "File system", "search & data extraction": "Search", "security": "Security",
               "workplace & productivity": "Productivity"}
MCP_LANGUAGES = {"🐍": "python", "📇": "typescript", "🏎": "go", "🦀": "rust", "☕": "java"}
_ENTRY = re.compile(r"^\s*[-*]\s+\**\[([^\[\]]+)\]\(([^)\s]+)\)\**(.*)$")
_BADGE = re.compile(r"\[?!\[[^\]]*\]\([^)]*\)(\]\([^)]*\))?")
_EMOJI = re.compile(r"[\U0001F000-\U0001FAFF\u2300-\u23FF\u2600-\u27BF\u2B00-\u2BFF\uFE0F\u200D\u20E3]")


def _heading(line: str) -> str:
    text = _EMOJI.sub("", re.sub(r"<[^>]+>|\]\([^)]*\)|[\[*]", "", line.lstrip("# ")))
    return re.sub(r"\s*\(.*\)$|^\d+\.\s*", "", " ".join(text.split())).lower()


def entries(text: str) -> list[Row]:
    """Every ``- [name](link) description`` of a list with the two headings above it."""
    out, top, under = [], "", ""
    for line in text.splitlines():
        if line.startswith("#"):
            if line.startswith("## "):
                top = under = _heading(line)
            else:
                under = _heading(line)
        elif m := _ENTRY.match(line):
            rest = _BADGE.sub("", m[3])
            marks, sep, about = rest.partition(" - ")
            if not sep or len(marks) > 60:
                marks, about = "", re.sub(r"^\s*[:—–-]+\s*", "", rest)
            about = _text(re.sub(r"(\s#[\w-]+)+\s*$", "", _plain(about)))
            out.append({"name": _text(_EMOJI.sub("", m[1]).replace("*", ""), 150), "url": m[2], "description": about, "marks": marks, "top": top, "under": under})
    return out


def _curated(title: str, files: dict[str, str], place: Callable[[Row], str | None], mapper: Callable[[Row, str], Row | None]):
    """``files``: repository -> branch. The words of the feed are the repositories, read one after the other."""
    def make(words: list[str], category: str) -> Feed:
        async def fetch(client: httpx.AsyncClient, full: str, q: str, page: int) -> Rows:
            def slim(text: str) -> list[Row]:
                return [{**e, "list": full, "branch": files[full], "place": where} for e in entries(text)
                        if e["description"] and (where := place({**e, "list": full}))]
            rows = await _all_at_once(client, title, f"{RAW}/{full}/{files[full]}/README.md", slim, FILE_SECONDS, text=True)
            rows, more = _slice([r for r in rows if category in ("", r["place"])], q, page)
            return [_decent(mapper)(x, x["place"]) for x in rows], more
        return _walk(title, "raw.githubusercontent.com", list(files), fetch)
    return make


def _target(e: Row) -> str | None:
    """The full address of an entry; lists also link to folders of their own repository."""
    url = str(e.get("url") or "")
    if url.startswith("#") or re.match(r"(?!https?:)[a-z]+:", url):
        return None
    return _link(url if url.startswith("http") else f"https://github.com/{e.get('list')}/tree/{e.get('branch')}/{url.lstrip('./')}")


def _whole_repo(url: str) -> str | None:
    """The repository when the link means all of it, not a folder inside: those are listings of their own."""
    return _repo(url) if re.fullmatch(r"https://(www\.)?(github|gitlab)\.com/[^/]+/[^/#?]+/?", url) else None


def map_curated(e: Row, category: str) -> Row | None:
    url = _target(e)
    if not url or not e.get("name") or not e.get("description"):
        return None
    where = httpx.URL(url)
    own = f"https://github.com/{e['list']}/" in url
    more: Row = {"attributes": {"skill_format": "prompt" if "rules" in e["list"] else "agent-skills"}} if category == "skills" else {}
    return _record("awesome-lists", f"{where.host.removeprefix('www.')}{where.path.rstrip('/')}".lower(), e["name"], category,
                   f"https://github.com/{e['list']}", website_url=url, repo_url=_whole_repo(url), summary=e["description"],
                   publisher=e["list"].split("/")[0] if own else None, tags=_tags(e.get("under")), **more)


def map_listed_mcp(e: Row, category: str) -> Row | None:
    url = _target(e)
    if not url or not e.get("name") or not e.get("description"):
        return None
    where, marks, repo = httpx.URL(url), e.get("marks") or "", _whole_repo(url)
    languages = [lang for mark, lang in MCP_LANGUAGES.items() if mark in marks]
    official = "🎖" in marks or e.get("under") == "official servers"
    shelf = MCP_SHELVES.get(str(e.get("under")))
    return _record("awesome-mcp", f"{where.host.removeprefix('www.')}{where.path.rstrip('/')}".lower(), e["name"].split("/")[-1], category,
                   f"https://github.com/{e['list']}", website_url=url, repo_url=repo, summary=e["description"],
                   publisher=where.path.split("/")[1] if where.host == "github.com" else None,
                   subcategories=[*(["Official"] if official else ["Community"]), *([shelf] if shelf else [])],
                   attributes={**({"languages": languages} if languages else {}), **({"official": True} if official else {})},
                   tags=_tags("mcp", *([e.get("under")] if e.get("top") == "server implementations" else [])))


MCP_SECTIONS = {"server implementations", "official servers", "community servers", "reference servers"}
GENERAL = {"steven2358/awesome-generative-ai": "main", "jamesmurdza/awesome-ai-devtools": "main", "mahseema/awesome-ai-tools": "main",
           "Shubhamsaboo/awesome-llm-apps": "main"}

MAKERS: dict[str, Callable[[list[str], str], Feed]] = {
    "prompts": _published("prompts.chat", "https://prompts.chat/prompts.json", slim_prompts, map_prompt),
    "fabric": _published("Fabric", f"{RAW}/danielmiessler/fabric/main/scripts/pattern_descriptions/pattern_descriptions.json",
                         lambda d: [{**p, "name": p.get("patternName")} for p in _rows(d, "patterns")], map_fabric),
    "cprules": _published("Awesome Copilot", "https://awesome-copilot.github.com/data/instructions.json", _slim_copilot, map_instruction),
    "cpplugins": _published("Awesome Copilot", "https://awesome-copilot.github.com/data/plugins.json", _slim_copilot, map_instruction),
    "comfytpl": _published("ComfyUI templates", f"{RAW}/Comfy-Org/workflow_templates/main/templates/index.json", slim_comfy_templates,
                           map_comfy_template),
    "aptpl": _published("Activepieces templates", "https://cloud.activepieces.com/api/v1/templates", slim_piece_templates, map_piece_template),
    "kestra": _kestra,
    "azd": _published("Azure app templates", f"{RAW}/Azure/awesome-azd/main/website/static/templates.json", slim_azd, map_azd),
    "composio": _published("Composio", f"{RAW}/ComposioHQ/composio/next/docs/public/data/toolkits-list.json", _rows, map_composio),
    "nodered": _published("Node-RED", "https://catalogue.nodered.org/catalogue.json", slim_node_red, map_node_red),
    "goose": _published("Goose", f"{RAW}/block/goose/main/documentation/static/servers.json", _rows, map_goose),
    "cursorp": _published("Cursor plugins", f"{RAW}/cursor/plugins/main/.cursor-plugin/marketplace.json", lambda d: _rows(d, "plugins"),
                          map_cursor_plugin),
    "sdext": _published("Stable Diffusion web UI", f"{RAW}/AUTOMATIC1111/stable-diffusion-webui-extensions/master/index.json", slim_sd, map_sd),
    "joplin": _published("Joplin", f"{RAW}/joplin/plugins/master/manifests.json", slim_joplin, map_joplin),
    "logseq": _published("Logseq", f"{RAW}/logseq/marketplace/master/plugins.json", slim_logseq, map_logseq),
    "melpa": _published("MELPA", "https://melpa.org/archive.json", slim_melpa, map_melpa),
    "napari": _published("napari hub", "https://api.napari.org/api/extended_summary", slim_napari, map_napari),
    "tbird": _thunderbird, "gnome": _gnome, "brew": _brew, "flathub": _flathub, "fdroid": _fdroid, "biotools": _biotools,
    "appimage": _published("AppImage", "https://appimage.github.io/feed.json", slim_appimage, map_appimage),
    "coolify": _published("Coolify", f"{RAW}/coollabsio/coolify/main/templates/service-templates.json", slim_coolify, map_coolify),
    "truenas": _published("TrueNAS Apps", f"{RAW}/truenas/apps/master/catalog.json", slim_truenas, map_truenas),
    "epoch": _csv("Epoch AI", "https://epoch.ai/data/all_ai_models.csv", slim_epoch_models, map_epoch_model),
    "chips": _csv("Epoch AI", "https://epoch.ai/data/ml_hardware.csv", slim_epoch_chips, map_epoch_chip),
    "datacite": _datacite,
    "physionet": _published("PhysioNet", "https://physionet.org/api/v1/project/published/", slim_physionet, map_physionet),
    "links": _curated("Curated lists", GENERAL, lambda e: SHELVES.get(e["under"]), map_curated),
    "rules": _curated("Awesome Cursor Rules", {"PatrickJS/awesome-cursorrules": "main"},
                      lambda e: "skills" if e["top"] == "rules" else None, map_curated),
    "subagents": _curated("Claude Code subagents", {"VoltAgent/awesome-claude-code-subagents": "main"},
                          lambda e: "coding-agents" if e["url"].startswith("categories/") else None, map_curated),
    "mcplists": _curated("Awesome MCP Servers", {"punkpeye/awesome-mcp-servers": "main", "wong2/awesome-mcp-servers": "main"},
                         lambda e: "mcp-servers" if e["top"] in MCP_SECTIONS else None, map_listed_mcp),
}

APPS = ["ai", "llm", "chatgpt", "ollama", "openai", "machine learning"]
LOOKUPS: dict[str, dict[str, list[str]]] = {
    "models": {"epoch": [""]},
    "datasets": {"datacite": [""], "physionet": [""]},
    "skills": {"prompts": [""], "fabric": [""], "cprules": [""], "rules": [""]},
    "coding-agents": {"subagents": [""]},
    "mcp-servers": {"mcplists": [""], "goose": [""]},
    "workflows": {"comfytpl": [""], "aptpl": [""], "kestra": ["ai"], "azd": [""]},
    "integrations": {"composio": [""], "nodered": [""]},
    "plugins": {"cpplugins": [""], "cursorp": [""], "sdext": [""], "joplin": [""], "logseq": [""], "melpa": [""], "napari": [""],
                "tbird": APPS, "gnome": APPS},
    "tools": {"brew": ["cask", "formula"], "flathub": [*APPS, "speech recognition", "transcription"], "appimage": [""],
              "fdroid": [*APPS, "ai chat", "ai assistant", "speech recognition", "claude", "whisper", "llama", "translator ai", "ai camera"],
              "coolify": [""], "truenas": [""], "biotools": ["Machine learning"]},
    "compute": {"chips": [""]},
}
# Lists whose entries belong to several categories.
MIXED = {"links": sorted(set(SHELVES.values()))}
for _key, _categories in MIXED.items():
    for _category in _categories:
        LOOKUPS.setdefault(_category, {})[_key] = [""]
# Too slow to answer while someone waits: read in the background only.
BACKGROUND = {"datacite", "physionet"}
