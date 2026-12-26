"""Directories that publish everything they hold: agents, skills, plugins, APIs, datasets and ecosystem maps.

They are small enough to be read to the end, so ``live.sweep`` does that in the background; scrolling uses the
same readers. All of them answer without a key. Listings link to the project itself wherever it is known.
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable
from typing import Any

import httpx

from app.catalogue import live_addons, live_extra, live_hubs, live_more, live_shelves, live_wide
from app.catalogue.connectors import SourceUnavailable, rate_limit_wait
from app.catalogue.live import Feed, RateLimited, _by_size, _json, _rows
from app.catalogue.live_registries import (
    FILE_SECONDS, Rows, _all_at_once, _file, _licence, _link, _plain, _record, _repo, _slice, _text, _walk, _when,
)


# ----------------------------------------------------------------- agents --
def _a2a(words: list[str], category: str) -> Feed:
    async def fetch(client: httpx.AsyncClient, _: str, q: str, page: int) -> Rows:
        data, _resp = await _json(client, "A2A Registry", "https://a2aregistry.org/api/agents",
                                  {"limit": 50, "offset": page * 50})
        rows = _rows(data, "agents")
        return [map_a2a(x, category) for x in rows], len(rows) == 50
    return _walk("A2A Registry", "a2aregistry.org", words, fetch)


def map_a2a(a: dict[str, Any], category: str) -> dict[str, Any] | None:
    card, maker = _link(a.get("wellKnownURI")), a.get("provider") or {}
    if not card or not a.get("id") or not a.get("name") or a.get("hidden"):
        return None
    skills = [s for s in a.get("skills") or [] if isinstance(s, dict)]
    return _record("a2a-registry", a["id"], a["name"], category, card, api_url=_link(a.get("url")),
                   website_url=_link(a.get("homepage")) or _link(maker.get("url")) or _link(a.get("documentationUrl")) or card,
                   docs_url=_link(a.get("documentationUrl")), repo_url=_repo(a.get("repository")),
                   summary=_text(a.get("description")), publisher=maker.get("organization") or a.get("author"),
                   version=a.get("version"), license=_licence(a.get("license")), subcategories=["Specialised"],
                   attributes={"deployment": ["cloud"]}, released_at=_when(a.get("created_at")),
                   tags=["a2a", *dict.fromkeys(_text(s.get("name"), 40).lower() for s in skills if s.get("name"))][:12])


# Networks where a payment is real money; the others are for testing.
X402_NETWORKS = {"eip155:8453": "base", "base": "base", "eip155:137": "polygon", "polygon": "polygon", "eip155:42161": "arbitrum",
                 "solana": "solana", "solana:5eykt4UsFv8P8NJdTREpY1vzqKqZKvdp": "solana"}
X402_MIN_PAYERS = 2  # most of the directory was tried once by its own maker and never used again


def _x402(words: list[str], category: str) -> Feed:
    """Coinbase's open directory of services that agents call and pay for per request, most used ones only."""
    async def fetch(client: httpx.AsyncClient, _: str, q: str, page: int) -> Rows:
        if q:
            return [], False  # the directory cannot be searched; what the sweep kept is searched instead
        data, _resp = await _json(client, "x402 Bazaar", "https://api.cdp.coinbase.com/platform/v2/x402/discovery/resources",
                                  {"limit": 100, "offset": page * 100})
        rows = _rows(data, "items")
        return [map_x402(x, category) for x in rows], len(rows) == 100
    return _walk("x402 Bazaar", "api.cdp.coinbase.com", words, fetch)


def map_x402(x: dict[str, Any], category: str) -> dict[str, Any] | None:
    call, text = _link(x.get("resource")), _text(x.get("description"))
    used = x.get("quality") or {}
    chains = {X402_NETWORKS.get(str(a.get("network"))) for a in x.get("accepts") or [] if isinstance(a, dict)} - {None}
    if not call or len(text) < 40 or not chains or int(used.get("l30DaysUniquePayers") or 0) < X402_MIN_PAYERS:
        return None
    at = httpx.URL(call)
    home, what = f"{at.scheme}://{at.netloc.decode()}", at.path.rstrip("/").split("/")[-1].replace("-", " ").replace("_", " ")
    maker = str(x.get("serviceName") or at.host.removeprefix("www.")).strip()
    return _record("x402", f"{at.host}{at.path}", f"{maker}: {what}" if what else maker, category, home, website_url=home, api_url=call,
                   summary=text, publisher=maker, subcategories=["Pay-per-call services"], pricing="usage-based",
                   popularity=int(used.get("l30DaysUniquePayers") or 0), released_at=None,
                   tags=["x402", *sorted(chains), *(str(t).lower()[:40] for t in x.get("tags") or [])][:12])


