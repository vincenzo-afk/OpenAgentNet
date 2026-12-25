"""More public registries for live gathering: skills, integrations, packages, images, plugins, data and models.

Every reader uses a documented or openly served JSON API that answers without a key. Left out on purpose:
sites that refuse automated traffic (Codeberg, Harvard Dataverse), need a key (Glama), or publish mostly
adult material (Civitai).
"""

from __future__ import annotations

import asyncio
import html
import re
import time
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from typing import Any

import httpx

from app.catalogue import facts
from app.catalogue.connectors import _parse_dt
from app.catalogue.identity import normalize_url, slugify
from app.catalogue.live import _AI_WORDS, CACHE_SECONDS, Feed, Page, _get, _json, _kept, _rows

Rows = tuple[list[dict[str, Any] | None], bool]  # mapped records, whether another page follows

# Search words, tags or groups per category; the key names the source.
LOOKUPS: dict[str, dict[str, list[str]]] = {
    "models": {"ms": [""], "or": [""], "docker_ns": ["ai"]},
    "datasets": {"msd": [""], "zenodo": ["machine learning", "natural language processing", "computer vision",
                                         "deep learning", "speech corpus", "benchmark dataset"]},
    "agents": {"claw": ["agents"], "nuget": ["ai-agent", "agents"], "packagist": ["ai-agent", "agent"],
              "docker": ["ai agent"], "wp": ["ai-agent"], "gems": ["ai agent"], "hex": ["agent"],
              "conda": ["langgraph", "crewai", "autogen", "pydantic-ai", "smolagents"]},
    "browsers": {"firefox": ["ai browser", "ai agent"], "docker": ["browser automation"]},
    "mcp-servers": {"docker_ns": ["mcp"], "nuget": ["mcp", "mcp-server"], "packagist": ["mcp", "mcp-server"],
                   "gems": ["mcp"], "hex": ["mcp"], "wp": ["mcp"], "jetbrains": ["mcp"], "helm": ["mcp"],
                   "cline": [""], "conda": ["mcp"]},
    "tools": {"firefox": ["chatgpt", "ai summary", "ai writing", "ai translate"], "packagist": ["openai", "ai"],
              "nuget": ["openai", "ai"], "gems": ["openai", "chatgpt"], "hex": ["openai"]},
    "skills": {"claw": [""]},
    "workflows": {"docker": ["n8n", "comfyui"], "helm": ["n8n", "workflow ai"], "comfy": [""]},
    "coding-agents": {"jetbrains": ["ai coding", "copilot", "ai assistant", "code generation"], "docker": ["coding agent"]},
    "frameworks": {"nuget": ["semantic-kernel", "langchain"], "packagist": ["langchain", "llm"],
                  "gems": ["langchain"], "hex": ["langchain", "llm"],
                  "conda": ["langchain", "haystack", "llama-index"]},
    "sdks": {"nuget": ["llm", "chatgpt", "anthropic"], "packagist": ["chatgpt", "anthropic", "gemini"],
            "gems": ["llm", "anthropic", "gemini ai"], "hex": ["llm", "anthropic"],
            "conda": ["openai", "llm", "anthropic"], "rlang": ["llm", "openai"]},
    "low-code": {"docker": ["flowise", "dify", "langflow"], "helm": ["flowise", "dify"]},
    "integrations": {"pieces": [""], "nodes": [""], "wp": ["openai", "chatgpt"], "hacs": [""]},
    "tooling": {"helm": ["mlflow", "machine learning"], "docker": ["mlflow", "fine-tuning"],
               "conda": ["mlflow", "transformers", "peft"], "rlang": ["machine learning", "deep learning"]},
    "plugins": {"wp": ["ai", "chatbot", "artificial-intelligence"], "jetbrains": ["ai", "llm"],
               "firefox": ["ai", "llm", "claude", "gemini"], "obsidian": [""]},
    "harness": {"docker": ["agent sandbox", "code interpreter"]},
    "local-inference": {"docker": ["ollama", "llama.cpp", "vllm"], "helm": ["ollama", "llm", "vllm"],
                       "nuget": ["llama", "ollama"], "gems": ["ollama"], "hex": ["ollama"], "packagist": ["ollama"],
                       "conda": ["llama", "ollama", "onnxruntime"]},
    "vector-databases": {"helm": ["vector database", "qdrant", "milvus"], "docker": ["vector database"],
                        "nuget": ["vector-database", "qdrant"], "packagist": ["embeddings"],
                        "conda": ["qdrant", "milvus", "faiss", "chroma", "weaviate"]},
    "rag": {"nuget": ["rag"], "docker": ["rag"], "packagist": ["rag"],
           "conda": ["sentence-transformers", "llama-index"]},
    "observability": {"helm": ["langfuse", "llm observability"], "docker": ["langfuse"],
                     "conda": ["langfuse", "langsmith"]},
    "providers": {"docker": ["litellm", "llm gateway"], "helm": ["litellm", "llm gateway"], "modelsdev": [""]},
    "ui": {"docker": ["open webui", "chat ui"], "helm": ["open webui", "librechat"]},
    "compute": {"terraform": ["gpu", "sagemaker", "bedrock", "vertex", "openai"]},
    "evaluation": {"conda": ["ragas", "deepeval", "lm-eval", "trulens"], "nuget": ["llm-evaluation"]},
    "security": {"conda": ["guardrails", "garak"], "nuget": ["guardrails"], "packagist": ["prompt-injection"]},
    "voice": {"nuget": ["speech-recognition", "text-to-speech"], "firefox": ["text to speech ai"],
             "docker": ["whisper", "text to speech"], "wp": ["text-to-speech"],
             "conda": ["whisper", "speechbrain", "silero"]},
}


