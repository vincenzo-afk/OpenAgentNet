"""External source connectors for the catalogue.

Each connector reads one official API, maps its records onto the catalogue
schema and hands them to :func:`ingest`, which validates, de-duplicates,
merges and records provenance. Connectors only use documented public APIs,
identify themselves with a generic User-Agent, page politely and stop on
rate-limit responses instead of retrying aggressively.
"""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, AsyncIterator

import httpx
from sqlalchemy.ext.asyncio import AsyncSession

from app.catalogue import service
from app.catalogue.identity import normalize_url, slugify

log = logging.getLogger(__name__)
USER_AGENT = "OpenAgentNet-Catalogue/0.1 (+https://github.com/vincenzo-afk/OpenAgentNet)"


class SourceUnavailable(RuntimeError):
    """The source is down, rate-limiting us, or returned something unexpected."""


@dataclass
class IngestStats:
    source: str
    seen: int = 0
    created: int = 0
    updated: int = 0
    merged: int = 0
    unchanged: int = 0
    skipped: int = 0
    errors: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {k: v for k, v in self.__dict__.items()}


class Connector:
    name = "base"

    def __init__(self, client: httpx.AsyncClient | None = None, *, delay: float = 0.5):
        self.client = client or httpx.AsyncClient(timeout=30, headers={"User-Agent": USER_AGENT})
        self.delay = delay

    async def _get(self, url: str, params: dict[str, Any] | None = None) -> Any:
        try:
            resp = await self.client.get(url, params=params)
        except httpx.HTTPError as exc:
            raise SourceUnavailable(f"{self.name}: {exc.__class__.__name__}") from exc
        if resp.status_code == 429:
            raise SourceUnavailable(f"{self.name}: rate limited (retry after {resp.headers.get('retry-after', '?')}s)")
        if resp.status_code >= 400:
            raise SourceUnavailable(f"{self.name}: HTTP {resp.status_code}")
        try:
            return resp.json()
        except ValueError as exc:
            raise SourceUnavailable(f"{self.name}: response was not JSON") from exc

    def records(self, limit: int) -> AsyncIterator[dict[str, Any]]:
        raise NotImplementedError


# --------------------------------------------------------------------------- #
# Hugging Face models                                                         #
# --------------------------------------------------------------------------- #

PIPELINE_MAP: dict[str, tuple[str, list[str], list[str]]] = {
    # pipeline_tag: (subcategory, tasks, modalities)
    "text-generation": ("Large language models", ["chat"], ["text"]),
    "image-text-to-text": ("Vision-language models", ["vision"], ["text", "image"]),
    "automatic-speech-recognition": ("Speech-to-text", ["stt"], ["audio", "speech"]),
    "text-to-speech": ("Text-to-speech", ["tts"], ["audio", "speech"]),
    "text-to-image": ("Image generation", ["image-generation"], ["image"]),
    "text-to-video": ("Video generation", ["video-generation"], ["video"]),
    "feature-extraction": ("Embedding", ["embedding"], ["embedding"]),
    "sentence-similarity": ("Embedding", ["embedding"], ["embedding"]),
    "text-ranking": ("Reranking", ["reranking"], ["text"]),
    "translation": ("Translation", ["translation"], ["text"]),
    "text-classification": ("Classification and extraction", ["classification"], ["text"]),
    "time-series-forecasting": ("Time-series and forecasting", ["forecasting"], []),
}
ENGINE_TAGS = {"gguf": "llama.cpp", "transformers": "transformers", "mlx": "mlx", "onnx": "onnx"}
QUANT_TAGS = {"gguf", "gptq", "awq", "exl2", "mlx"}