def slim_lobe(data: Any) -> list[dict[str, Any]]:
    return [{"id": a.get("identifier"), "author": a.get("author"), "at": a.get("createdAt"),
             "name": (a.get("meta") or {}).get("title"), "description": (a.get("meta") or {}).get("description"),
             "tags": (a.get("meta") or {}).get("tags"), "group": (a.get("meta") or {}).get("category")}
            for a in _rows(data, "agents")]


def map_lobe(a: dict[str, Any], category: str) -> dict[str, Any] | None:
    if not a.get("id") or not a.get("name") or not a.get("description"):
        return None
    url = f"https://lobehub.com/agent/{a['id']}"
    return _record("lobehub", a["id"], a["name"], category, url, website_url=url, summary=_text(a["description"]),
                   publisher=a.get("author"), subcategories=["Personal assistants"], attributes={"agent_type": ["assistant"]},
                   released_at=_when(a.get("at")),
                   tags=["prompt agent", *(str(t).lower() for t in [a.get("group"), *(a.get("tags") or [])] if t)][:12])


def map_acp(a: dict[str, Any], category: str) -> dict[str, Any] | None:
    link = _link(a.get("repository")) or _link(a.get("website"))
    if not a.get("id") or not a.get("name") or not link:
        return None
    return _record("acp-registry", a["id"], a["name"], category, link, website_url=link, repo_url=_repo(link),
                   summary=_text(a.get("description")), publisher=next(iter(a.get("authors") or []), None),
                   version=a.get("version"), license=_licence(a.get("license")), subcategories=["Terminal agents"],
                   attributes={"surfaces": ["ide", "terminal"]}, tags=["agent client protocol"])


# ----------------------------------------------------- skills and plugins --
def _directory(path: str, key: str, mapper: Callable[[dict[str, Any], str], dict[str, Any] | None]):
    def make(words: list[str], category: str) -> Feed:
        async def fetch(client: httpx.AsyncClient, _: str, q: str, page: int) -> Rows:
            data, _resp = await _json(client, "claude-plugins.dev", f"https://api.claude-plugins.dev/api/{path}",
                                      {"q": q, "limit": 100, "offset": page * 100})
            rows = _rows(data, key)
            return [mapper(x, category) for x in rows], len(rows) == 100
        return _walk("claude-plugins.dev", "api.claude-plugins.dev", words, fetch)
    return make


def map_agent_skill(s: dict[str, Any], category: str) -> dict[str, Any] | None:
    # One repository often holds dozens of skills, so the listing links to the skill's folder and names no repository.
    link, space = _link(s.get("sourceUrl")), s.get("namespace")
    if not link or not space or not s.get("name") or not (s.get("description") or "").strip():
        return None
    return _record("agent-skills", space, s["name"], category, link, website_url=link, summary=_text(s["description"]),
                   publisher=s.get("author"), version=s.get("version"), popularity=int(s.get("installs") or 0),
                   attributes={"skill_format": "agent-skills", "supported_agents": ["claude-code"]},
                   released_at=_when(s.get("createdAt")), tags=["agent skill"])


def map_agent_plugin(p: dict[str, Any], category: str) -> dict[str, Any] | None:
    link, space, meta = _link(p.get("gitUrl")), p.get("namespace"), p.get("metadata") or {}
    used = int(p.get("downloads") or 0)
    if not link or not space or not p.get("name") or not (p.get("description") or "").strip():
        return None
    if not used and not p.get("stars"):
        return None  # nobody has starred the repository or installed it: mostly tests and copies
    return _record("claude-plugins", f"{space}/{p['name']}", p["name"], category, link,
                   website_url=_link(meta.get("homepage")) or link, summary=_text(p["description"]),
                   publisher=p.get("author"), version=p.get("version"), license=_licence(meta.get("license")),
                   popularity=used, subcategories=["Agent plugins"], attributes={"host": ["claude"]},
                   released_at=_when(p.get("createdAt")),
                   tags=["claude code", *(str(k).lower() for k in [p.get("category"), *(p.get("keywords") or [])] if k)][:12])