def _text(value: Any, size: int = 500) -> str:
    """Plain text of a field that may hold HTML."""
    plain = html.unescape(re.sub(r"<[^>]+>", " ", str(value or "")))
    return " ".join(plain.split())[:size]


def _plain(markdown: Any) -> str:
    """API descriptions are written in Markdown: links keep their words, headings and emphasis lose their marks."""
    text = re.sub(r"!?\[([^\]]*)\]\([^)]*\)", r"\1", str(markdown or ""))
    return _text(re.sub(r"(?m)^\s*(#+|[-=*]{3,}\s*$)|\*\*|`", " ", text))


def _link(url: Any) -> str | None:
    return url if isinstance(url, str) and url.startswith("https://") else None


def _repo(url: Any) -> str | None:
    norm = normalize_url(str(url).removeprefix("git+")) if url else None
    return norm if norm and re.match(r"https://(github|gitlab)\.com/[^/]+/[^/]+$", norm) else None


def _when(value: Any) -> datetime | None:
    """Several registries give a bare date; those count as UTC."""
    at = _parse_dt(value)
    return at.replace(tzinfo=UTC) if at and at.tzinfo is None else at


def _licence(value: Any) -> str | None:
    """Licence ids in lower case; ModelScope writes some out in words."""
    if not isinstance(value, str) or not value.strip():
        return None
    return {"apache license 2.0": "apache-2.0", "mit license": "mit"}.get(value.strip().lower(), value.strip().lower())


def _millis(value: Any) -> datetime | None:
    return datetime.fromtimestamp(value / 1000, UTC) if isinstance(value, (int, float)) and value > 0 else None


def _record(source: str, sid: str, name: Any, category: str, url: str, **more: Any) -> dict[str, Any]:
    """The fields every listing has; ``more`` adds or replaces."""
    return {"name": _text(name, 200) or sid, "slug": slugify(f"{source}-{sid}")[:150], "resource_type": category,
            "categories": [category], "subcategories": ["Community"], "pricing": "unknown", "tags": [],
            "attributes": {}, "popularity": 0, "source": source, "source_id": sid[:300], "source_url": url,
            "information_status": "extracted", **more}


def _walk(source: str, host: str, words: list[str],
          fetch: Callable[[httpx.AsyncClient, str, str, int], Awaitable[Rows]]) -> Feed:
    """Reads every page for the first word, then the next word. ``fetch`` gets the page number from zero."""
    async def read(client: httpx.AsyncClient, q: str, token: Any) -> Page:
        k, page = token if isinstance(token, list) and len(token) == 2 else (0, 0)
        k, page = int(k), int(page)
        if k >= len(words):
            return [], None
        rows, more = await fetch(client, words[k], q, page)
        return [r for r in _kept(rows) if facts.shelves(r)], [k, page + 1] if more else [k + 1, 0] if k + 1 < len(words) else None
    return Feed(source, host, read)


_whole: dict[str, tuple[float, Any]] = {}


async def _all_at_once(client: httpx.AsyncClient, source: str, url: str, slim: Callable[[Any], Any] = lambda x: x,
                       keep: float = CACHE_SECONDS, text: bool = False) -> Any:
    """Lists that are served in one piece are fetched once and paged here. ``slim`` drops what is not needed."""
    hit = _whole.get(url)
    if hit is None or time.monotonic() - hit[0] > keep:
        data = (await _get(client, source, url, None)).text if text else (await _json(client, source, url, None))[0]
        # Some files hold tens of megabytes: going through them here would keep every visitor waiting.
        hit = _whole[url] = (time.monotonic(), await asyncio.to_thread(slim, data))
    return hit[1]


def _slice(rows: list[dict[str, Any]], q: str, page: int, size: int = 40) -> tuple[list[dict[str, Any]], bool]:
    wanted = q.lower().split()
    if wanted:
        rows = [r for r in rows if all(w in f"{r.get('displayName') or r.get('name')} {r.get('description')}".lower()
                                       for w in wanted)]
    return rows[page * size:(page + 1) * size], (page + 1) * size < len(rows)


# ----------------------------------------------------------------- skills --
def _claw(groups: list[str], category: str) -> Feed:
    """ClawHub agent skills, without the ones its own scan marks as suspicious."""
    async def read(client: httpx.AsyncClient, q: str, token: Any) -> Page:
        safe = {"nonSuspiciousOnly": "true"}
        words = q or groups[0]
        if words:  # searching gives one page
            data, _ = await _json(client, "ClawHub", "https://clawhub.ai/api/v1/search", {"q": words, "limit": 50, **safe})
            return _kept([map_skill(x, category) for x in _rows(data, "results")]), None
        data, _ = await _json(client, "ClawHub", "https://clawhub.ai/api/v1/skills", {
            "limit": 50, "sort": "downloads", **safe, **({"cursor": str(token)} if token else {})})
        return _kept([map_skill(x, category) for x in _rows(data, "items")]), data.get("nextCursor")
    return Feed("ClawHub", "clawhub.ai", read)


def map_skill(s: dict[str, Any], category: str) -> dict[str, Any] | None:
    owner, slug = s.get("ownerHandle"), s.get("slug")
    if not owner or not slug or not s.get("summary") or (s.get("trust") or {}).get("clawHubVerdict") == "suspicious":
        return None
    latest = s.get("latestVersion") or {}
    url = f"https://clawhub.ai/{owner}/skills/{slug}"
    lic = latest.get("license")
    return _record("clawhub", f"{owner}/{slug}", s.get("displayName") or slug, category, url, website_url=url,
                   summary=_text(s["summary"]), publisher=owner, version=latest.get("version"), pricing="free",
                   license=_licence(lic),
                   tags=[str(t).lower() for t in [*(s.get("categories") or []), *(s.get("topics") or [])]][:12],
                   popularity=int((s.get("stats") or {}).get("downloads") or s.get("downloads") or 0),
                   released_at=_millis(s.get("createdAt")))


