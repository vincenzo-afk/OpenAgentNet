"""Gather more listings from public sources while someone scrolls.

A list first shows what the catalogue holds. When that runs out the website asks
for the next *live* batch: a few sources are read side by side, one page each,
and the cursor remembers where every source stopped. Only documented public
APIs are read. Pages are cached, so many visitors cost a source one request, and
a source that says "slow down" is left alone until the time it asked for.
"""

from __future__ import annotations

import asyncio
import base64
import json
import logging
import re
import time
from collections import OrderedDict
from collections.abc import AsyncIterator, Awaitable, Callable, Container
from dataclasses import dataclass
from typing import Any
from urllib.parse import parse_qs, urlparse

import httpx

from app.catalogue import live_words
from app.catalogue.connectors import (
    USER_AGENT, GitHubTopics, HuggingFaceDatasets, HuggingFaceModels, MCPRegistry, NpmPackages,
    SourceUnavailable, _parse_dt, rate_limit_wait,
)
from app.catalogue.identity import normalize_url, slugify
from app.catalogue.taxonomy import BY_SLUG, COLUMN_FACETS

log = logging.getLogger(__name__)
PER_ROUND = 4  # sources read side by side
CACHE_SECONDS, CACHE_SIZE = 900, 600
Page = tuple[list[dict[str, Any]], Any]  # records, token of the next page (None at the end)


class RateLimited(SourceUnavailable):
    def __init__(self, source: str, wait: float):
        super().__init__(f"{source}: rate limited for {wait:.0f}s")
        self.wait = wait


@dataclass(frozen=True)
class Feed:
    source: str  # shown to the reader
    host: str  # what a rate limit applies to
    read: Callable[[httpx.AsyncClient, str, Any], Awaitable[Page]]