def slim_gemini(data: Any) -> list[dict[str, Any]]:
    keep = ("fullName", "stars", "extensionVersion", "licenseKey", "lastUpdated", "hasMCP", "hasSkills")
    return [{**{k: x.get(k) for k in keep}, "name": x.get("extensionName"),
             "description": x.get("extensionDescription") or x.get("repoDescription")} for x in _rows(data)]


def map_gemini(x: dict[str, Any], category: str) -> dict[str, Any] | None:
    full = x.get("fullName")
    if not full or not x.get("name") or not x.get("description"):
        return None
    url = f"https://github.com/{full}"
    return _record("gemini-extensions", full, x["name"], category, url, website_url=url, repo_url=_repo(url),
                   summary=_text(x["description"]), publisher=full.split("/")[0], version=x.get("extensionVersion"),
                   license=_licence(x.get("licenseKey")), popularity=int(x.get("stars") or 0),
                   subcategories=["Agent plugins"], attributes={"host": ["other"]},
                   tags=["gemini cli", *(["mcp"] if x.get("hasMCP") else []), *(["agent skills"] if x.get("hasSkills") else [])])


def map_official_plugin(p: dict[str, Any], category: str) -> dict[str, Any] | None:
    src = p.get("source")
    held = src.get("url") or (f"https://github.com/{src['repo']}" if src.get("repo") else None) if isinstance(src, dict) else (
        f"https://github.com/anthropics/claude-plugins-official/tree/main/{src.removeprefix('./')}" if src else None)
    link = _link(held) or _link(p.get("homepage"))
    if not p.get("name") or not link:
        return None
    return _record("claude-official", p["name"], p["name"], category, link, website_url=_link(p.get("homepage")) or link,
                   summary=_text(p.get("description")), publisher=(p.get("author") or {}).get("name"),
                   subcategories=["Agent plugins"], attributes={"host": ["claude"]},
                   tags=["claude code", "anthropic marketplace", *([p["category"]] if p.get("category") else [])])


def map_copilot(x: dict[str, Any], category: str) -> dict[str, Any] | None:
    path = x.get("path")
    if not path or not x.get("title") or not x.get("description"):
        return None
    url = f"https://github.com/github/awesome-copilot/tree/main/{path}"
    more = ({"attributes": {"skill_format": "agent-skills", "supported_agents": ["other"]}} if category == "skills"
            else {"attributes": {"surfaces": ["ide"]}, "subcategories": ["Code generation"]})
    return _record("awesome-copilot", path, x["title"], category, url, website_url=url, summary=_text(x["description"]),
                   publisher="GitHub Awesome Copilot", license="mit", released_at=_when(x.get("lastUpdated")),
                   tags=["github copilot"], **more)


# ------------------------------------------------------------ MCP servers --
def _github_mcp(words: list[str], category: str) -> Feed:
    async def read(client: httpx.AsyncClient, q: str, token: Any):
        data, _resp = await _json(client, "GitHub MCP Registry", "https://api.mcp.github.com/v0/servers",
                                  {"limit": 30, **({"cursor": str(token)} if token else {}), **({"search": q} if q else {})})
        meta = data.get("metadata") or {}
        return [r for x in _rows(data, "servers") if (r := map_github_mcp(x, category))], (
            meta.get("next_cursor") or meta.get("nextCursor") or None)
    return Feed("GitHub MCP Registry", "api.mcp.github.com", read)


def map_github_mcp(x: dict[str, Any], category: str) -> dict[str, Any] | None:
    s, gh = x.get("server") or {}, x.get("x-github") or {}
    link = _link((s.get("repository") or {}).get("url"))
    if not s.get("name") or not link or not s.get("description"):
        return None
    language = str(gh.get("primary_language") or "").lower()
    return _record("github-mcp", s["name"], gh.get("display_name") or s["name"], category, link, website_url=link,
                   repo_url=_repo(link), summary=_text(s["description"]), publisher=s["name"].split("/")[0],
                   version=(s.get("version_detail") or {}).get("version"), popularity=int(gh.get("stargazer_count") or 0),
                   license=_licence(gh.get("license")), released_at=_when(s.get("created_at")),
                   attributes={"languages": [language]} if language in ("python", "typescript", "javascript", "go", "rust", "java") else {},
                   tags=[str(t).lower() for t in gh.get("topics") or []][:12])