# ----------------------------------------------------------- integrations --
def _pieces(words: list[str], category: str) -> Feed:
    async def fetch(client: httpx.AsyncClient, _: str, q: str, page: int) -> Rows:
        data = await _all_at_once(client, "Activepieces", "https://cloud.activepieces.com/api/v1/pieces")
        rows = sorted(_rows(data), key=lambda p: -int(p.get("projectUsage") or 0))
        rows, more = _slice(rows, q, page)
        return [map_piece(x, category) for x in rows], more
    return _walk("Activepieces", "cloud.activepieces.com", words, fetch)


def map_piece(p: dict[str, Any], category: str) -> dict[str, Any] | None:
    name = str(p.get("name") or "")
    if not name.startswith("@activepieces/piece-") or p.get("deprecated"):
        return None
    url = f"https://www.activepieces.com/pieces/{name.removeprefix('@activepieces/piece-')}"
    title = p.get("displayName") or name
    counts = [f"{n} {what if n != 1 else what[:-1]}" for what in ("actions", "triggers")
              if isinstance(n := p.get(what), int) and n]
    return _record("activepieces", name, title, category, url, website_url=url, subcategories=["Automation"],
                   summary=_text(p.get("description")) or f"Activepieces integration for {title}"
                           + (f" with {' and '.join(counts)}." if counts else "."),
                   publisher="Activepieces", package={"npm": name}, version=p.get("version"), pricing="free",
                   tags=["activepieces", *(str(c).lower().replace("_", " ") for c in p.get("categories") or [])][:12],
                   popularity=int(p.get("projectUsage") or 0), released_at=_when(p.get("created")))


def _nodes(words: list[str], category: str) -> Feed:
    async def fetch(client: httpx.AsyncClient, _: str, q: str, page: int) -> Rows:
        params: dict[str, Any] = {"pagination[pageSize]": 40, "pagination[page]": page + 1, "sort": "numberOfDownloads:desc"}
        for i, f in enumerate(("displayName", "packageName", "description", "authorName", "numberOfDownloads",
                               "npmVersion", "createdAt")):
            params[f"fields[{i}]"] = f
        if q:
            params["filters[displayName][$containsi]"] = q
        data, _resp = await _json(client, "n8n", "https://api.n8n.io/api/community-nodes", params)
        rows = _rows(data, "data")
        return [map_node(x.get("attributes") or {}, category) for x in rows], len(rows) == 40
    return _walk("n8n", "api.n8n.io", words, fetch)


def map_node(n: dict[str, Any], category: str) -> dict[str, Any] | None:
    pkg = n.get("packageName")
    if not pkg or not n.get("displayName"):
        return None
    url = f"https://www.npmjs.com/package/{pkg}"
    summary = _text(re.split(r"\s*Keywords:", str(n.get("description") or ""))[0])
    return _record("n8n-nodes", pkg, f"{n['displayName']} for n8n", category, url, website_url=url,
                   subcategories=["Automation"], summary=summary or f"n8n community node for {n['displayName']}.",
                   publisher=n.get("authorName"), package={"npm": pkg}, install=f"npm install {pkg}",
                   version=n.get("npmVersion"), pricing="free", tags=["n8n", "community node"],
                   popularity=int(n.get("numberOfDownloads") or 0), released_at=_when(n.get("createdAt")))


# --------------------------------------------------------------- packages --
def _nuget(tags: list[str], category: str) -> Feed:
    async def fetch(client: httpx.AsyncClient, tag: str, q: str, page: int) -> Rows:
        data, _ = await _json(client, "NuGet", "https://azuresearch-usnc.nuget.org/query", {
            "q": f"tags:{tag} {q}".strip(), "take": 40, "skip": page * 40})
        rows = _rows(data, "data")
        return [map_nuget(x, category) for x in rows], len(rows) == 40 and page < 70  # it stops at 3,000
    return _walk("NuGet", "azuresearch-usnc.nuget.org", tags, fetch)


def map_nuget(p: dict[str, Any], category: str) -> dict[str, Any] | None:
    name = p.get("id")
    if not name or not p.get("description") or p.get("vulnerabilities") or p.get("deprecation"):
        return None
    home, url = p.get("projectUrl"), f"https://www.nuget.org/packages/{name}"
    owners = p.get("owners") or p.get("authors") or []
    return _record("nuget", name, name, category, url, summary=_text(p["description"]), repo_url=_repo(home),
                   website_url=None if _repo(home) else _link(home), package={"nuget": name},
                   publisher=owners[0] if isinstance(owners, list) and owners else None,
                   install=f"dotnet add package {name}", version=p.get("version"), pricing="free",
                   tags=[".net", *(str(t).lower() for t in p.get("tags") or [])][:12],
                   popularity=int(p.get("totalDownloads") or 0))


def _packagist(tags: list[str], category: str) -> Feed:
    async def fetch(client: httpx.AsyncClient, tag: str, q: str, page: int) -> Rows:
        data, _ = await _json(client, "Packagist", "https://packagist.org/search.json", {
            "tags": tag, "q": q, "per_page": 40, "page": page + 1})
        return [map_packagist(x, category) for x in _rows(data, "results")], bool(data.get("next"))
    return _walk("Packagist", "packagist.org", tags, fetch)


def map_packagist(p: dict[str, Any], category: str) -> dict[str, Any] | None:
    name, url = p.get("name"), _link(p.get("url"))
    if not name or not url or not p.get("description") or p.get("abandoned"):
        return None
    return _record("packagist", name, name, category, url, summary=_text(p["description"]),
                   repo_url=_repo(p.get("repository")), publisher=name.split("/")[0], package={"packagist": name},
                   install=f"composer require {name}", pricing="free", tags=["php"],
                   popularity=int(p.get("downloads") or 0))