# What to look for per category. gh/gl: repository topics, npm/crates: package keywords, spaces/vsx: search words.
LOOKUPS: dict[str, dict[str, list[str]]] = {
    "models": {},
    "datasets": {"gh": ["dataset topic:machine-learning", "datasets topic:ai"]},
    "agents": {"gh": ["ai-agents", "ai-agent", "autonomous-agents", "llm-agent", "agentic-ai", "chatbot topic:llm"],
               "npm": ["ai-agent", "ai-agents"], "spaces": ["agent", "assistant"], "gl": ["ai-agents", "chatbot"],
               "crates": ["ai-agent"], "apify": ["AGENTS"]},
    "browsers": {"gh": ["browser-automation topic:ai", "browser-agent", "browser-use", "web-agent",
                        "browser-automation"], "npm": ["browser-automation"], "spaces": ["browser"],
                 "gl": ["browser-automation"]},
    "mcp-servers": {"gh": ["mcp-server", "mcp-servers", "model-context-protocol"], "npm": ["mcp-server", "mcp"],
                    "spaces": ["filter:mcp-server"], "gl": ["mcp-server", "mcp"], "crates": ["mcp"],
                    "apify": ["MCP_SERVERS"]},
    "tools": {"gh": ["ai-tools", "llm-tools", "ocr topic:ai", "web-scraping topic:ai", "openai"],
              "npm": ["ai-tools", "openai"], "spaces": ["tool", "ocr"], "gl": ["ai", "llm"], "crates": ["openai"],
              "apify": ["AI", "AUTOMATION", "DEVELOPER_TOOLS"]},
    "skills": {"gh": ["agent-skills", "claude-skills", "claude-code-skills", "codex-skills"],
               "npm": ["agent-skills", "claude-skills"], "vsx": ["agent skills"]},
    "workflows": {"gh": ["n8n-workflows", "n8n-template", "ai-workflow", "ai-automation", "comfyui-workflow",
                         "workflow-automation topic:ai", "n8n"], "npm": ["n8n-community-node-package"],
                  "spaces": ["workflow"], "gl": ["n8n", "workflow-automation"]},
    "coding-agents": {"gh": ["ai-coding-assistant", "coding-agent", "ai-coding", "code-generation topic:llm",
                             "claude-code"], "npm": ["coding-agent", "claude-code"], "vsx": ["coding agent", "copilot"],
                      "spaces": ["coder"]},
    "frameworks": {"gh": ["agent-framework", "multi-agent-systems", "langchain", "llm-framework", "multi-agent"],
                   "npm": ["agent-framework", "langchain"], "crates": ["llm-framework"], "gl": ["langchain"]},
    "sdks": {"gh": ["ai-sdk", "openai-api topic:sdk", "llm topic:sdk", "openai-client"], "npm": ["ai-sdk", "llm"],
             "crates": ["llm", "openai"], "gl": ["openai-api"]},
    "orchestration": {"gh": ["agent-orchestration", "a2a-protocol", "ai-orchestration", "llm-orchestration",
                             "agent-swarm"], "npm": ["a2a", "orchestration ai"]},
    "low-code": {"gh": ["low-code topic:ai", "no-code topic:ai", "ai-app-builder", "low-code topic:llm"],
                 "npm": ["ai-builder", "no-code"], "spaces": ["builder"]},
    "integrations": {"gh": ["integrations topic:ai", "ai-integration", "slack-bot topic:ai", "discord-bot topic:ai",
                            "telegram-bot topic:ai", "home-assistant topic:ai"], "npm": ["ai-integration"],
                     "apify": ["INTEGRATIONS"]},
    "tooling": {"gh": ["fine-tuning", "mlops", "lora", "model-training", "llm-training", "synthetic-data"],
                "npm": ["mlops"], "spaces": ["fine-tune", "trainer"], "gl": ["mlops"]},
    "plugins": {"gh": ["claude-code-plugin", "vscode-extension topic:ai", "chatgpt-plugin", "obsidian-plugin topic:ai",
                       "chrome-extension topic:ai", "neovim-plugin topic:ai"], "npm": ["claude-code-plugin"],
                "vsx": ["ai", "llm"]},
    "skill-packaging": {"gh": ["agent-skills topic:cli", "skills-manager", "claude-skills topic:cli",
                               "skill-md", "agent-skills topic:package-manager", "skills-cli", "skill-manager",
                               "claude-code-marketplace", "agents-md", "skills-marketplace"],
                        "npm": ["skills", "skill", "agent-skill", "claude-skill", "agents-md"]},
    "harness": {"gh": ["agent-harness", "sandbox topic:ai-agents", "agent-runtime", "agent-sandbox",
                       "code-execution topic:ai"], "npm": ["agent-harness", "agent-runtime"]},
    "local-inference": {"gh": ["local-llm", "llm-inference", "ollama", "llama-cpp", "gguf", "on-device-ai"],
                        "npm": ["ollama", "local-llm"], "crates": ["llm-inference", "ollama"], "gl": ["ollama"],
                        "spaces": ["gguf"]},
    "vector-databases": {"gh": ["vector-database", "vector-search", "similarity-search", "embeddings topic:database",
                                "pgvector", "semantic-search", "qdrant", "milvus", "chromadb", "faiss", "weaviate"],
                         "npm": ["vector-database", "vector-search", "semantic-search", "pgvector"], "crates": ["vector-database"],
                         "gl": ["vector-database"]},
    "rag": {"gh": ["retrieval-augmented-generation", "rag", "graphrag", "rag-chatbot", "agentic-rag"],
            "npm": ["rag", "embeddings", "document-loader"], "spaces": ["rag", "document question"], "crates": ["rag"],
            "gl": ["rag"]},
    "evaluation": {"gh": ["llm-evaluation", "llm-eval", "llm-benchmark", "benchmark topic:llm", "ai-evaluation"],
                   "npm": ["llm-evaluation", "evals"], "spaces": ["leaderboard", "benchmark", "arena", "evaluation"]},
    "observability": {"gh": ["llm-observability", "llmops", "ai-observability", "llm-monitoring",
                             "observability topic:llm", "langfuse", "opentelemetry topic:llm", "token-usage",
                             "cost-tracking topic:llm", "agent-observability"],
                      "npm": ["llm-observability", "llmops", "langfuse", "ai-observability", "token-counter"]},
    "security": {"gh": ["prompt-injection", "llm-security", "guardrails", "ai-security", "ai-safety",
                        "red-teaming topic:llm"], "npm": ["guardrails", "prompt-injection"], "spaces": ["guard"],
                 "gl": ["ai-security"]},
    "providers": {"gh": ["llm-gateway", "llm-proxy", "openrouter", "ai-gateway", "llm-api"],
                  "npm": ["llm-gateway", "openrouter"]},
    "compute": {"gh": ["distributed-training", "gpu topic:llm", "gpu-computing topic:deep-learning", "cuda topic:ai",
                       "gpu-cluster", "ai-infrastructure", "model-serving", "gpu-scheduling", "tpu", "slurm topic:gpu",
                       "kubernetes topic:gpu", "deepspeed", "serverless topic:gpu", "hpc topic:deep-learning"]},
    "research": {"gh": ["paper topic:llm", "research topic:llm", "deep-research", "awesome topic:llm",
                        "paper topic:deep-learning", "paper-implementations", "arxiv", "papers-with-code", "neurips", "iclr",
                        "cvpr", "icml", "acl topic:nlp", "literature-review topic:ai", "ai-scientist"],
                 "npm": ["arxiv", "deep-research"], "spaces": ["paper", "research", "arxiv"]},
    "ui": {"gh": ["chat-ui", "generative-ui", "chatgpt-ui", "ai-chat", "llm-ui", "chat-interface"],
           "npm": ["generative-ui", "ai-chat", "chat-ui"], "spaces": ["chat"]},
    "memory": {"gh": ["agent-memory", "ai-memory", "llm-memory", "long-term-memory topic:llm",
                      "knowledge-graph topic:llm", "context-engineering", "persistent-memory", "mem0",
                      "second-brain topic:ai"], "npm": ["agent-memory", "ai-memory", "llm-memory", "knowledge-graph"],
               "crates": ["agent-memory"], "gl": ["knowledge-graph"], "spaces": ["memory"]},
    "voice": {"gh": ["speech-recognition", "text-to-speech", "voice-ai", "voice-assistant", "voice-cloning",
                     "speech-to-text"], "npm": ["speech-recognition", "text-to-speech"], "spaces": ["tts", "voice",
                                                                                                    "speech"],
              "crates": ["text-to-speech"], "gl": ["speech-recognition", "text-to-speech"]},
}

live_words.add(LOOKUPS, {"gh", "npm", "gl", "crates", "vsx", "find"})

_blocked: dict[str, float] = {}  # host -> monotonic time when it may be asked again
_cache: OrderedDict[tuple, tuple[float, Page]] = OrderedDict()