def map_zed(x: dict[str, Any], category: str) -> dict[str, Any] | None:
    if not x.get("id") or not x.get("name"):
        return None
    url = f"https://zed.dev/extensions/{x['id']}"
    return _record("zed", x["id"], x["name"], category, url, website_url=url, repo_url=_repo(x.get("repository")),
                   summary=_text(x.get("description")), version=x.get("version"), attributes={"clients": ["other"]},
                   publisher=re.sub(r"\s*<.*", "", next(iter(x.get("authors") or []), "")) or None,
                   popularity=int(x.get("download_count") or 0), released_at=_when(x.get("published_at")), tags=["zed"])


# ------------------------------------------------- integrations, providers --
DIFY = "https://marketplace.dify.ai/api/v1/plugins/search/advanced"


def _dify(kinds: list[str], category: str) -> Feed:
    async def fetch(client: httpx.AsyncClient, kind: str, q: str, page: int) -> Rows:
        try:
            resp = await client.post(DIFY, json={"page": page + 1, "page_size": 100, "query": q, "category": kind, "tags": [],
                                                 "sort_by": "install_count", "sort_order": "DESC", "type": "plugin"})
            if (wait := rate_limit_wait(resp)) is not None:
                raise RateLimited("Dify Marketplace", wait)
            rows = _rows(resp.raise_for_status().json(), "data", "plugins")
        except (httpx.HTTPError, ValueError) as exc:
            raise SourceUnavailable(f"Dify Marketplace: {exc.__class__.__name__}") from exc
        return [map_dify(x, category) for x in rows], len(rows) == 100
    return _walk("Dify Marketplace", "marketplace.dify.ai", kinds, fetch)


def map_dify(p: dict[str, Any], category: str) -> dict[str, Any] | None:
    pid, name = p.get("plugin_id"), (p.get("label") or {}).get("en_US")
    if not pid or not name or p.get("status") != "active":
        return None
    url = f"https://marketplace.dify.ai/plugins/{pid}"
    return _record("dify-plugins", pid, f"{name} for Dify", category, url, website_url=url,
                   repo_url=_repo(p.get("repository")), summary=_text((p.get("brief") or {}).get("en_US")),
                   publisher=p.get("org"), version=p.get("latest_version"), popularity=int(p.get("install_count") or 0),
                   subcategories=["Model APIs" if category == "providers" else "Automation"], tags=["dify", "plugin"])


def slim_apis(data: dict[str, Any]) -> list[dict[str, Any]]:
    out = []
    for key, api in data.items():
        v = (api.get("versions") or {}).get(api.get("preferred")) or {}
        info = v.get("info") or {}
        out.append({"id": key, "name": info.get("title"), "description": _plain(info.get("description")), "version": info.get("version"),
                    "maker": info.get("x-providerName"), "groups": info.get("x-apisguru-categories") or [],
                    "docs": (v.get("externalDocs") or {}).get("url"), "spec": v.get("swaggerUrl"), "at": api.get("added")})
    return out


def map_api(x: dict[str, Any], category: str) -> dict[str, Any] | None:
    spec, maker = _link(x.get("spec")), x.get("maker")
    if not x.get("id") or not x.get("name") or not spec or not maker or maker.endswith(".local"):
        return None
    return _record("apis-guru", x["id"], x["name"], category, spec, website_url=f"https://{maker}", docs_url=_link(x.get("docs")),
                   summary=x.get("description") or f"Public API of {maker} with an OpenAPI description.", publisher=maker,
                   version=x.get("version"), subcategories=["API integration"], released_at=_when(x.get("at")),
                   tags=["openapi", *(str(g).replace("_", " ") for g in x["groups"] if len(str(g)) > 1)][:12])


# --------------------------------------------------------------- datasets --
def _openml(words: list[str], category: str) -> Feed:
    async def fetch(client: httpx.AsyncClient, _: str, q: str, page: int) -> Rows:
        if q:  # its list cannot be searched
            return [], False
        data, _resp = await _json(client, "OpenML", "https://www.openml.org/api/v1/json/data/list/status/active"
                                                    f"/limit/100/offset/{page * 100}", {})
        rows = _rows(data, "data", "dataset")
        return [map_openml(x, category) for x in rows], len(rows) == 100
    return _walk("OpenML", "www.openml.org", words, fetch)