def _gems(words: list[str], category: str) -> Feed:
    async def fetch(client: httpx.AsyncClient, word: str, q: str, page: int) -> Rows:
        data, _ = await _json(client, "RubyGems", "https://rubygems.org/api/v1/search.json", {
            "query": f"{word} {q}".strip(), "page": page + 1})
        rows = _rows(data)
        return [map_gem(x, category) for x in rows], len(rows) == 30
    return _walk("RubyGems", "rubygems.org", words, fetch)


def map_gem(g: dict[str, Any], category: str) -> dict[str, Any] | None:
    name, info = g.get("name"), _text(g.get("info"))
    if not name or not _AI_WORDS.search(f"{name.replace('_', ' ')} {info}"):
        return None
    repo, home = _repo(g.get("source_code_uri")) or _repo(g.get("homepage_uri")), _link(g.get("homepage_uri"))
    lic = (g.get("licenses") or [None])[0]
    return _record("rubygems", name, name, category, f"https://rubygems.org/gems/{name}", summary=info, repo_url=repo,
                   website_url=home if home and not _repo(home) else None, docs_url=_link(g.get("documentation_uri")),
                   publisher=_text(g.get("authors"), 100) or None, package={"rubygems": name},
                   install=f"gem install {name}", version=g.get("version"), pricing="free", tags=["ruby"],
                   license=_licence(lic), popularity=int(g.get("downloads") or 0))


def _hex(words: list[str], category: str) -> Feed:
    async def fetch(client: httpx.AsyncClient, word: str, q: str, page: int) -> Rows:
        data, _ = await _json(client, "Hex", "https://hex.pm/api/packages", {
            "search": q or word, "sort": "recent_downloads", "page": page + 1})
        rows = _rows(data)
        return [map_hex(x, category) for x in rows], len(rows) == 100
    return _walk("Hex", "hex.pm", words, fetch)


def map_hex(p: dict[str, Any], category: str) -> dict[str, Any] | None:
    name, meta = p.get("name"), p.get("meta") or {}
    info = _text(meta.get("description"))
    if not name or not _AI_WORDS.search(f"{name.replace('_', ' ')} {info}"):
        return None
    repo = next((r for u in (meta.get("links") or {}).values() if (r := _repo(u))), None)
    lic = (meta.get("licenses") or [None])[0]
    return _record("hex", name, name, category, f"https://hex.pm/packages/{name}", summary=info, repo_url=repo,
                   docs_url=_link(p.get("docs_html_url")), publisher=repo.split("/")[3] if repo else None,
                   package={"hex": name}, version=p.get("latest_stable_version") or p.get("latest_version"),
                   license=_licence(lic), pricing="free", tags=["elixir"],
                   popularity=int((p.get("downloads") or {}).get("all") or 0), released_at=_when(p.get("inserted_at")))


# ------------------------------------------------------ containers, charts --
def _docker(words: list[str], category: str) -> Feed:
    async def fetch(client: httpx.AsyncClient, word: str, q: str, page: int) -> Rows:
        data, _ = await _json(client, "Docker Hub", "https://hub.docker.com/v2/search/repositories/", {
            "query": f"{word} {q}".strip(), "page_size": 50, "page": page + 1})
        rows = _rows(data, "results")
        return [map_image(x.get("repo_name"), x.get("short_description"), x, category) for x in rows], bool(data.get("next"))
    return _walk("Docker Hub", "hub.docker.com", words, fetch)


def _docker_namespace(names: list[str], category: str) -> Feed:
    """Docker's own collections: ``mcp`` holds packaged MCP servers and ``ai`` packaged models."""
    async def fetch(client: httpx.AsyncClient, ns: str, q: str, page: int) -> Rows:
        data, _ = await _json(client, "Docker Hub", f"https://hub.docker.com/v2/repositories/{ns}/", {
            "page_size": 50, "page": page + 1, "ordering": "pull_count", **({"name": q} if q else {})})
        rows = [x for x in _rows(data, "results") if x.get("name") not in ("signatures", "docker-mcp-catalog")]
        return [map_image(f"{ns}/{x.get('name')}", x.get("description"), x, category) for x in rows], bool(data.get("next"))
    return _walk("Docker Hub", "hub.docker.com", names, fetch)


def map_image(name: Any, about: Any, x: dict[str, Any], category: str) -> dict[str, Any] | None:
    pulls, about = int(x.get("pull_count") or 0), _text(about)
    if not name or "/" not in name or not about or pulls < 1000:
        return None  # undescribed and barely used images are mostly personal builds
    ns, _, short = name.partition("/")
    url = f"https://hub.docker.com/r/{name}"
    return _record("docker-hub", name, short, category, url, website_url=url, summary=about, publisher=ns,
                   package={"docker": name}, install=f"docker pull {name}", tags=["docker"], popularity=pulls,
                   released_at=_when(x.get("date_registered")))


def _helm(words: list[str], category: str) -> Feed:
    async def fetch(client: httpx.AsyncClient, word: str, q: str, page: int) -> Rows:
        data, _ = await _json(client, "Artifact Hub", "https://artifacthub.io/api/v1/packages/search", {
            "ts_query_web": f"{word} {q}".strip(), "kind": 0, "sort": "stars", "limit": 40, "offset": page * 40})
        rows = _rows(data, "packages")
        return [map_chart(x, category) for x in rows], len(rows) == 40
    return _walk("Artifact Hub", "artifacthub.io", words, fetch)


def map_chart(p: dict[str, Any], category: str) -> dict[str, Any] | None:
    repo, name = p.get("repository") or {}, p.get("normalized_name")
    if not name or not repo.get("name") or p.get("deprecated") or not p.get("description"):
        return None
    url = f"https://artifacthub.io/packages/helm/{repo['name']}/{name}"
    return _record("artifact-hub", f"{repo['name']}/{name}", f"{p.get('name') or name} Helm chart", category, url,
                   website_url=url, summary=_text(p["description"]), version=p.get("version"),
                   publisher=repo.get("organization_display_name") or repo.get("display_name") or repo["name"],
                   tags=["kubernetes", "helm"], popularity=int(p.get("stars") or 0))