async def _get(client: httpx.AsyncClient, source: str, url: str, params: dict[str, Any] | None) -> httpx.Response:
    """``params`` of None leaves the address as it is; an empty dict would drop a query written into it."""
    try:
        resp = await client.get(url, params=params)
    except httpx.HTTPError as exc:
        raise SourceUnavailable(f"{source}: {exc.__class__.__name__}") from exc
    if (wait := rate_limit_wait(resp)) is not None:
        raise RateLimited(source, wait)
    if resp.status_code >= 400:
        raise SourceUnavailable(f"{source}: HTTP {resp.status_code}")
    return resp


async def _json(client: httpx.AsyncClient, source: str, url: str,
                params: dict[str, Any] | None) -> tuple[Any, httpx.Response]:
    resp = await _get(client, source, url, params)
    try:
        return resp.json(), resp
    except ValueError as exc:
        raise SourceUnavailable(f"{source}: response was not JSON") from exc


def _rows(data: Any, *path: str) -> list[dict[str, Any]]:
    for key in path:
        data = data.get(key) if isinstance(data, dict) else None
    if not isinstance(data, list):
        raise SourceUnavailable("unexpected response shape")
    return [x for x in data if isinstance(x, dict)]


def _kept(rows: list[Any]) -> list[dict[str, Any]]:
    return [r for r in rows if r]


# ---------------------------------------------------------------- sources --
def _hub(kind: str, term: str = "", category: str = "") -> Feed:
    """Hugging Face pages carry the next cursor in the Link header."""
    async def read(client: httpx.AsyncClient, q: str, token: Any) -> Page:
        params: dict[str, Any] = {"sort": "likes" if kind == "spaces" else "downloads", "direction": "-1", "limit": 40}
        words = q
        if term.startswith("filter:"):
            params["filter"] = term[7:]
        elif term and not q:
            words = term
        if words:
            params["search"] = words
        if kind == "models":
            params["expand[]"] = list(HuggingFaceModels.EXPAND)
        elif kind == "spaces":
            params["full"] = "true"
        if token:
            params["cursor"] = str(token)
        data, resp = await _json(client, "Hugging Face", f"https://huggingface.co/api/{kind}", params)
        mapper = {"models": HuggingFaceModels.map, "datasets": HuggingFaceDatasets.map,
                  "spaces": lambda x: map_space(x, category)}[kind]
        nxt = resp.links.get("next", {}).get("url")
        cursor = parse_qs(urlparse(nxt).query).get("cursor", [None])[0] if nxt else None
        rows = _rows(data)
        if kind == "spaces" and words == term:  # the search also matches account names; the app itself must fit
            rows = [x for x in rows if term in f"{x.get('id', '').split('/')[-1]} {x.get('cardData') or ''}".lower()]
        return _kept([mapper(x) for x in rows]), cursor
    return Feed("Hugging Face", "huggingface.co", read)


SIZES = ("min:130B", "min:70B,max:130B", "min:30B,max:70B", "min:14B,max:30B")


async def _by_size(client: httpx.AsyncClient, q: str, token: Any) -> Page:
    """Hugging Face models by size: the most downloaded ones overall are nearly all small."""
    k, cursor = token if isinstance(token, list) and len(token) == 2 else (0, None)
    params: dict[str, Any] = {"sort": "downloads", "direction": "-1", "limit": 100, "num_parameters": SIZES[int(k) % len(SIZES)],
                              "expand[]": list(HuggingFaceModels.EXPAND)}
    if q:
        params["search"] = q
    if cursor:
        params["cursor"] = str(cursor)
    data, resp = await _json(client, "Hugging Face", "https://huggingface.co/api/models", params)
    nxt = resp.links.get("next", {}).get("url")
    after = parse_qs(urlparse(nxt).query).get("cursor", [None])[0] if nxt else None
    rows = _kept([HuggingFaceModels.map(x) for x in _rows(data)])
    return rows, [k, after] if after else [k + 1, None] if k + 1 < len(SIZES) else None


def map_space(item: dict[str, Any], category: str) -> dict[str, Any] | None:
    sid, state = item.get("id"), (item.get("runtime") or {}).get("stage")
    if not sid or "/" not in sid or item.get("private") or state in ("BUILD_ERROR", "RUNTIME_ERROR", "CONFIG_ERROR"):
        return None
    data = item.get("cardData") if isinstance(item.get("cardData"), dict) else {}
    org, _, short = sid.partition("/")
    lic = data.get("license")
    return {
        "name": str(data.get("title") or short)[:200], "slug": "hfs-" + slugify(sid), "resource_type": category,
        "categories": [category], "subcategories": ["Hosted demos"],
        "summary": str(data.get("short_description") or f"App published by {org} on Hugging Face Spaces.")[:500],
        "publisher": org, "website_url": f"https://huggingface.co/spaces/{sid}",
        "license": lic.lower() if isinstance(lic, str) else None, "pricing": "free",
        "tags": [t.lower() for t in item.get("tags") or [] if isinstance(t, str) and ":" not in t][:12],
        "attributes": {}, "popularity": int(item.get("likes") or 0), "released_at": _parse_dt(item.get("createdAt")),
        "source": "huggingface-spaces", "source_id": sid, "source_url": f"https://huggingface.co/spaces/{sid}",
        "information_status": "extracted",
    }