SIZES = ((10**3, "n<1k"), (10**4, "1k<n<10k"), (10**5, "10k<n<100k"), (10**6, "100k<n<1m"), (10**7, "1m<n<10m"),
         (10**8, "10m<n<100m"), (10**9, "100m<n<1b"))


def map_openml(d: dict[str, Any], category: str) -> dict[str, Any] | None:
    name = str(d.get("name") or "")
    q = {x.get("name"): x.get("value") for x in d.get("quality") or [] if isinstance(x, dict)}
    rows, columns, classes = (int(float(q.get(k) or 0)) for k in ("NumberOfInstances", "NumberOfFeatures", "NumberOfClasses"))
    if not d.get("did") or not name or not rows or name.startswith("BNG("):  # BNG: thousands of generated copies
        return None
    url = f"https://www.openml.org/d/{d['did']}"
    size = next((label for top, label in SIZES if rows < top), None)
    return _record("openml", str(d["did"]), name, category, url, website_url=url, version=str(d.get("version") or ""),
                   summary=f"Table with {rows:,} rows and {columns:,} columns"
                           + (f", sorted into {classes:,} classes." if classes > 1 else "."),
                   subcategories=["Training"], attributes={"modalities": ["tabular"], "access": "open",
                                                           **({"size_category": size} if size else {})},
                   pricing="free", tags=["openml", "tabular"])


AWS = "https://registry.opendata.aws/index.ndjson"


def slim_aws(lines: str) -> list[dict[str, Any]]:
    keep = ("Slug", "License", "ManagedBy", "Tags", "RegistryEntryAdded", "Documentation")
    out = []
    for line in filter(str.strip, lines.splitlines()):
        x = json.loads(line)
        if not x.get("Deprecated"):
            out.append({**{k: x.get(k) for k in keep}, "name": x.get("Name"), "description": _text(x.get("Description"))})
    return out


def _aws(words: list[str], category: str) -> Feed:
    async def fetch(client: httpx.AsyncClient, _: str, q: str, page: int) -> Rows:
        rows, more = _slice(await _all_at_once(client, "AWS Open Data", AWS, slim_aws, FILE_SECONDS, text=True), q, page)
        return [map_aws(x, category) for x in rows], more
    return _walk("AWS Open Data", "registry.opendata.aws", words, fetch)


def map_aws(x: dict[str, Any], category: str) -> dict[str, Any] | None:
    if not x.get("Slug") or not x.get("name"):
        return None
    url, terms = f"https://registry.opendata.aws/{x['Slug']}/", _text(x.get("License"), 200)
    maker = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", _text(x.get("ManagedBy"), 200))
    return _record("aws-open-data", x["Slug"], x["name"], category, url, website_url=url, docs_url=_link(x.get("Documentation")),
                   summary=x["description"], publisher=maker or None, subcategories=["Domain-specific"],
                   license=_licence(terms) if re.fullmatch(r"[A-Za-z0-9. -]{2,30}", terms) else None,
                   attributes={"access": "open"}, released_at=_when(x.get("RegistryEntryAdded")),
                   tags=[str(t).lower() for t in x.get("Tags") or [] if t != "aws-pds"][:12])


# --------------------------------------------------------- ecosystem maps --
PLACES: dict[str, dict[str, str]] = {  # our category -> the map's own groups, "*" for the rest of a group
    "lfai": {"Machine Learning/*": "tooling", "Deep Learning/*": "tooling", "Reinforcement Learning/*": "tooling",
             "Natural Language Processing/*": "tooling", "Model/*": "tooling", "Model/Inference": "local-inference",
             "Model/Benchmarking": "evaluation", "Data/*": "tooling", "Distributed Computing/*": "compute",
             "Trusted & Responsible AI/*": "security", "Security & Privacy/*": "security",
             "Notebook Environment/*": "tooling", "Generative AI/Tools": "tools"},
    "cncf": {"AI Agent/Agent Framework": "frameworks", "AI Agent/Workflow Orchestration": "orchestration",
             "AI Agent/Agent Tool": "tools", "AI Agent/Evaluation": "evaluation", "AI Agent/RAG": "rag",
             "AI Agent/Vector Database": "vector-databases", "AI Agent/Structured Output": "tooling",
             "AI Agent/Guardrail": "security", "AI Agent/Knowledge Graph": "memory", "AI Agent/Protocol": "orchestration",
             "AI Agent/Memory": "memory", "Inference/*": "local-inference", "Training/*": "tooling",
             "Training/Distributed Training": "compute", "Training/Evaluation": "evaluation", "Data/*": "tooling",
             "AI Native Infra/*": "compute", "AI Native Infra/Observability": "observability",
             "AI Native Infra/Governance, Policy and Security": "security", "AI Native Infra/Gateway": "providers",
             "Wasm/AI/Machine Learning": "local-inference"},
}