# ---------------------------------------------------------------- plugins --
def _jetbrains(words: list[str], category: str) -> Feed:
    async def fetch(client: httpx.AsyncClient, word: str, q: str, page: int) -> Rows:
        data, _ = await _json(client, "JetBrains Marketplace", "https://plugins.jetbrains.com/api/searchPlugins", {
            "search": f"{word} {q}".strip(), "max": 20, "offset": page * 20})
        rows = _rows(data, "plugins")
        return [map_jetbrains(x, category) for x in rows], len(rows) == 20
    return _walk("JetBrains Marketplace", "plugins.jetbrains.com", words, fetch)


def map_jetbrains(p: dict[str, Any], category: str) -> dict[str, Any] | None:
    name, about, link = p.get("name"), _text(p.get("preview")), str(p.get("link") or "")
    if not name or not link.startswith("/plugin/") or not _AI_WORDS.search(f"{name} {about}"):
        return None
    url = f"https://plugins.jetbrains.com{link}"
    price = {"FREE": "free", "FREEMIUM": "freemium", "PAID": "paid"}.get(str(p.get("pricingModel")), "unknown")
    return _record("jetbrains", str(p.get("xmlId") or p.get("id")), name, category, url, website_url=url, summary=about,
                   subcategories=["IDE plugins"], publisher=(p.get("vendor") or {}).get("name"), pricing=price,
                   attributes={"host": ["jetbrains"]} if category == "plugins" else {},
                   tags=["jetbrains", *(str(t).lower() for t in p.get("tags") or [])][:12],
                   popularity=int(p.get("downloads") or 0))


def _wordpress(tags: list[str], category: str) -> Feed:
    async def fetch(client: httpx.AsyncClient, tag: str, q: str, page: int) -> Rows:
        data, _ = await _json(client, "WordPress", "https://api.wordpress.org/plugins/info/1.2/", {
            "action": "query_plugins", "request[tag]": tag, "request[per_page]": 30, "request[page]": page + 1,
            "request[fields][sections]": 0, "request[fields][description]": 0, **({"request[search]": q} if q else {})})
        rows = _rows(data, "plugins")
        return [map_wordpress(x, category) for x in rows], len(rows) == 30
    return _walk("WordPress", "api.wordpress.org", tags, fetch)


def map_wordpress(p: dict[str, Any], category: str) -> dict[str, Any] | None:
    slug, name, about = p.get("slug"), _text(p.get("name"), 200), _text(p.get("short_description"))
    if not slug or not _AI_WORDS.search(f"{name} {about}"):
        return None
    url = f"https://wordpress.org/plugins/{slug}/"
    tags = p.get("tags") if isinstance(p.get("tags"), dict) else {}
    return _record("wordpress", slug, name, category, url, website_url=url, summary=about, version=p.get("version"),
                   publisher=_text(p.get("author"), 100) or None, download_url=_link(p.get("download_link")),
                   tags=["wordpress", *(str(t).lower() for t in tags.values())][:12],
                   popularity=int(p.get("active_installs") or 0), released_at=_when(p.get("added")))


def _firefox(words: list[str], category: str) -> Feed:
    async def fetch(client: httpx.AsyncClient, word: str, q: str, page: int) -> Rows:
        data, _ = await _json(client, "Firefox Add-ons", "https://addons.mozilla.org/api/v5/addons/search/", {
            "q": f"{word} {q}".strip()[:100], "type": "extension", "page_size": 25, "page": page + 1, "lang": "en-US"})
        return [map_firefox(x, category) for x in _rows(data, "results")], bool(data.get("next"))
    return _walk("Firefox Add-ons", "addons.mozilla.org", words, fetch)


def _local(value: Any) -> str:
    """Mozilla sends translated fields as a mapping of languages."""
    if isinstance(value, dict):
        value = value.get("en-US") or next((v for v in value.values() if isinstance(v, str)), "")
    return _text(value)


def map_firefox(a: dict[str, Any], category: str) -> dict[str, Any] | None:
    name, about, url = _local(a.get("name")), _local(a.get("summary")), _link(a.get("url"))
    if not name or not url or not a.get("slug") or not _AI_WORDS.search(f"{name} {about}"):
        return None
    return _record("firefox-addons", a["slug"], name, category, url, website_url=url, summary=about,
                   subcategories=["Browser extensions"], version=(a.get("current_version") or {}).get("version"),
                   publisher=next((_text(x.get("name"), 100) for x in a.get("authors") or [] if x.get("name")), None),
                   attributes={"host": ["firefox"]} if category == "plugins" else {},
                   tags=["firefox", *(str(c).lower() for c in a.get("categories") or [])][:12],
                   popularity=int(a.get("average_daily_users") or 0), released_at=_when(a.get("created")))


# -------------------------------------------------------- models, datasets --
MS_TASKS = {"text-generation": "chat", "image-text-to-text": "vision", "text-to-image-synthesis": "image-generation",
            "text-to-image": "image-generation", "text-to-video-synthesis": "video-generation",
            "auto-speech-recognition": "stt", "text-to-speech": "tts", "translation": "translation",
            "sentence-embedding": "embedding", "text-ranking": "reranking", "text-classification": "classification"}


def _modelscope(kind: str) -> Feed:
    category = kind

    async def fetch(client: httpx.AsyncClient, _: str, q: str, page: int) -> Rows:
        data, _resp = await _json(client, "ModelScope", f"https://modelscope.cn/openapi/v1/{kind}", {
            "page_size": 50, "page_number": page + 1, "sort": "downloads", **({"search": q} if q else {})})
        rows = _rows(data, "data", kind)
        return [map_modelscope(x, category) for x in rows], len(rows) == 50
    return _walk("ModelScope", "modelscope.cn", [""], fetch)