def _find(asks: list[str], category: str) -> Feed:
    """Hugging Face apps by what they do: it compares the words with a description of each app, not with its name."""
    async def read(client: httpx.AsyncClient, q: str, token: Any) -> Page:
        n = int(token or 0)
        words = q or (asks[n] if n < len(asks) else "")
        if not words:
            return [], None
        data, _ = await _json(client, "Hugging Face", "https://huggingface.co/api/spaces/semantic-search", {"q": words, "limit": 30, "includeNonRunning": "true"})
        return _kept([map_found_space(x, category) for x in _rows(data)]), n + 1 if not q and n + 1 < len(asks) else None
    return Feed("Hugging Face", "huggingface.co", read)


def map_found_space(x: dict[str, Any], category: str) -> dict[str, Any] | None:
    """Only close matches that somebody liked and that say what they do."""
    about = str(x.get("ai_short_description") or "")
    if float(x.get("semanticRelevancyScore") or 0) < 0.3 or not x.get("likes") or len(about) < 15:
        return None
    return map_space({**x, "cardData": {"title": x.get("title"), "short_description": about}}, category)


async def _mcp(client: httpx.AsyncClient, q: str, token: Any) -> Page:
    params: dict[str, Any] = {"limit": 100, "version": "latest"}  # without it, every old version is listed too
    if q:
        params["search"] = q
    if token:
        params["cursor"] = str(token)
    data, _ = await _json(client, "MCP Registry", MCPRegistry.API, params)
    meta = data.get("metadata") or {}
    return _kept([MCPRegistry.map(x) for x in _rows(data, "servers")]), meta.get("nextCursor") or meta.get("next_cursor")


GH_PAGE = 60


def _github(topics: list[str], category: str | None) -> Feed:
    """GitHub shows 1,000 results per search, so past that the search continues below the last star count."""
    async def read(client: httpx.AsyncClient, q: str, token: Any) -> Page:
        t, page, below = token if isinstance(token, list) and len(token) == 3 else (0, 1, None)
        t, page = int(t), int(page)
        if t >= len(topics):
            return [], None
        words = re.sub(r"[^\w\s.-]", " ", q)
        query = f"{words} topic:{topics[t]} archived:false" + (f" stars:<{int(below)}" if below is not None else "")
        data, _ = await _json(client, "GitHub", GitHubTopics.API, {
            "q": query.strip(), "sort": "stars", "order": "desc", "per_page": GH_PAGE, "page": page})
        rows = _rows(data, "items")
        place = None if category is None else (category, "Community")
        out = _kept([GitHubTopics.map(x, topics[t], place or place_repo(x)) for x in rows])
        if len(rows) < GH_PAGE:
            nxt: Any = [t + 1, 1, None] if t + 1 < len(topics) else None
        elif (page + 1) * GH_PAGE <= 1000:
            nxt = [t, page + 1, below]
        else:
            last = int(rows[-1].get("stargazers_count") or 0)
            nxt = [t, 1, last] if last > 0 else [t + 1, 1, None] if t + 1 < len(topics) else None
        return out, nxt
    return Feed("GitHub", "api.github.com", read)


def place_repo(repo: dict[str, Any]) -> tuple[str, str]:
    """The category a repository's own topics point to; AI tools when they are too general."""
    topics = set(repo.get("topics") or [])
    for category, look in LOOKUPS.items():
        if topics & {t for t in look.get("gh", []) if " " not in t}:
            return category, "Community"
    return "tools", "Community"


def _npm(keywords: list[str], category: str) -> Feed:
    async def read(client: httpx.AsyncClient, q: str, token: Any) -> Page:
        k, start = token if isinstance(token, list) and len(token) == 2 else (0, 0)
        k, start = int(k), int(start)
        if k >= len(keywords):
            return [], None
        data, _ = await _json(client, "npm", NpmPackages.API, {
            "text": f"keywords:{keywords[k]} {q}".strip(), "size": 40, "from": start, "popularity": 1.0})
        rows = _rows(data, "objects")
        out = _kept([NpmPackages.map(x, keywords[k], (category, "Community")) for x in rows])
        nxt = [k, start + 40] if len(rows) == 40 else [k + 1, 0] if k + 1 < len(keywords) else None
        return out, nxt
    return Feed("npm", "registry.npmjs.org", read)


def _gitlab(topics: list[str], category: str) -> Feed:
    async def read(client: httpx.AsyncClient, q: str, token: Any) -> Page:
        t, page = token if isinstance(token, list) and len(token) == 2 else (0, 1)
        t, page = int(t), int(page)
        if t >= len(topics):
            return [], None
        data, _ = await _json(client, "GitLab", "https://gitlab.com/api/v4/projects", {
            "topic": topics[t], "per_page": 40, "page": page, "order_by": "star_count", "archived": "false",
            **({"search": q} if q else {})})
        rows = _rows(data)
        nxt = [t, page + 1] if len(rows) == 40 else [t + 1, 1] if t + 1 < len(topics) else None
        return _kept([map_gitlab(x, category) for x in rows]), nxt
    return Feed("GitLab", "gitlab.com", read)