def _landscape(which: str, title: str, host: str):
    places = PLACES[which]

    def slim(data: Any) -> list[dict[str, Any]]:
        out = []
        for x in _rows(data, "items"):
            group = x.get("category")
            place = places.get(f"{group}/{x.get('subcategory')}") or places.get(f"{group}/*")
            if place:
                repos = [r for r in x.get("repositories") or [] if isinstance(r, dict)]
                out.append({"id": x.get("id"), "name": x.get("name"), "description": x.get("description"), "place": place,
                            "site": x.get("homepage_url"), "group": x.get("subcategory"), "oss": x.get("oss"),
                            "repo": next((r.get("url") for r in repos if r.get("primary")), None)})
        return out

    def mapper(x: dict[str, Any], _: str) -> dict[str, Any] | None:
        site, repo = _link(x.get("site")), _repo(x.get("repo"))
        if not x.get("id") or not x.get("name") or not (site or repo) or not x.get("description"):
            return None
        return _record(f"{which}-landscape", x["id"], x["name"], x["place"], f"https://{host}/?item={x['id']}",
                       website_url=site or repo, repo_url=repo, summary=_text(x["description"]),
                       attributes={"source_available": True} if x.get("oss") and x["place"] in ("tooling", "tools", "security", "observability") else {},
                       tags=[str(x["group"]).lower()] if x.get("group") else [])

    whole = _file(title, host, f"https://{host}/data/full.json", slim, mapper)

    def make(words: list[str], category: str) -> Feed:
        feed = whole(words, category)

        async def read(client: httpx.AsyncClient, q: str, token: Any):
            rows, after = await feed.read(client, q, token)
            return [r for r in rows if category in ("", r["resource_type"])], after
        return Feed(feed.source, feed.host, read)
    return make


RAW = "https://raw.githubusercontent.com"
MAKERS: dict[str, Callable[[list[str], str], Feed]] = {
    "a2a": _a2a, "big": lambda _, __: Feed("Hugging Face", "huggingface.co", _by_size),
    "lobe": _file("LobeHub", "chat-agents.lobehub.com", "https://chat-agents.lobehub.com/index.json", slim_lobe, map_lobe),
    "acp": _file("ACP Registry", "cdn.agentclientprotocol.com",
                 "https://cdn.agentclientprotocol.com/registry/v1/latest/registry.json", lambda d: _rows(d, "agents"), map_acp),
    "x402": _x402,
    "askills": _directory("skills/search", "skills", map_agent_skill),
    "aplugins": _directory("search", "plugins", map_agent_plugin),
    "gemini": _file("Gemini CLI extensions", "geminicli.com", "https://geminicli.com/extensions.json", slim_gemini, map_gemini),
    "claudeoff": _file("Claude plugins (Anthropic)", "raw.githubusercontent.com",
                       f"{RAW}/anthropics/claude-plugins-official/main/.claude-plugin/marketplace.json",
                       lambda d: _rows(d, "plugins"), map_official_plugin),
    "cpagents": _file("Awesome Copilot", "awesome-copilot.github.com", "https://awesome-copilot.github.com/data/agents.json",
                      lambda d: _rows(d, "items"), map_copilot),
    "cpskills": _file("Awesome Copilot", "awesome-copilot.github.com", "https://awesome-copilot.github.com/data/skills.json",
                      lambda d: [{k: x.get(k) for k in ("name", "title", "description", "path", "lastUpdated")}
                                 for x in _rows(d, "items")], map_copilot),
    "ghmcp": _github_mcp,
    "zed": _file("Zed", "api.zed.dev", "https://api.zed.dev/extensions?max_schema_version=1&provides=context-servers",
                 lambda d: _rows(d, "data"), map_zed),
    "dify": _dify,
    "apis": _file("APIs.guru", "api.apis.guru", "https://api.apis.guru/v2/list.json", slim_apis, map_api),
    "openml": _openml, "aws": _aws,
    "lfai": _landscape("lfai", "LF AI & Data Landscape", "landscape.lfaidata.foundation"),
    "cncf": _landscape("cncf", "CNCF Landscape", "landscape.cncf.io"),
    **live_more.MAKERS, **live_wide.MAKERS, **live_extra.MAKERS, **live_addons.MAKERS, **live_hubs.MAKERS, **live_shelves.MAKERS,
}