def map_modelscope(m: dict[str, Any], category: str) -> dict[str, Any] | None:
    mid = m.get("id")
    if not mid or "/" not in mid or m.get("private"):
        return None
    org, _, short = mid.partition("/")
    tasks = [str(t) for t in m.get("tasks") or []]
    what = f"{tasks[0].replace('-', ' ')} {category[:-1]}" if tasks else category[:-1]
    attrs: dict[str, Any] = {}
    if category == "models":
        attrs["availability"] = ["open-weight"]
        if known := sorted({MS_TASKS[t] for t in tasks if t in MS_TASKS}):
            attrs["tasks"] = known
        if isinstance(m.get("params"), int) and m["params"] > 0:
            attrs["parameters_b"] = round(m["params"] / 1e9, 3 if m["params"] < 1e9 else 1)
    if m.get("gated"):
        attrs["gated"] = True
    lic, url = m.get("license"), f"https://modelscope.cn/{category}/{mid}"
    return _record("modelscope" if category == "models" else "modelscope-datasets", mid, short, category, url,
                   website_url=url, summary=f"{what[:1].upper()}{what[1:]} published by {org} on ModelScope.",
                   description=_text(m.get("description"), 2000) or None, publisher=org, pricing="free",
                   subcategories=["Domain-specific" if category == "models" else "Community"],
                   license=_licence(lic), attributes=attrs,
                   tags=["modelscope", *tasks][:12], popularity=int(m.get("downloads") or 0),
                   released_at=_when(m.get("created_at")))


def _openrouter(words: list[str], category: str) -> Feed:
    async def fetch(client: httpx.AsyncClient, _: str, q: str, page: int) -> Rows:
        data = await _all_at_once(client, "OpenRouter", "https://openrouter.ai/api/v1/models")
        rows, more = _slice(_rows(data, "data"), q, page)
        return [map_hosted_model(x) for x in rows], more
    return _walk("OpenRouter", "openrouter.ai", words, fetch)


def map_hosted_model(m: dict[str, Any]) -> dict[str, Any] | None:
    mid = m.get("id")
    if not mid or "/" not in mid or ":" in mid or not m.get("name"):
        return None  # ":free" and similar are variants of a model that is listed already
    maker, _, title = str(m["name"]).partition(": ")
    hf, arch = m.get("hugging_face_id"), m.get("architecture") or {}
    open_weight = bool(hf) or bool(m.get("is_open_weight"))
    kinds = {"text", "image", "audio", "video"}
    attrs: dict[str, Any] = {"availability": ["hosted", "open-weight"] if open_weight else ["hosted"],
                             "modalities": sorted(kinds & {*(arch.get("input_modalities") or []),
                                                           *(arch.get("output_modalities") or [])})}
    if hf:
        attrs["hf_id"] = hf
    if isinstance(m.get("context_length"), int):
        attrs["context_window"] = m["context_length"]
    if "tools" in (m.get("supported_parameters") or []):
        attrs["tool_calling"] = True
    url = f"https://openrouter.ai/{mid}"
    about = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", str(m.get("description") or ""))
    return _record("openrouter", mid, title or maker, "models", url, website_url=url, summary=_text(about),
                   subcategories=["Large language models"], publisher=maker if title else mid.split("/")[0],
                   pricing="usage-based", attributes=attrs, tags=["hosted api"],
                   released_at=_millis((m.get("created") or 0) * 1000))


def _zenodo(words: list[str], category: str) -> Feed:
    async def fetch(client: httpx.AsyncClient, word: str, q: str, page: int) -> Rows:
        data, _ = await _json(client, "Zenodo", "https://zenodo.org/api/records", {
            "q": f'"{word}" {q}'.strip(), "type": "dataset", "size": 25, "page": page + 1, "sort": "mostviewed"})
        rows = _rows(data, "hits", "hits")
        return [map_zenodo(x, category) for x in rows], len(rows) == 25 and page < 398  # it stops at 10,000
    return _walk("Zenodo", "zenodo.org", words, fetch)


def map_zenodo(x: dict[str, Any], category: str) -> dict[str, Any] | None:
    meta, rid = x.get("metadata") or {}, x.get("conceptrecid") or x.get("id")
    if not rid or not x.get("title") or meta.get("access_right") != "open":
        return None
    url = f"https://zenodo.org/records/{x.get('id')}"
    lic = (meta.get("license") or {}).get("id")
    people = [c["name"] for c in meta.get("creators") or [] if isinstance(c, dict) and c.get("name")]
    return _record("zenodo", str(rid), x["title"], category, url, website_url=url, pricing="free",
                   summary=_text(meta.get("description")), license=_licence(lic),
                   publisher="; ".join(people[:3])[:200] or None, attributes={"access": "open"},
                   tags=[t for k in meta.get("keywords") or [] if 0 < len(t := str(k).lower().strip()) <= 40][:12],
                   popularity=int((x.get("stats") or {}).get("downloads") or 0),
                   released_at=_when(meta.get("publication_date")))


# ----------------------------------------------- lists published as one file --
FILE_SECONDS = 6 * 3600  # these are several megabytes and change slowly


def _file(source: str, host: str, url: str, slim: Callable[[Any], list[dict[str, Any]]],
          mapper: Callable[[dict[str, Any], str], dict[str, Any] | None]) -> Callable[[list[str], str], Feed]:
    def make(words: list[str], category: str) -> Feed:
        async def fetch(client: httpx.AsyncClient, _: str, q: str, page: int) -> Rows:
            rows, more = _slice(_rows(await _all_at_once(client, source, url, slim, FILE_SECONDS)), q, page)
            return [mapper(x, category) for x in rows], more
        return _walk(source, host, words, fetch)
    return make