def map_gitlab(p: dict[str, Any], category: str) -> dict[str, Any] | None:
    path, url = p.get("path_with_namespace"), p.get("web_url")
    stars = int(p.get("star_count") or 0)
    if not path or not url or not p.get("description") or stars < 3:
        return None  # undescribed, unstarred projects are mostly personal experiments
    return {
        "name": p.get("name") or path.split("/")[-1], "slug": "gl-" + slugify(path), "resource_type": category,
        "categories": [category], "subcategories": ["Community"],
        "summary": " ".join(str(p["description"]).split())[:500], "publisher": path.split("/")[0], "repo_url": url,
        "pricing": "unknown", "tags": [str(t) for t in p.get("topics") or []][:12], "attributes": {},
        "popularity": stars, "released_at": _parse_dt(p.get("created_at")), "source": "gitlab",
        "source_id": path, "source_url": url, "information_status": "extracted",
    }


def _crates(words: list[str], category: str) -> Feed:
    async def read(client: httpx.AsyncClient, q: str, token: Any) -> Page:
        k, page = token if isinstance(token, list) and len(token) == 2 else (0, 1)
        k, page = int(k), int(page)
        if k >= len(words):
            return [], None
        data, _ = await _json(client, "crates.io", "https://crates.io/api/v1/crates", {
            "keyword": words[k], "per_page": 40, "page": page, "sort": "recent-downloads", **({"q": q} if q else {})})
        rows = _rows(data, "crates")
        nxt = [k, page + 1] if len(rows) == 40 else [k + 1, 1] if k + 1 < len(words) else None
        return _kept([map_crate(x, category) for x in rows]), nxt
    return Feed("crates.io", "crates.io", read)


def map_crate(c: dict[str, Any], category: str) -> dict[str, Any] | None:
    name = c.get("name")
    if not name or c.get("yanked") or not c.get("description"):
        return None
    repo = normalize_url(c["repository"]) if c.get("repository") else None
    home = c.get("homepage")
    return {
        "name": name, "slug": "crate-" + slugify(name), "resource_type": category, "categories": [category],
        "subcategories": ["Community"], "summary": " ".join(str(c["description"]).split())[:500],
        "publisher": repo.split("/")[3] if repo and repo.count("/") >= 4 else None, "repo_url": repo,
        "website_url": home if home and home.startswith("https://") and home != repo else None,
        "package": {"crates": name}, "install": f"cargo add {name}", "version": c.get("max_stable_version"),
        "pricing": "free", "tags": ["rust"], "attributes": {}, "popularity": int(c.get("recent_downloads") or 0),
        "released_at": _parse_dt(c.get("created_at")), "source": "crates", "source_id": name,
        "source_url": f"https://crates.io/crates/{name}", "information_status": "extracted",
    }


def _open_vsx(words: list[str], category: str) -> Feed:
    async def read(client: httpx.AsyncClient, q: str, token: Any) -> Page:
        k, start = token if isinstance(token, list) and len(token) == 2 else (0, 0)
        k, start = int(k), int(start)
        if k >= len(words):
            return [], None
        data, _ = await _json(client, "Open VSX", "https://open-vsx.org/api/-/search", {
            "query": f"{words[k]} {q}".strip(), "size": 40, "offset": start, "sortBy": "relevance"})
        rows = _rows(data, "extensions")
        nxt = [k, start + 40] if len(rows) == 40 else [k + 1, 0] if k + 1 < len(words) else None
        return _kept([map_extension(x, category) for x in rows]), nxt
    return Feed("Open VSX", "open-vsx.org", read)


_AI_WORDS = re.compile(r"\b(ai|llms?|gpt|claude|copilot|agents?|agentic|mcp|openai|gemini|ollama|codex|chatgpt)\b", re.I)


def map_extension(e: dict[str, Any], category: str) -> dict[str, Any] | None:
    ns, name = e.get("namespace"), e.get("name")
    title, text = e.get("displayName") or name, str(e.get("description") or "")
    if not ns or not name or e.get("deprecated") or not _AI_WORDS.search(f"{title} {text}"):
        return None
    url = f"https://open-vsx.org/extension/{ns}/{name}"
    return {
        "name": title, "slug": "vsx-" + slugify(f"{ns}-{name}"), "resource_type": category, "categories": [category],
        "subcategories": ["IDE plugins"], "summary": " ".join(text.split())[:500], "publisher": ns,
        "website_url": url, "version": e.get("version"), "pricing": "unknown", "tags": ["editor extension"],
        "attributes": {}, "popularity": int(e.get("downloadCount") or 0), "source": "open-vsx",
        "source_id": f"{ns}.{name}", "source_url": url, "information_status": "extracted",
    }


def _apify(groups: list[str], category: str) -> Feed:
    async def read(client: httpx.AsyncClient, q: str, token: Any) -> Page:
        k, start = token if isinstance(token, list) and len(token) == 2 else (0, 0)
        k, start = int(k), int(start)
        if k >= len(groups):
            return [], None
        data, _ = await _json(client, "Apify", "https://api.apify.com/v2/store", {
            "limit": 40, "offset": start, "category": groups[k], "sortBy": "popularity", **({"search": q} if q else {})})
        rows = _rows(data, "data", "items")
        nxt = [k, start + 40] if len(rows) == 40 else [k + 1, 0] if k + 1 < len(groups) else None
        return _kept([map_actor(x, category) for x in rows]), nxt
    return Feed("Apify", "api.apify.com", read)