LOOKUPS: dict[str, dict[str, list[str]]] = {
    "models": {"big": [""]},
    "agents": {"a2a": [""], "lobe": [""]},
    "coding-agents": {"acp": [""], "cpagents": [""]},
    "skills": {"askills": [""], "cpskills": [""]},
    "plugins": {"claudeoff": [""], "gemini": [""], "aplugins": [""]},
    "mcp-servers": {"ghmcp": [""], "zed": [""]},
    "integrations": {"dify": ["tool", "extension"], "apis": [""], "x402": [""]},
    "providers": {"dify": ["model"]},
    "datasets": {"openml": [""], "aws": [""]},
}
for _which, _places in PLACES.items():
    for _category in dict.fromkeys(_places.values()):
        LOOKUPS.setdefault(_category, {})[_which] = [""]
for _lists in (live_more, live_wide, live_extra, live_addons, live_hubs, live_shelves):
    for _category, _more in _lists.LOOKUPS.items():
        LOOKUPS.setdefault(_category, {}).update(_more)
BACKGROUND = live_more.BACKGROUND | live_wide.BACKGROUND | live_extra.BACKGROUND | live_addons.BACKGROUND | live_hubs.BACKGROUND | live_shelves.BACKGROUND
MIXED = {**live_more.MIXED, **live_wide.MIXED, **live_extra.MIXED, **live_addons.MIXED, **live_hubs.MIXED, **live_shelves.MIXED}


def feeds(category: str) -> dict[str, Feed]:
    from app.catalogue import live_agents

    big = {key: live_agents.MAKERS[key](words, category) for key, words in live_agents.LOOKUPS.items()} if category == "agents" else {}
    return big | {key: MAKERS[key](words, category) for key, words in LOOKUPS.get(category, {}).items()
                  if key not in BACKGROUND}


def everything() -> dict[str, Feed]:
    """Without a category: the lists that are not mainly copies of what other sources already give."""
    picks = (("agents", "a2a"), ("agents", "lobe"), ("skills", "askills"), ("plugins", "aplugins"), ("plugins", "gemini"),
             ("mcp-servers", "ghmcp"), ("integrations", "apis"), ("integrations", "dify"), ("datasets", "openml"),
             ("skills", "prompts"), ("workflows", "comfytpl"), ("tools", "brew"), ("tools", "flathub"), ("integrations", "composio"),
             ("tools", "showhn"), ("datasets", "pwc"), ("agents", "msagents"), ("voice", "hfvoice"))
    return {key: MAKERS[key](LOOKUPS[category][key], category) for category, key in picks}


# What the background sweep reads to the end: (category, feed key). "" lets a landscape place its own entries.
WHOLE: tuple[tuple[str, str], ...] = (
    ("mcp-servers", "mcp"), ("workflows", "n8n"), ("skills", "claw"), ("integrations", "pieces"), ("integrations", "nodes"),
    ("workflows", "comfy"), ("providers", "modelsdev"), ("mcp-servers", "cline"), ("integrations", "hacs"),
    ("plugins", "obsidian"), ("mcp-servers", "docker_ns"), ("agents", "apify"), ("mcp-servers", "apify"),
    *((category, key) for category, keys in LOOKUPS.items() for key in keys
      if key not in PLACES and key not in MIXED),
    ("", "lfai"), ("", "cncf"), *(("", key) for key in MIXED),
)
PAGES = {"models:big": 40, "voice:hfvoice": 100}  # of a hundred models each; everything else is read to the end


def whole() -> dict[str, Feed]:
    from app.catalogue import live, live_agents

    known = {c: live.feeds(c) for c in {c for c, _ in WHOLE if c}}
    lists = {f"{c}:{key}": known[c].get(key) or MAKERS[key](LOOKUPS[c][key], c) if c else MAKERS[key]([""], "") for c, key in WHOLE}
    agents = {f"agents:{key}": live_agents.MAKERS[key](words, "agents")
              for key, words in (live_agents.LOOKUPS | live_agents.DEEP).items()}
    return agents | lists