def slim_providers(data: dict[str, Any]) -> list[dict[str, Any]]:
    rows = []
    for p in data.values():
        models = p.get("models") or {}
        rows.append({"id": p.get("id"), "name": p.get("name"), "doc": p.get("doc"), "npm": p.get("npm"),
                     "api": p.get("api"), "count": len(models), "open": sum(bool(m.get("open_weights")) for m in models.values()),
                     "description": " ".join(str(m.get("name")) for m in models.values())[:2000]})  # searched, not shown
    return sorted(rows, key=lambda p: -p["count"])


def map_provider(p: dict[str, Any], category: str) -> dict[str, Any] | None:
    pid, n, doc = p.get("id"), int(p.get("count") or 0), _link(p.get("doc"))
    if not pid or not p.get("name") or not n:
        return None
    url = f"https://models.dev/providers/{pid}"
    compatible = p.get("npm") == "@ai-sdk/openai-compatible"
    return _record("models-dev", pid, p["name"], category, url, docs_url=doc, api_url=_link(p.get("api")),
                   website_url=doc or url, publisher=p["name"], subcategories=["Model APIs"], popularity=n,
                   summary=f"Serves {n} model{'s' if n != 1 else ''} through an API"
                           + (f", {p['open']} of them with open weights" if p.get("open") else "")
                           + (". Works with OpenAI-compatible clients." if compatible else "."),
                   attributes={"openai_compatible": True} if compatible else {}, tags=["model api"])


def slim_cline(data: Any) -> list[dict[str, Any]]:
    return sorted(_rows(data), key=lambda x: -int(x.get("downloadCount") or 0))


def map_cline(x: dict[str, Any], category: str) -> dict[str, Any] | None:
    link = _link(x.get("githubUrl"))
    if not link or not x.get("mcpId") or not x.get("name"):
        return None
    repo = None if "/tree/" in link else _repo(link)  # one repository can hold many servers, each its own listing
    return _record("cline", x["mcpId"], x["name"], category, link, repo_url=repo, website_url=None if repo else link, summary=_text(x.get("description")),
                   publisher=x.get("author"), tags=[str(t).lower() for t in x.get("tags") or []][:12],
                   popularity=int(x.get("downloadCount") or 0), released_at=_when(x.get("createdAt")))


def slim_hacs(data: dict[str, Any]) -> list[dict[str, Any]]:
    keep = ("full_name", "description", "stargazers_count", "last_version", "topics")
    rows = [{"name": x.get("manifest_name"), **{k: x.get(k) for k in keep}} for x in data.values()
            if _AI_WORDS.search(f"{x.get('manifest_name')} {x.get('description')}")]
    return sorted(rows, key=lambda x: -int(x["stargazers_count"] or 0))


def map_hacs(x: dict[str, Any], category: str) -> dict[str, Any] | None:
    full = x.get("full_name")
    if not full or "/" not in full or not x.get("description"):
        return None
    url = f"https://github.com/{full}"
    return _record("home-assistant", full, x.get("name") or full.split("/")[1], category, url, repo_url=url,
                   subcategories=["Automation"], summary=_text(x["description"]), publisher=full.split("/")[0],
                   version=x.get("last_version"), popularity=int(x.get("stargazers_count") or 0),
                   tags=["home assistant", *(str(t).lower() for t in x.get("topics") or [])][:12])


def slim_obsidian(data: Any) -> list[dict[str, Any]]:
    return [x for x in _rows(data) if _AI_WORDS.search(f"{x.get('name')} {x.get('description')}")]


def map_obsidian(x: dict[str, Any], category: str) -> dict[str, Any] | None:
    pid, repo = x.get("id"), x.get("repo")
    if not pid or not repo or not x.get("name"):
        return None
    url = f"https://obsidian.md/plugins?id={pid}"
    return _record("obsidian", pid, f"{x['name']} for Obsidian", category, url, website_url=url,
                   repo_url=_repo(f"https://github.com/{repo}"), summary=_text(x.get("description")),
                   subcategories=["AI app plugins"], publisher=x.get("author"),
                   attributes={"host": ["other"]} if category == "plugins" else {}, tags=["obsidian"])


# --------------------------------------------- Python, R, Terraform, ComfyUI --
def _conda(words: list[str], category: str) -> Feed:
    """conda-forge packages. The search returns every owner at once; the community channel is the maintained one."""
    async def fetch(client: httpx.AsyncClient, word: str, q: str, page: int) -> Rows:
        data, _ = await _json(client, "conda-forge", "https://api.anaconda.org/search", {"name": word})
        return [map_conda(x, category) for x in _rows(data) if x.get("owner") == "conda-forge"], False
    return _walk("conda-forge", "api.anaconda.org", words, fetch)


def map_conda(p: dict[str, Any], category: str) -> dict[str, Any] | None:
    name, about = p.get("name"), _text(p.get("summary"))
    if not name or not about:
        return None
    home = p.get("home")
    repo = _repo(p.get("dev_url")) or _repo(home)
    return _record("conda-forge", name, name, category, f"https://anaconda.org/conda-forge/{name}", summary=about,
                   repo_url=repo, website_url=_link(home) if not _repo(home) else None, docs_url=_link(p.get("doc_url")),
                   publisher=repo.split("/")[3] if repo else None, package={"conda": name}, pricing="free",
                   install=f"conda install -c conda-forge {name}", version=p.get("latest_version"),
                   license=_licence(p.get("license")), tags=["python"])