def map_actor(a: dict[str, Any], category: str) -> dict[str, Any] | None:
    user, name = a.get("username"), a.get("name")
    if not user or not name or not a.get("title"):
        return None
    model = (a.get("currentPricingInfo") or {}).get("pricingModel")
    url = f"https://apify.com/{user}/{name}"
    return {
        "name": str(a["title"])[:200], "slug": "apify-" + slugify(f"{user}-{name}"), "resource_type": category,
        "categories": [category], "subcategories": ["Hosted automations"],
        "summary": " ".join(str(a.get("description") or "").split())[:500],
        "publisher": a.get("userFullName") or user, "website_url": url,
        "pricing": "free" if model == "FREE" else "paid" if model else "unknown",
        "tags": [str(c).lower().replace("_", " ") for c in a.get("categories") or []][:8], "attributes": {},
        "popularity": int((a.get("stats") or {}).get("totalUsers") or 0), "source": "apify",
        "source_id": f"{user}/{name}", "source_url": url, "information_status": "extracted",
    }


def feeds(category: str | None) -> dict[str, Feed]:
    from app.catalogue import live_lists as lists  # these two build on this module
    from app.catalogue import live_registries as registries

    if category is None:
        return {"gh": _github(["ai", "llm", "machine-learning", "openai"], None), "hf": _hub("models"),
                "mcp": Feed("MCP Registry", "registry.modelcontextprotocol.io", _mcp),
                "npm": _npm(["ai", "llm"], "sdks"),
                "sp": _hub("spaces", "ai", "tools"), "ds": _hub("datasets"),
                "ap": _apify(["AI", "AGENTS"], "tools"), "vsx": _open_vsx(["ai"], "plugins"),
                **registries.everything(), **lists.everything()}
    look, out = LOOKUPS.get(category, {}), {}
    if category == "models":
        out["hf"] = _hub("models")
    if category == "datasets":
        out["ds"] = _hub("datasets")
    if category == "mcp-servers":
        out["mcp"] = Feed("MCP Registry", "registry.modelcontextprotocol.io", _mcp)
    for key, make in (("gh", _github), ("npm", _npm), ("gl", _gitlab), ("crates", _crates), ("vsx", _open_vsx),
                      ("apify", _apify)):
        if look.get(key):
            out[key] = make(look[key], category)
    if look.get("find"):
        out["find"] = _find(look["find"], category)
    for i, term in enumerate(look.get("spaces", [])):
        out[f"sp{i}"] = _hub("spaces", term, category)
    return {**out, **registries.feeds(category), **lists.feeds(category)}


# ----------------------------------------------------------------- cursor --
def encode(state: dict[str, Any]) -> str:
    return base64.urlsafe_b64encode(json.dumps(state, separators=(",", ":")).encode()).decode().rstrip("=")


def decode(cursor: str, known: dict[str, Any]) -> dict[str, Any]:
    """The cursor comes back from the browser, so only known sources and simple values are accepted."""
    try:
        data = json.loads(base64.urlsafe_b64decode(cursor + "=" * (-len(cursor) % 4)))
        at, turn = data["at"], int(data["n"])
    except (ValueError, KeyError, TypeError) as exc:
        raise ValueError("bad cursor") from exc

    def simple(v: Any) -> bool:
        return v is None or (isinstance(v, int) and 0 <= v < 10**11) or (isinstance(v, str) and len(v) <= 1000)

    if not isinstance(at, dict) or not all(
            k in known and (simple(v) or (isinstance(v, list) and len(v) <= 3 and all(simple(x) for x in v)))
            for k, v in at.items()):
        raise ValueError("bad cursor")
    return {"at": at, "n": max(0, turn)}


async def _read(client: httpx.AsyncClient, key: tuple, feed: Feed, q: str, token: Any) -> Page:
    ck = (*key, q, json.dumps(token))
    hit = _cache.get(ck)
    if hit and time.monotonic() - hit[0] < CACHE_SECONDS:
        _cache.move_to_end(ck)
        return hit[1]
    left = _blocked.get(feed.host, 0) - time.monotonic()
    if left > 0:
        raise RateLimited(feed.source, left)
    try:
        page = await feed.read(client, q, token)
    except RateLimited as exc:
        _blocked[feed.host] = time.monotonic() + exc.wait
        raise
    except (KeyError, TypeError, ValueError, AttributeError) as exc:
        raise SourceUnavailable(f"{feed.source}: unexpected response ({exc.__class__.__name__})") from exc
    _cache[ck] = (time.monotonic(), page)
    while len(_cache) > CACHE_SIZE:
        _cache.popitem(last=False)
    return page


def about(record: dict[str, Any], q: str) -> bool:
    """Some registries answer a search with anything vaguely close, so most of the typed words must really appear."""
    words = [w.removesuffix("s") for w in re.findall(r"\w+", q.lower()) if len(w) > 1]
    text = " ".join(str(record.get(k) or "") for k in ("name", "summary", "publisher", "tags", "source_id")).lower()
    return sum(w in text for w in words) >= len(words) * 0.6