class HuggingFaceModels(Connector):
    """Most-downloaded models per task from the public Hugging Face Hub API."""

    name = "huggingface"
    API = "https://huggingface.co/api/models"

    def __init__(self, *args: Any, pipeline_tags: list[str] | None = None, **kwargs: Any):
        super().__init__(*args, **kwargs)
        self.pipeline_tags = pipeline_tags or list(PIPELINE_MAP)

    async def records(self, limit: int) -> AsyncIterator[dict[str, Any]]:
        per_tag = max(1, limit // max(1, len(self.pipeline_tags)))
        for tag in self.pipeline_tags:
            items = await self._get(
                self.API,
                {"pipeline_tag": tag, "sort": "downloads", "direction": "-1", "limit": per_tag, "full": "false"},
            )
            if not isinstance(items, list):
                raise SourceUnavailable("huggingface: unexpected response shape")
            for item in items:
                record = self.map(item)
                if record:
                    yield record
            await asyncio.sleep(self.delay)

    @staticmethod
    def map(item: dict[str, Any]) -> dict[str, Any] | None:
        model_id = item.get("id") or item.get("modelId")
        if not model_id or "/" not in model_id:
            return None
        tags = [str(t).lower() for t in item.get("tags") or []]
        license_id = next((t.split(":", 1)[1] for t in tags if t.startswith("license:")), None)
        sub, tasks, modalities = PIPELINE_MAP.get(item.get("pipeline_tag") or "", ("Domain-specific", [], []))
        engines = sorted({ENGINE_TAGS[t] for t in tags if t in ENGINE_TAGS})
        if item.get("library_name") == "transformers" and "transformers" not in engines:
            engines.append("transformers")
        attrs: dict[str, Any] = {"hf_id": model_id, "availability": ["open-weight"]}
        if tasks:
            attrs["tasks"] = tasks
        if modalities:
            attrs["modalities"] = modalities
        quants = sorted(t for t in tags if t in QUANT_TAGS)
        if quants:
            attrs["quantizations"] = quants
        if engines:
            attrs["inference_engines"] = engines
        if item.get("gated"):
            attrs["gated"] = True  # weights need the publisher's approval to download
        org, _, short = model_id.partition("/")
        released = item.get("createdAt")
        return {
            "name": short,
            "slug": "hf-" + model_id.lower().replace("/", "-").replace(".", "-"),
            "resource_type": "models",
            "categories": ["models"],
            "subcategories": [sub],
            "summary": f"{item.get('pipeline_tag') or 'Model'} model published by {org} on Hugging Face.",
            "publisher": org,
            "website_url": f"https://huggingface.co/{model_id}",
            "download_url": f"https://huggingface.co/{model_id}/tree/main",
            "license": license_id,
            "pricing": "free",
            "attributes": attrs,
            "tags": [t for t in tags if ":" not in t][:20],
            "popularity": int(item.get("downloads") or 0),
            "released_at": _parse_dt(released),
            "source": "huggingface",
            "source_id": model_id,
            "source_url": f"https://huggingface.co/{model_id}",
            "information_status": "extracted",
        }


# --------------------------------------------------------------------------- #
# Official MCP Registry                                                       #
# --------------------------------------------------------------------------- #

REGISTRY_INSTALL = {"npm": "npm", "pypi": "pypi", "oci": "docker", "docker": "docker", "nuget": "binary",
                    "mcpb": "binary"}


class MCPRegistry(Connector):
    """Servers from the official Model Context Protocol Registry (``/v0/servers``)."""

    name = "mcp-registry"
    API = "https://registry.modelcontextprotocol.io/v0/servers"

    async def records(self, limit: int) -> AsyncIterator[dict[str, Any]]:
        cursor: str | None = None
        seen = 0
        while seen < limit:
            params: dict[str, Any] = {"limit": min(100, limit - seen)}
            if cursor:
                params["cursor"] = cursor
            data = await self._get(self.API, params)
            if not isinstance(data, dict) or not isinstance(data.get("servers"), list):
                raise SourceUnavailable("mcp-registry: unexpected response shape")
            for entry in data["servers"]:
                record = self.map(entry)
                if record:
                    seen += 1
                    yield record
            cursor = (data.get("metadata") or {}).get("nextCursor") or (data.get("metadata") or {}).get(
                "next_cursor"
            )
            if not cursor or not data["servers"]:
                break
            await asyncio.sleep(self.delay)

    @staticmethod
    def map(entry: dict[str, Any]) -> dict[str, Any] | None:
        # Newer registry versions wrap the server.json in {"server": ..., "_meta": ...}.
        server = entry.get("server") if isinstance(entry.get("server"), dict) else entry
        meta = (entry.get("_meta") or server.get("_meta") or {}).get(
            "io.modelcontextprotocol.registry/official", {}
        )
        if meta.get("isLatest") is False or meta.get("status") == "deleted":
            return None
        name = server.get("name")
        if not name:
            return None
        repo = (server.get("repository") or {}).get("url")
        packages = server.get("packages") or []
        remotes = server.get("remotes") or []
        transports: set[str] = set()
        install: set[str] = set()
        package_ids: dict[str, str] = {}
        for pkg in packages:
            registry = (pkg.get("registryType") or pkg.get("registry_type") or pkg.get("registry_name") or "").lower()
            ident = pkg.get("identifier") or pkg.get("name")
            if registry in REGISTRY_INSTALL:
                install.add(REGISTRY_INSTALL[registry])
                if ident and registry in ("npm", "pypi"):
                    package_ids[registry] = ident
            transport = (pkg.get("transport") or {}).get("type")
            if transport in ("stdio", "streamable-http", "sse"):
                transports.add(transport)
        for remote in remotes:
            if remote.get("type") in ("streamable-http", "sse"):
                transports.add(remote["type"])
        if remotes:
            install.add("remote")
        attrs: dict[str, Any] = {}
        if transports:
            attrs["transports"] = sorted(transports)
        if install:
            attrs["install"] = sorted(install)
        attrs["remote"] = bool(remotes)
        display = server.get("title") or name.split("/")[-1]
        return {
            "name": display,
            "slug": "mcp-" + name.lower().replace("/", "-").replace(".", "-"),
            "resource_type": "mcp-servers",
            "categories": ["mcp-servers"],
            "subcategories": ["Community"],
            "summary": (server.get("description") or "").strip()[:500],
            "publisher": name.split("/")[0],
            "repo_url": normalize_url(repo) if repo else None,
            "website_url": server.get("websiteUrl") or server.get("website_url"),
            "version": server.get("version") or (server.get("version_detail") or {}).get("version"),
            "package": package_ids,
            "pricing": "unknown",
            "attributes": attrs,
            "source": "mcp-registry",
            "source_id": name,
            "source_url": f"https://registry.modelcontextprotocol.io/v0/servers?search={name}",
            "information_status": "extracted",
            "released_at": _parse_dt(meta.get("publishedAt") or meta.get("published_at")),
        }


def _parse_dt(value: Any) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None


class Smithery(Connector):
    """Public MCP server listings from the Smithery registry (``registry.smithery.ai/servers``)."""

    name = "smithery"
    API = "https://registry.smithery.ai/servers"

    async def records(self, limit: int) -> AsyncIterator[dict[str, Any]]:
        page, seen = 1, 0
        while seen < limit:
            data = await self._get(self.API, {"page": page, "pageSize": min(100, limit - seen)})
            if not isinstance(data, dict) or not isinstance(data.get("servers"), list):
                raise SourceUnavailable("smithery: unexpected response shape")
            for entry in data["servers"]:
                record = self.map(entry)
                if record:
                    seen += 1
                    yield record
            total_pages = (data.get("pagination") or {}).get("totalPages") or page
            if page >= total_pages or not data["servers"]:
                break
            page += 1
            await asyncio.sleep(self.delay)

    @staticmethod
    def map(entry: dict[str, Any]) -> dict[str, Any] | None:
        qname = entry.get("qualifiedName")
        if not qname or entry.get("unlisted") or entry.get("inactive"):
            return None
        homepage = entry.get("homepage")
        repo = normalize_url(homepage) if homepage and "github.com/" in homepage else None
        attrs: dict[str, Any] = {"remote": bool(entry.get("remote"))}
        if entry.get("remote"):
            attrs["install"] = ["remote"]
            attrs["transports"] = ["streamable-http"]
        return {
            "name": entry.get("displayName") or qname,
            "slug": "smithery-" + slugify(qname),
            "resource_type": "mcp-servers",
            "categories": ["mcp-servers"],
            "subcategories": ["Community"],
            "summary": (entry.get("description") or "").strip()[:500],
            "publisher": qname.split("/")[0].lstrip("@"),
            "repo_url": repo,
            "website_url": None if repo else homepage,
            "pricing": "unknown",
            "attributes": attrs,
            "popularity": int(entry.get("useCount") or 0),
            "source": "smithery",
            "source_id": qname,
            "source_url": f"https://smithery.ai/server/{qname}",
            "information_status": "extracted",
            "released_at": _parse_dt(entry.get("createdAt")),
        }


class N8nTemplates(Connector):
    """Workflow templates from n8n's public template library (``api.n8n.io/api/templates``)."""

    name = "n8n-templates"
    API = "https://api.n8n.io/api/templates/search"

    async def records(self, limit: int) -> AsyncIterator[dict[str, Any]]:
        page, seen = 1, 0
        while seen < limit:
            rows = min(100, limit - seen)
            data = await self._get(self.API, {"rows": rows, "page": page})
            if not isinstance(data, dict) or not isinstance(data.get("workflows"), list):
                raise SourceUnavailable("n8n-templates: unexpected response shape")
            for entry in data["workflows"]:
                record = self.map(entry)
                if record:
                    seen += 1
                    yield record
            if len(data["workflows"]) < rows:
                break
            page += 1
            await asyncio.sleep(self.delay)

    @staticmethod
    def map(entry: dict[str, Any]) -> dict[str, Any] | None:
        wid, name = entry.get("id"), (entry.get("name") or "").strip()
        if not wid or not name or entry.get("price"):  # paid templates are not listed
            return None
        nodes = [n.get("displayName") for n in entry.get("nodes") or [] if isinstance(n, dict) and n.get("displayName")]
        nodes = list(dict.fromkeys(nodes))
        summary = (entry.get("description") or "").strip()
        summary = summary.removeprefix("Quick overview").strip().split("\n")[0][:500] or name
        user = entry.get("user") or {}
        url = f"https://n8n.io/workflows/{wid}"
        text = (name + " " + " ".join(nodes)).lower()
        trigger = [t for t, words in (("webhook", ("webhook",)), ("schedule", ("schedule", "cron")),
                                      ("chat", ("chat trigger", "chat")), ("event", ("trigger",)))
                   if any(w in text for w in words)]
        return {
            "name": name,
            "slug": f"n8n-template-{wid}",
            "resource_type": "workflows",
            "categories": ["workflows"],
            "subcategories": ["n8n templates"],
            "summary": summary,
            "publisher": user.get("name") or user.get("username"),
            "website_url": url,
            "pricing": "free",
            "tags": [n.lower() for n in nodes[:10]],
            "attributes": {"platform": ["n8n"], "import_format": "json", "nodes": len(nodes),
                           **({"trigger": trigger[:1]} if trigger else {})},
            "popularity": int(entry.get("totalViews") or 0),
            "source": "n8n-templates",
            "source_id": str(wid),
            "source_url": url,
            "information_status": "extracted",
            "released_at": _parse_dt(entry.get("createdAt")),
        }


CONNECTORS: dict[str, type[Connector]] = {c.name: c for c in (HuggingFaceModels, MCPRegistry, Smithery, N8nTemplates)}


async def ingest(db: AsyncSession, connector: Connector, limit: int = 200) -> IngestStats:
    """Pull up to ``limit`` records and upsert them. One bad record never aborts the run."""
    stats = IngestStats(source=connector.name)
    try:
        async for record in connector.records(limit):
            stats.seen += 1
            try:
                async with db.begin_nested():
                    _, action = await service.upsert(db, record)
                setattr(stats, action, getattr(stats, action) + 1)
            except (ValueError, TypeError) as exc:
                stats.skipped += 1
                stats.errors.append(f"{record.get('source_id')}: {exc}")
            if stats.seen >= limit:
                break
    except SourceUnavailable as exc:
        stats.errors.append(str(exc))
        log.warning("catalogue ingestion stopped early: %s", exc)
    await db.commit()
    return stats