def _r_universe(words: list[str], category: str) -> Feed:
    async def fetch(client: httpx.AsyncClient, word: str, q: str, page: int) -> Rows:
        data, _ = await _json(client, "R-universe", "https://r-universe.dev/api/search", {
            "q": f"{word} {q}".strip(), "limit": 50, "skip": page * 50})
        rows = _rows(data, "results")
        return [map_r(x, category) for x in rows], len(rows) == 50
    return _walk("R-universe", "r-universe.dev", words, fetch)


def map_r(p: dict[str, Any], category: str) -> dict[str, Any] | None:
    name, user = p.get("Package"), p.get("_user")
    if not name or not user or not p.get("Title"):
        return None
    url = f"https://{user}.r-universe.dev/{name}"
    return _record("r-universe", name, name, category, url, website_url=url, summary=_text(p["Title"]),
                   description=_text(p.get("Description"), 2000) or None, publisher=(p.get("maintainer") or {}).get("name"),
                   package={"r": name}, pricing="free", tags=["r"], popularity=int(p.get("stars") or 0))


def _terraform(words: list[str], category: str) -> Feed:
    async def fetch(client: httpx.AsyncClient, word: str, q: str, page: int) -> Rows:
        data, _ = await _json(client, "Terraform Registry", "https://registry.terraform.io/v1/modules/search", {
            "q": f"{word} {q}".strip(), "limit": 50, "offset": page * 50})
        return [map_terraform(x, category) for x in _rows(data, "modules")], bool((data.get("meta") or {}).get("next_offset"))
    return _walk("Terraform Registry", "registry.terraform.io", words, fetch)


def map_terraform(m: dict[str, Any], category: str) -> dict[str, Any] | None:
    parts = [m.get(k) for k in ("namespace", "name", "provider")]
    downloads = int(m.get("downloads") or 0)
    if not all(parts) or not m.get("description") or downloads < 100:
        return None
    mid = "/".join(parts)
    url = f"https://registry.terraform.io/modules/{mid}"
    return _record("terraform", mid, f"{m['name']} Terraform module for {m['provider']}", category, url, website_url=url,
                   repo_url=_repo(m.get("source")), summary=_text(m["description"]), publisher=m["namespace"],
                   version=m.get("version"), tags=["terraform", str(m["provider"]).lower()], popularity=downloads,
                   released_at=_when(m.get("published_at")))


def _comfy(words: list[str], category: str) -> Feed:
    async def fetch(client: httpx.AsyncClient, _: str, q: str, page: int) -> Rows:
        base = "https://api.comfy.org/nodes"
        data, _resp = await _json(client, "ComfyUI Registry", f"{base}/search" if q else base, {
            "limit": 50, "page": page + 1, **({"search": q} if q else {})})
        rows = _rows(data, "nodes")
        return [map_comfy(x, category) for x in rows], len(rows) == 50
    return _walk("ComfyUI Registry", "api.comfy.org", words, fetch)


def map_comfy(n: dict[str, Any], category: str) -> dict[str, Any] | None:
    nid, downloads = n.get("id"), int(n.get("downloads") or 0)
    if not nid or not n.get("description") or downloads < 500 or n.get("status") not in (None, "NodeStatusActive"):
        return None  # undescribed and hardly used packs are mostly experiments
    url = f"https://registry.comfy.org/nodes/{nid}"
    return _record("comfyui", nid, n.get("name") or nid, category, url, website_url=url, repo_url=_repo(n.get("repository")),
                   summary=_text(n["description"]), publisher=(n.get("publisher") or {}).get("name"), pricing="free",
                   version=(n.get("latest_version") or {}).get("version"), tags=["comfyui", "custom nodes"],
                   popularity=downloads, released_at=_when(n.get("created_at")))


MAKERS: dict[str, Callable[[list[str], str], Feed]] = {
    "claw": _claw, "pieces": _pieces, "nodes": _nodes, "nuget": _nuget, "packagist": _packagist, "gems": _gems,
    "hex": _hex, "docker": _docker, "docker_ns": _docker_namespace, "helm": _helm, "jetbrains": _jetbrains,
    "wp": _wordpress, "firefox": _firefox, "ms": lambda _, c: _modelscope("models"),
    "msd": lambda _, c: _modelscope("datasets"), "or": _openrouter, "zenodo": _zenodo,
    "conda": _conda, "rlang": _r_universe, "terraform": _terraform, "comfy": _comfy,
    "modelsdev": _file("models.dev", "models.dev", "https://models.dev/api.json", slim_providers, map_provider),
    "cline": _file("Cline Marketplace", "api.cline.bot", "https://api.cline.bot/v1/mcp/marketplace", slim_cline, map_cline),
    "hacs": _file("Home Assistant (HACS)", "data-v2.hacs.xyz", "https://data-v2.hacs.xyz/integration/data.json", slim_hacs,
                  map_hacs),
    "obsidian": _file("Obsidian", "raw.githubusercontent.com",
                      "https://raw.githubusercontent.com/obsidianmd/obsidian-releases/HEAD/community-plugins.json",
                      slim_obsidian, map_obsidian),
}


def feeds(category: str) -> dict[str, Feed]:
    return {key: MAKERS[key](words, category) for key, words in LOOKUPS.get(category, {}).items()}


# Without a category, the broadest list of each registry.
EVERYTHING = (("skills", "claw"), ("integrations", "pieces"), ("integrations", "nodes"), ("models", "ms"),
              ("models", "or"), ("datasets", "zenodo"), ("mcp-servers", "docker_ns"), ("plugins", "wp"),
              ("plugins", "jetbrains"), ("plugins", "firefox"), ("tools", "packagist"), ("tools", "nuget"),
              ("local-inference", "docker"), ("local-inference", "helm"), ("providers", "modelsdev"),
              ("workflows", "comfy"), ("integrations", "hacs"), ("plugins", "obsidian"))


def everything() -> dict[str, Feed]:
    return {key: MAKERS[key](LOOKUPS[category][key], category) for category, key in EVERYTHING}