async def arrivals(category: str | None, q: str = "", cursor: str = "",
                   client: httpx.AsyncClient | None = None) -> AsyncIterator[tuple[str | None, Any]]:
    """One live batch, source by source as they answer: (source, records), and at the end (None, where to go on)."""
    if category is not None and category not in BY_SLUG:
        raise ValueError("unknown category")
    q = " ".join(q.split())[:120]
    known = feeds(category)
    state = decode(cursor, known) if cursor else {"at": {k: 0 for k in known}, "n": 0}
    at, order = dict(state["at"]), list(state["at"])
    now = time.monotonic()
    ready = [k for k in order if _blocked.get(known[k].host, 0) <= now]
    start = state["n"] % len(ready) if ready else 0
    chosen = (ready[start:] + ready[:start])[:PER_ROUND]
    own = client is None
    client = client or httpx.AsyncClient(timeout=15, headers={"User-Agent": USER_AGENT})
    failed: list[str] = []

    async def one(key: str) -> tuple[str, Any]:
        try:
            return key, await _read(client, (category, key), known[key], q, at[key] or None)
        except (RateLimited, SourceUnavailable) as exc:
            return key, exc

    reading = [asyncio.create_task(one(k)) for k in chosen]
    try:
        for done in asyncio.as_completed(reading):
            key, page = await done
            if isinstance(page, RateLimited):
                continue  # same place next time
            if isinstance(page, SourceUnavailable):
                log.info("live: %s", page)
                failed.append(known[key].source)
                at.pop(key)
                continue
            if page[1] is None:
                at.pop(key)
            else:
                at[key] = page[1]
            if rows := [x for x in page[0] if about(x, q)]:
                yield known[key].source, rows
    finally:
        for task in reading:
            task.cancel()
        if own:
            await client.aclose()
    now = time.monotonic()
    waits = [_blocked.get(known[k].host, 0) - now for k in at]
    wait = int(min(waits)) + 1 if waits and min(waits) > 0 else 0
    yield None, {"cursor": encode({"at": at, "n": state["n"] + len(chosen)}) if at else None, "failed": failed, "retry_after": wait}


async def gather(category: str | None, q: str = "", cursor: str = "",
                 client: httpx.AsyncClient | None = None) -> dict[str, Any]:
    """One live batch at once: ``records``, the next ``cursor`` (None when every source is finished), who answered."""
    lists, sources, end = [], [], {}
    async for source, found in arrivals(category, q, cursor, client):
        if source is None:
            end = found
        else:
            lists.append(found)
            sources.append(source)
    # One from each source in turn, so a batch is a mix instead of blocks.
    records = [rows[i] for i in range(max(map(len, lists), default=0)) for rows in lists if i < len(rows)]
    return {"records": records, "sources": list(dict.fromkeys(sources)), **end}


async def lines(category: str | None, q: str, cursor: str, save: Callable[[list[dict[str, Any]]], Awaitable[list[dict[str, Any]]]],
                at_once: int = 8) -> AsyncIterator[str]:
    """A live batch as lines of JSON, a few saved listings at a time, so a page can show the first ones at once."""
    async for source, found in arrivals(category, q, cursor):
        if source is None:
            yield json.dumps({"items": [], **found}) + "\n"
            continue
        for i in range(0, len(found), at_once):
            if items := await save(found[i: i + at_once]):
                yield json.dumps({"items": items, "sources": [source]}) + "\n"


async def harvest(save: Callable[[list[dict[str, Any]]], Awaitable[int]], places: dict[str, str], rounds: int = 3,
                  thin: Container[str] = (), only_thin: bool = False, pause: float = 1.0, client: httpx.AsyncClient | None = None) -> int:
    """Gather in the background what scrolling would: a few batches per category.

    ``places`` remembers where each category stopped, so every run goes on from there
    and starts again from the top once a category has been read to the end. Categories
    in ``thin`` hold little so far and get three times the batches, or with ``only_thin`` all of them.
    """
    saved = 0
    for category in BY_SLUG:
        if only_thin and category not in thin:
            continue
        # Models outnumber everything else many times over, so they get one batch and the rest gets the time.
        for _ in range(1 if category == "models" else rounds * 3 if category in thin else rounds):
            try:
                batch = await gather(category, "", places.get(category, ""), client)
            except ValueError:  # the sources changed since the place was saved
                places.pop(category, None)
                continue
            saved += await save(batch["records"])
            places[category] = batch["cursor"] or ""
            if not batch["cursor"] or (not batch["records"] and batch["retry_after"]):
                break
            await asyncio.sleep(pause)
    return saved


# GitHub allows ten searches a minute without a key; this leaves some of them to people who are searching.
FIRST_PAGES = 40  # a source that was never read gets this many pages even when there is no room for more
SLOWER = {"api.github.com": 9.0, "aur.archlinux.org": 2.0}


async def sweep(save: Callable[[list[dict[str, Any]]], Awaitable[int]], places: dict[str, str], pages: int = 500,
                pause: float = 1.0, client: httpx.AsyncClient | None = None, again_days: int = 7,
                full: Callable[[str], bool] = lambda _: False) -> int:
    """Read whole registries to their last page, one request at a time per host.

    ``places`` remembers the next page, so a stopped sweep goes on where it was. A registry that has been
    read to the end is left alone for ``again_days``. ``full`` says when a category has no room for more.
    """
    from app.catalogue.live_lists import PAGES, whole

    own = client is None
    client = client or httpx.AsyncClient(timeout=45, headers={"User-Agent": USER_AGENT}, follow_redirects=True)
    hosts: dict[str, list[tuple[str, Feed]]] = {}
    for key, feed in whole().items():
        hosts.setdefault(feed.host, []).append((f"all:{key}", feed))

    async def one(place: str, feed: Feed) -> int:
        at = json.loads(places.get(place) or "null")
        if isinstance(at, dict) and "done" in at:  # finished before; other dictionaries are a source's own place
            if time.time() - at["done"] < again_days * 86400:
                return 0
            at = None
        saved = read = waits = 0
        step = max(pause, SLOWER.get(feed.host, 0)) if pause else 0
        first = place not in places  # so that a new source is not shut out by those that came before it
        for _ in range(pages):
            if (not first or read >= FIRST_PAGES) and full(place.split(":")[1] if ":" in place else ""):
                break
            if _blocked.get(feed.host, 0) > time.monotonic():
                break
            try:
                records, at = await feed.read(client, "", at)
            except RateLimited as exc:
                _blocked[feed.host] = time.monotonic() + exc.wait
                if not pause or exc.wait > 120 or waits >= 30:
                    break
                waits += 1  # a short wait is part of reading a long list
                await asyncio.sleep(exc.wait + 1)
                continue
            except (SourceUnavailable, KeyError, TypeError, ValueError, AttributeError) as exc:
                if pause and isinstance(exc, SourceUnavailable) and waits < 30:
                    waits += 10
                    await asyncio.sleep(10)
                    continue
                log.info("sweep: %s stopped: %s", place, exc)
                break
            saved += await save(records)
            read += 1
            if read >= PAGES.get(place.removeprefix("all:"), pages + 1):
                at = None
            places[place] = json.dumps(at if at is not None else {"done": time.time()})
            if at is None:
                break
            await asyncio.sleep(step)
        return saved

    async def host(jobs: list[tuple[str, Feed]]) -> int:
        return sum([await one(*job) for job in jobs])

    try:
        return sum(await asyncio.gather(*(host(jobs) for jobs in hosts.values())))
    finally:
        if own:
            await client.aclose()


def fits(r: Any, subcategory: str | None, filters: dict[str, list[Any]],
         ranges: dict[str, tuple[float | None, float | None]]) -> bool:
    """Whether a freshly gathered listing passes the filters chosen on the page."""
    if subcategory and subcategory not in (r.subcategories or []):
        return False
    attrs = r.attributes or {}
    for key, wanted in filters.items():
        got = getattr(r, key, None) if key in COLUMN_FACETS else attrs.get(key)
        have = {str(x).lower() for x in (got if isinstance(got, list) else [got]) if x is not None}
        if wanted and not any(str(w).lower() in have for w in wanted):
            return False
    for key, (low, high) in ranges.items():
        v = attrs.get(key)
        if not isinstance(v, (int, float)) or isinstance(v, bool) or (low is not None and v < low) or (
                high is not None and v > high):
            return False
    return True


# ------------------------------------------------------------------- news --
def _story(title: Any, url: Any, publisher: str, when: Any) -> dict[str, Any] | None:
    if not title or not str(url or "").startswith(("https://", "http://")):
        return None
    return {"title": str(title)[:300], "url": url, "publisher": publisher, "kind": "community",
            "published_at": when, "discovered_at": when}


async def _hacker_news(client: httpx.AsyncClient, q: str, token: Any) -> Page:
    params: dict[str, Any] = {"query": q or "AI", "tags": "story", "hitsPerPage": 40, "typoTolerance": "false",
                              "restrictSearchableAttributes": "title", "numericFilters": "points>5"}
    if token:
        params["numericFilters"] += f",created_at_i<{int(token)}"
    data, _ = await _json(client, "Hacker News", "https://hn.algolia.com/api/v1/search_by_date", params)
    rows = _rows(data, "hits")
    out = _kept([_story(h.get("title"), h.get("url") or f"https://news.ycombinator.com/item?id={h.get('objectID')}",
                        "Hacker News", h.get("created_at")) for h in rows])
    return out, rows[-1].get("created_at_i") if rows else None


async def _dev_to(client: httpx.AsyncClient, q: str, token: Any) -> Page:
    page = int(token or 1)
    data, _ = await _json(client, "DEV", "https://dev.to/api/articles/latest", {"tag": "ai", "per_page": 30, "page": page})
    rows = _rows(data)
    out = [_story(a.get("title"), a.get("url"), "DEV Community", a.get("published_timestamp")) for a in rows]
    words = q.lower().split()
    return [s for s in _kept(out) if all(w in s["title"].lower() for w in words)], page + 1 if rows else None


NEWS = {"hn": Feed("Hacker News", "hn.algolia.com", _hacker_news), "dev": Feed("DEV Community", "dev.to", _dev_to)}


async def news(q: str = "", cursor: str = "", client: httpx.AsyncClient | None = None) -> dict[str, Any]:
    """AI stories shared by developer communities, newest first and as far back as the sources go."""
    q = " ".join(q.split())[:120]
    state = decode(cursor, NEWS) if cursor else {"at": {k: 0 for k in NEWS}, "n": 0}
    at = dict(state["at"])
    own = client is None
    client = client or httpx.AsyncClient(timeout=15, headers={"User-Agent": USER_AGENT})
    items: list[dict[str, Any]] = []
    try:
        for key in list(at):
            try:
                rows, nxt = await _read(client, ("news", key), NEWS[key], q, at[key] or None)
            except RateLimited:
                continue
            except SourceUnavailable as exc:
                log.info("live news: %s", exc)
                at.pop(key)
                continue
            items += rows
            if nxt is None:
                at.pop(key)
            else:
                at[key] = nxt
    finally:
        if own:
            await client.aclose()
    items.sort(key=lambda s: s["published_at"] or "", reverse=True)
    return {"items": items, "cursor": encode({"at": at, "n": 0}) if at else None, "retry_after": 0 if items else 30}
