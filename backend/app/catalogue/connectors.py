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
import re
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any, AsyncIterator

import httpx
from sqlalchemy.ext.asyncio import AsyncSession

from app.catalogue import service
from app.catalogue.identity import github_repo, normalize_url, slugify
from app.catalogue.taxonomy import BY_SLUG

ACTIVE_DAYS, STALE_DAYS = 180, 730  # since the last push; the same limits as in enrich.py
log = logging.getLogger(__name__)
USER_AGENT = "OpenAgentNet-catalogue/0.1"  # says what it is, and nothing about who runs it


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


MAX_RATE_WAIT = 120.0


def rate_limit_wait(resp: httpx.Response) -> float | None:
    """Seconds a rate-limited response asks us to wait, or None if it is not a rate limit.

    GitHub answers 403 as well as 429, with ``retry-after`` or ``x-ratelimit-reset``;
    its documentation says to wait at least a minute when neither is given.
    """
    left, after = resp.headers.get("x-ratelimit-remaining"), resp.headers.get("retry-after")
    if resp.status_code != 429 and not (
            resp.status_code == 403 and (after or left == "0" or "rate limit" in resp.text[:500].lower())):
        return None
    if after and after.isdigit():
        return float(after) + 1
    reset = resp.headers.get("x-ratelimit-reset")
    if left == "0" and reset and reset.isdigit():
        return max(1.0, float(reset) - datetime.now(UTC).timestamp() + 1)
    return 60.0


class Connector:
    name = "base"

    def __init__(self, client: httpx.AsyncClient | None = None, *, delay: float = 0.5):
        self.client = client or httpx.AsyncClient(timeout=30, headers={"User-Agent": USER_AGENT})
        self.delay = delay

    async def _get(self, url: str, params: dict[str, Any] | None = None) -> Any:
        for attempt in (1, 2, 3):
            try:
                resp = await self.client.get(url, params=params)
            except httpx.HTTPError as exc:  # a dropped connection should not end a long run
                if attempt == 3:
                    raise SourceUnavailable(f"{self.name}: {exc.__class__.__name__}") from exc
                await asyncio.sleep(2 * attempt)
                continue
            wait = rate_limit_wait(resp)
            if wait is None or wait > MAX_RATE_WAIT or attempt == 3:
                break
            log.info("%s: rate limited, waiting %.0fs", self.name, wait)
            await asyncio.sleep(wait)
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
    "any-to-any": ("Multimodal", [], []),
    "image-to-video": ("Video generation", ["video-generation"], ["video"]),
    "image-to-image": ("Image generation", ["image-generation"], ["image"]),
    "text-to-audio": ("Audio generation", [], ["audio"]),
    "audio-text-to-text": ("Multimodal", [], ["audio", "text"]),
    "image-to-3d": ("3D generation", [], []),
    "text-to-3d": ("3D generation", [], []),
    "robotics": ("Domain-specific", [], []),
}
ENGINE_TAGS = {"gguf": "llama.cpp", "transformers": "transformers", "mlx": "mlx", "onnx": "onnx"}
QUANT_TAGS = {"gguf", "gptq", "awq", "exl2", "mlx"}


class HuggingFaceModels(Connector):
    """Most-downloaded models per task from the public Hugging Face Hub API."""

    name = "huggingface"
    API = "https://huggingface.co/api/models"
    # Fields asked for explicitly: safetensors carries the exact parameter count.
    EXPAND = ("safetensors", "trendingScore", "tags", "pipeline_tag", "downloads", "likes", "createdAt", "gated",
              "library_name")

    def __init__(self, *args: Any, pipeline_tags: list[str] | None = None, **kwargs: Any):
        super().__init__(*args, **kwargs)
        self.pipeline_tags = pipeline_tags or list(PIPELINE_MAP)

    async def records(self, limit: int) -> AsyncIterator[dict[str, Any]]:
        per_tag = max(1, limit // max(1, len(self.pipeline_tags)))
        for tag in self.pipeline_tags:
            items = await self._get(
                self.API,
                {"pipeline_tag": tag, "sort": "downloads", "direction": "-1", "limit": per_tag,
                 "expand[]": list(self.EXPAND)},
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
        # Hugging Face has no coding pipeline; publishers say it with a tag or in the model's name.
        if "chat" in tasks and ("code" in tags or re.search(r"cod(er|ing)\b", str(item.get("id")).lower())):
            tasks = [*tasks, "coding"]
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
        attrs.update(card_links(tags))
        attrs.update(trending(item))
        total = (item.get("safetensors") or {}).get("total") if isinstance(item.get("safetensors"), dict) else None
        # Packed quantized weights under-report the count, so it is only read from unquantized repositories.
        if isinstance(total, int) and total > 0 and not quants and attrs.get("base_relation") not in ("quantized", "adapter"):
            attrs["parameters_b"] = round(total / 1e9, 3 if total < 1e9 else 1)
        org, _, short = model_id.partition("/")
        size = f"{attrs['parameters_b']:g}B-parameter " if attrs.get("parameters_b") else ""
        released = item.get("createdAt")
        return {
            "name": short,
            "slug": "hf-" + model_id.lower().replace("/", "-").replace(".", "-"),
            "resource_type": "models",
            "categories": ["models"],
            "subcategories": [sub],
            "summary": f"{size}{item.get('pipeline_tag') or ''} model published by {org} on Hugging Face.".strip(),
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


def trending(item: dict[str, Any]) -> dict[str, Any]:
    """The Hub's own trending score, dated, because it only means something on the day it was read."""
    score = item.get("trendingScore")
    out: dict[str, Any] = {}
    if isinstance(score, (int, float)) and score > 0:
        out = {"trending_score": int(score), "trending_on": datetime.now(UTC).date().isoformat()}
    if isinstance(item.get("likes"), int):
        out["likes"] = item["likes"]
    return out


class HuggingFaceTrending(HuggingFaceModels):
    """Models trending on the Hub now. This is where newly released models show up first."""

    name = "huggingface-trending"

    async def records(self, limit: int) -> AsyncIterator[dict[str, Any]]:
        items = await self._get(self.API, {"sort": "trendingScore", "direction": "-1", "limit": min(limit, 1000),
                                           "expand[]": list(self.EXPAND)})
        if not isinstance(items, list):
            raise SourceUnavailable("huggingface-trending: unexpected response shape")
        for item in items:
            if record := self.map(item):
                yield record


def card_links(tags: list[str]) -> dict[str, Any]:
    """Evidence the Hub card itself states: cited arXiv papers and the base model it derives from."""
    out: dict[str, Any] = {}
    arxiv = sorted({t.split(":", 1)[1] for t in tags if t.startswith("arxiv:")})
    if arxiv:
        out["arxiv_ids"] = arxiv[:20]
    for t in tags:
        if t.startswith("base_model:"):
            parts = t.split(":")
            if len(parts) == 2:
                out.setdefault("base_model", parts[1])
            elif len(parts) == 3:  # base_model:finetune:org/name
                out["base_model"], out["base_relation"] = parts[2], parts[1]
    return out


DATASET_SIZES = ("n<1k", "1k<n<10k", "10k<n<100k", "100k<n<1m", "1m<n<10m", "10m<n<100m", "100m<n<1b", "1b<n<10b",
                 "10b<n<100b", "100b<n<1t", "n>1t")


class HuggingFaceDatasets(Connector):
    """Most-downloaded datasets from the public Hugging Face Hub API."""

    name = "huggingface-datasets"
    API = "https://huggingface.co/api/datasets"
    SORT = "downloads"

    async def records(self, limit: int) -> AsyncIterator[dict[str, Any]]:
        items = await self._get(self.API, {"sort": self.SORT, "direction": "-1", "limit": min(limit, 1000),
                                           "full": "false"})
        if not isinstance(items, list):
            raise SourceUnavailable("huggingface-datasets: unexpected response shape")
        for item in items:
            record = self.map(item)
            if record:
                yield record

    @staticmethod
    def map(item: dict[str, Any]) -> dict[str, Any] | None:
        ds_id = item.get("id")
        if not ds_id or "/" not in ds_id:
            return None
        tags = [str(t) for t in item.get("tags") or []]

        def values(prefix: str) -> list[str]:
            return sorted({t.split(":", 1)[1].lower() for t in tags if t.startswith(prefix + ":")})

        lic = values("license")
        attrs: dict[str, Any] = {"hf_id": ds_id}
        from app.catalogue.taxonomy import BY_SLUG

        allowed = {f.key: set(f.options) for f in BY_SLUG["datasets"].facets if f.options}
        for key, prefix in (("modalities", "modality"), ("tasks", "task_categories"), ("languages", "language"),
                            ("formats", "format")):
            vals = [v for v in values(prefix) if key not in allowed or v in allowed[key]]
            if vals:
                attrs[key] = vals[:30]
        sizes = values("size_categories")
        if sizes and sizes[0] in DATASET_SIZES:
            attrs["size_category"] = sizes[0]
        if not lic and not attrs.get("modalities") and not attrs.get("tasks"):
            return None  # an empty card (no licence, modality or task) is not a useful listing
        attrs["access"] = "gated" if item.get("gated") else "open"
        attrs.update(card_links([t.lower() for t in tags]))
        attrs.update(trending(item))
        org, _, short = ds_id.partition("/")
        modality = (attrs.get("modalities") or ["data"])[0]
        sub = {"image": "Vision", "audio": "Speech", "video": "Multimodal", "text": "Training"}.get(modality,
                                                                                                    "Domain-specific")
        if any("benchmark" in t.lower() or "evaluation" in t.lower() for t in tags):
            sub = "Evaluation"
        return {
            "name": short,
            "slug": "hfd-" + ds_id.lower().replace("/", "-").replace(".", "-"),
            "resource_type": "datasets",
            "categories": ["datasets"],
            "subcategories": [sub],
            "summary": f"{modality.capitalize()} dataset published by {org} on Hugging Face.",
            "publisher": org,
            "website_url": f"https://huggingface.co/datasets/{ds_id}",
            "download_url": f"https://huggingface.co/datasets/{ds_id}/tree/main",
            "license": lic[0] if lic else None,
            "pricing": "free",
            "attributes": attrs,
            "tags": [t.lower() for t in tags if ":" not in t][:20],
            "popularity": int(item.get("downloads") or 0),
            "released_at": _parse_dt(item.get("createdAt")),
            # Each commit to the dataset repo has a new sha; recording it gives a version history.
            **({"version": str(item["sha"])[:12]} if item.get("sha") else {}),
            **({"description": " ".join(str(item["description"]).split())[:1500]} if item.get("description") else {}),
            "source": "huggingface-datasets",
            "source_id": ds_id,
            "source_url": f"https://huggingface.co/datasets/{ds_id}",
            "information_status": "extracted",
        }


class HuggingFaceDatasetsTrending(HuggingFaceDatasets):
    """Datasets trending on the Hub now."""

    name = "huggingface-datasets-trending"
    SORT = "trendingScore"


class UCIDatasets(Connector):
    """UCI Machine Learning Repository, via its public JSON API (archive.ics.uci.edu/api)."""

    name = "uci-datasets"
    API = "https://archive.ics.uci.edu/api"
    MODALITY = {"tabular": "tabular", "multivariate": "tabular", "time-series": "timeseries", "text": "text",
                "image": "image", "sequential": "timeseries", "spatiotemporal": "geospatial", "audio": "audio",
                "video": "video"}

    async def records(self, limit: int) -> AsyncIterator[dict[str, Any]]:
        listing = await self._get(f"{self.API}/datasets/list")
        items = (listing or {}).get("data") if isinstance(listing, dict) else None
        if not isinstance(items, list):
            raise SourceUnavailable("uci-datasets: unexpected listing")
        seen = 0
        for item in items:
            if seen >= limit:
                return
            try:
                detail = await self._get(f"{self.API}/dataset", {"id": item.get("id")})
            except SourceUnavailable:
                continue
            record = self.map((detail or {}).get("data") or {})
            if record:
                seen += 1
                yield record
            await asyncio.sleep(self.delay)

    @classmethod
    def map(cls, d: dict[str, Any]) -> dict[str, Any] | None:
        uid, name = d.get("uci_id"), str(d.get("name") or "").strip()
        if not uid or not name:
            return None
        mods = sorted({cls.MODALITY[c.lower()] for c in d.get("characteristics") or []
                       if isinstance(c, str) and c.lower() in cls.MODALITY})
        attrs: dict[str, Any] = {"uci_id": uid, "access": "open"}
        if mods:
            attrs["modalities"] = mods
        tasks = [t.lower() for t in d.get("tasks") or [] if isinstance(t, str)]
        if tasks:
            attrs["tasks"] = tasks[:10]
        n = d.get("num_instances")
        if isinstance(n, int) and n > 0:
            attrs["records"] = n
            for cat, hi in (("n<1k", 1e3), ("1k<n<10k", 1e4), ("10k<n<100k", 1e5), ("100k<n<1m", 1e6),
                            ("1m<n<10m", 1e7), ("10m<n<100m", 1e8)):
                if n < hi:
                    attrs["size_category"] = cat
                    break
        if isinstance(d.get("num_features"), int):
            attrs["features"] = d["num_features"]
        if d.get("dataset_doi"):
            attrs["doi"] = d["dataset_doi"]
        if str(d.get("data_url") or "").endswith(".csv"):
            attrs["formats"] = ["csv"]
        info = d.get("additional_info") if isinstance(d.get("additional_info"), dict) else {}
        if info.get("sensitive_data"):
            attrs["sensitive_data"] = str(info["sensitive_data"])[:300]
        if info.get("recommended_data_splits"):
            attrs["splits"] = str(info["recommended_data_splits"])[:300]
        paper = d.get("intro_paper") if isinstance(d.get("intro_paper"), dict) else {}
        if paper.get("title"):
            attrs["intro_paper"] = {"title": paper["title"], "year": paper.get("year"), "url": paper.get("URL")}
        updated = None
        try:
            updated = datetime.strptime(str(d.get("last_updated")), "%a %b %d %Y").replace(tzinfo=UTC)
        except ValueError:
            pass
        url = d.get("repository_url") or f"https://archive.ics.uci.edu/dataset/{uid}"
        sub = "Evaluation" if "classification" in tasks or "regression" in tasks else "Training"
        return {
            "name": name,
            "slug": "uci-" + slugify(f"{uid}-{name}"),
            "resource_type": "datasets",
            "categories": ["datasets"],
            "subcategories": [sub],
            "summary": " ".join(str(d.get("abstract") or "").split())[:500] or f"{name} (UCI ML Repository)",
            "description": " ".join(str(info.get("summary") or "").split())[:1500] or None,
            "publisher": ", ".join(c for c in (d.get("creators") or [])[:3] if isinstance(c, str)) or "UCI ML Repository",
            "website_url": url,
            "download_url": d.get("data_url") or None,
            "license": None,  # the API does not state a per-dataset licence
            "pricing": "free",
            "attributes": attrs,
            "tags": [str(d["area"]).lower()] if d.get("area") else [],
            "popularity": 0,
            "released_at": None,
            **({"version": updated.date().isoformat()} if updated else {}),
            "source": "uci-datasets",
            "source_id": str(uid),
            "source_url": url,
            "information_status": "extracted",
        }


class DataGovDatasets(Connector):
    """US government open data (catalog.data.gov) that matches machine-learning searches.

    Licences are not guessed: only an explicit public-domain / CC0 licence URL becomes a licence, anything
    else keeps the stated URL in the attributes and leaves the licence unknown."""

    name = "datagov-datasets"
    API = "https://catalog.data.gov/search"
    QUERIES = ("machine learning dataset", "training data labeled", "benchmark dataset")
    PUBLIC_DOMAIN = ("publicdomain/zero", "creativecommons.org/publicdomain", "usa.gov/publicdomain")

    async def records(self, limit: int) -> AsyncIterator[dict[str, Any]]:
        seen, ids = 0, set()
        for q in self.QUERIES:
            data = await self._get(self.API, {"q": q, "per_page": min(limit, 50)})
            for item in (data or {}).get("results") or []:
                if seen >= limit:
                    return
                record = self.map(item)
                if record and record["source_id"] not in ids:
                    ids.add(record["source_id"])
                    seen += 1
                    yield record
            await asyncio.sleep(self.delay)

    @classmethod
    def map(cls, item: dict[str, Any]) -> dict[str, Any] | None:
        dcat = item.get("dcat") if isinstance(item.get("dcat"), dict) else {}
        slug, title = str(item.get("slug") or "").strip(), str(item.get("title") or "").strip()
        if not slug or not title or item.get("access_level") not in (None, "public"):
            return None
        pub = dcat.get("publisher") if isinstance(dcat.get("publisher"), dict) else {}
        publisher = str(pub.get("name") or item.get("publisher") or "").strip() or "US government"
        lic_url = str(dcat.get("license") or "").strip()
        public_domain = any(k in lic_url for k in cls.PUBLIC_DOMAIN)
        formats = sorted({str(d.get("format")).lower() for d in dcat.get("distribution") or []
                          if isinstance(d, dict) and d.get("format")})[:8]
        attrs: dict[str, Any] = {"access": "open", "government": True}
        if lic_url:
            attrs["license_url"] = lic_url
        if formats:
            attrs["formats"] = formats
        desc = " ".join(str(item.get("description") or dcat.get("description") or "").split())
        url = str(dcat.get("landingPage") or f"https://catalog.data.gov/dataset/{slug}")
        return {
            "name": title[:200],
            "slug": "datagov-" + slugify(slug)[:80],
            "resource_type": "datasets",
            "categories": ["datasets"],
            "subcategories": ["Domain-specific"],
            "summary": desc[:300] or title,
            "description": desc[:1500] or None,
            "publisher": publisher,
            "website_url": url,
            "download_url": None,
            "license": "CC0-1.0" if public_domain else None,
            "pricing": "free",
            "attributes": attrs,
            "tags": [str(k).lower() for k in (item.get("keyword") or [])[:8] if isinstance(k, str)],
            "popularity": 0,
            "released_at": None,
            "source": "datagov-datasets",
            "source_id": slug,
            "source_url": f"https://catalog.data.gov/dataset/{slug}",
            "information_status": "extracted",
        }


class KaggleDatasets(Connector):
    """Most-voted datasets from Kaggle's official API (needs KAGGLE_USERNAME and KAGGLE_KEY)."""

    name = "kaggle-datasets"
    API = "https://www.kaggle.com/api/v1/datasets/list"

    def __init__(self, *args: Any, **kwargs: Any):
        import os

        user, key = os.environ.get("KAGGLE_USERNAME"), os.environ.get("KAGGLE_KEY")
        if not (user and key):
            raise SourceUnavailable("kaggle-datasets: set KAGGLE_USERNAME and KAGGLE_KEY (from kaggle.com/settings)")
        super().__init__(*args, **kwargs)
        self.client.auth = (user, key)

    async def records(self, limit: int) -> AsyncIterator[dict[str, Any]]:
        seen, page = 0, 1
        while seen < limit and page <= 50:
            items = await self._get(self.API, {"sortBy": "votes", "page": page})
            if not isinstance(items, list) or not items:
                return
            for item in items:
                record = self.map(item)
                if record and seen < limit:
                    seen += 1
                    yield record
            page += 1
            await asyncio.sleep(self.delay)

    @staticmethod
    def map(item: dict[str, Any]) -> dict[str, Any] | None:
        ref = str(item.get("ref") or "")
        if "/" not in ref or not item.get("title"):
            return None
        owner = ref.split("/")[0]
        lic = str(item.get("licenseName") or "").strip()
        lic_map = {"CC0: Public Domain": "cc0-1.0", "CC BY-SA 4.0": "cc-by-sa-4.0", "Attribution 4.0 International (CC BY 4.0)": "cc-by-4.0",
                   "Apache 2.0": "apache-2.0", "MIT": "mit", "ODC Attribution License (ODC-By)": "odc-by"}
        url = f"https://www.kaggle.com/datasets/{ref}"
        attrs: dict[str, Any] = {"kaggle_ref": ref, "access": "open"}
        if isinstance(item.get("totalBytes"), int):
            attrs["size_bytes"] = item["totalBytes"]
        tags = [str(t.get("name") or "").lower() for t in item.get("tags") or [] if isinstance(t, dict)]
        return {
            "name": item["title"],
            "slug": "kaggle-" + slugify(ref.replace("/", "-")),
            "resource_type": "datasets",
            "categories": ["datasets"],
            "subcategories": ["Training"],
            "summary": str(item.get("subtitle") or "").strip()[:500] or f"{item['title']} on Kaggle.",
            "publisher": item.get("ownerName") or owner,
            "website_url": url,
            "download_url": url,
            "license": lic_map.get(lic) or (lic.lower() if lic and lic.lower() not in ("unknown", "other") else None),
            "pricing": "free",
            "attributes": attrs,
            "tags": [t for t in tags if t][:15],
            "popularity": int(item.get("downloadCount") or 0),
            "released_at": None,
            **({"version": str(item["currentVersionNumber"])} if item.get("currentVersionNumber") else {}),
            "source": "kaggle-datasets",
            "source_id": ref,
            "source_url": url,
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
    RECENT_DAYS: int | None = None

    async def records(self, limit: int) -> AsyncIterator[dict[str, Any]]:
        cursor: str | None = None
        seen = 0
        while seen < limit:
            params: dict[str, Any] = {"limit": min(100, limit - seen)}
            if self.RECENT_DAYS:
                since = datetime.now(UTC) - timedelta(days=self.RECENT_DAYS)
                params["updated_since"] = since.strftime("%Y-%m-%dT%H:00:00Z")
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


class MCPRegistryRecent(MCPRegistry):
    """Servers published or updated in the MCP Registry during the last week."""

    name = "mcp-registry-recent"
    RECENT_DAYS = 7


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
        repo = normalize_url(homepage) if github_repo(homepage) else None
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


def first_sentence_line(text: str) -> str:
    """The first line that says something: templates often open with a heading such as "Description"."""
    lines = [re.sub(r"^[#>*\-\s]+|[*_`]+", "", ln).strip() for ln in text.splitlines()]
    return next((ln for ln in lines if len(ln.split()) >= 5 or ln.endswith((".", "!", "?"))), "")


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
            if not data["workflows"]:  # a page can hold slightly fewer rows than asked for, so only an empty one ends it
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
        summary = first_sentence_line(entry.get("description") or "")[:500] or name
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


class TemplateFolder(Connector):
    """Workflow templates that a platform publishes as JSON files in its own GitHub repository.

    We list the folder through the GitHub API, read each file once for its description and node
    count, and link to the file on GitHub. Templates are never copied or re-hosted.
    """

    name = "template-folder"
    platform = "other"
    repo = ""
    folders: tuple[str, ...] = ()
    license: str | None = None
    extensions: tuple[str, ...] = (".json",)
    import_format = "json"

    def __init__(self, *args: Any, **kwargs: Any):
        super().__init__(*args, **kwargs)
        import os

        if token := os.environ.get("GITHUB_TOKEN"):
            self.client.headers["Authorization"] = f"Bearer {token}"

    async def records(self, limit: int) -> AsyncIterator[dict[str, Any]]:
        seen = 0
        for folder in self.folders:
            listing = await self._get(f"https://api.github.com/repos/{self.repo}/contents/{folder}")
            if not isinstance(listing, list):
                raise SourceUnavailable(f"{self.name}: unexpected folder listing")
            for entry in listing:
                if seen >= limit:
                    return
                if entry.get("type") != "file" or not str(entry.get("name", "")).endswith(self.extensions):
                    continue
                try:
                    data = await self.read(entry["download_url"])
                except SourceUnavailable:
                    continue
                record = self.map(entry, data if isinstance(data, dict) else {}, folder)
                if record:
                    seen += 1
                    yield record
                await asyncio.sleep(self.delay)

    async def read(self, url: str) -> Any:
        return await self._get(url)

    def nodes(self, data: dict[str, Any]) -> list[dict[str, Any]]:
        return [n for n in data.get("nodes") or [] if isinstance(n, dict)]

    def title(self, entry: dict[str, Any], data: dict[str, Any]) -> str:
        name = str(entry["name"])
        for ext in self.extensions:
            name = name.removesuffix(ext)
        return name.strip()

    def map(self, entry: dict[str, Any], data: dict[str, Any], folder: str) -> dict[str, Any] | None:
        title = self.title(entry, data)
        if not title:
            return None
        nodes = self.nodes(data)
        description = self.description(data)
        kind = folder.rstrip("/").split("/")[-1]
        tags = [t.lower() for t in (data.get("usecases") or data.get("tags") or []) if isinstance(t, str)][:10]
        return {
            "name": f"{title} ({self.platform.capitalize()} template)",
            "slug": f"{self.platform}-template-" + slugify(f"{kind}-{title}"),
            "resource_type": "workflows",
            "categories": ["workflows"],
            "subcategories": [f"{self.platform.capitalize()} templates"],
            "summary": description or f"{title}: a {self.platform.capitalize()} {kind.rstrip('s')} template.",
            "publisher": self.repo.split("/")[0],
            "website_url": entry.get("html_url"),
            "repo_url": f"https://github.com/{self.repo}",
            "license": self.license,
            "pricing": "free",
            "tags": tags,
            "attributes": {"platform": [self.platform], "import_format": self.import_format,
                           **({"nodes": len(nodes)} if nodes else {})},
            "source": self.name,
            "source_id": entry.get("path"),
            "source_url": entry.get("html_url"),
            "information_status": "official",
        }


    def description(self, data: dict[str, Any]) -> str:
        return str(data.get("description") or "").strip().split("\n")[0][:500]


class DifyTemplates(TemplateFolder):
    """Dify app DSL files collected in svcvit/Awesome-Dify-Workflow (MIT, community-maintained).

    Dify itself does not publish its template gallery as files, so this is a community
    collection: listings are marked as community information, not official templates.
    """

    name = "dify-templates"
    platform = "dify"
    repo = "svcvit/Awesome-Dify-Workflow"
    folders = ("DSL",)
    license = "mit"
    extensions = (".yml", ".yaml")
    import_format = "yaml"

    async def read(self, url: str) -> Any:
        import yaml

        try:
            resp = await self.client.get(url)
        except httpx.HTTPError as exc:
            raise SourceUnavailable(f"{self.name}: {exc.__class__.__name__}") from exc
        if resp.status_code >= 400:
            raise SourceUnavailable(f"{self.name}: HTTP {resp.status_code}")
        try:
            data = yaml.safe_load(resp.text)
        except yaml.YAMLError as exc:
            raise SourceUnavailable(f"{self.name}: not YAML") from exc
        return data if isinstance(data, dict) else {}

    def nodes(self, data: dict[str, Any]) -> list[dict[str, Any]]:
        graph = (data.get("workflow") or {}).get("graph") if isinstance(data.get("workflow"), dict) else None
        return [n for n in (graph or {}).get("nodes") or [] if isinstance(n, dict)]

    def title(self, entry: dict[str, Any], data: dict[str, Any]) -> str:
        app = data.get("app") if isinstance(data.get("app"), dict) else {}
        return str(app.get("name") or "").strip() or super().title(entry, data)

    def description(self, data: dict[str, Any]) -> str:
        app = data.get("app") if isinstance(data.get("app"), dict) else {}
        return str(app.get("description") or "").strip().split("\n")[0][:500]

    def map(self, entry: dict[str, Any], data: dict[str, Any], folder: str) -> dict[str, Any] | None:
        if data.get("kind") not in (None, "app"):
            return None
        record = super().map(entry, data, folder)
        if record:
            mode = (data.get("app") or {}).get("mode") if isinstance(data.get("app"), dict) else None
            base = super().title(entry, data)
            slug = "dify-template-" + slugify(base)
            if not base.isascii():  # non-Latin names lose characters in the slug; keep them distinct
                import hashlib

                slug += "-" + hashlib.sha1(str(entry.get("path")).encode(), usedforsecurity=False).hexdigest()[:6]
            record["slug"] = slug
            record["publisher"] = "svcvit"
            record["information_status"] = "community"
            if mode:
                record["attributes"]["dify_mode"] = mode
                record["tags"] = [str(mode)]
        return record


class FlowiseTemplates(TemplateFolder):
    name = "flowise-templates"
    platform = "flowise"
    repo = "FlowiseAI/Flowise"
    folders = ("packages/server/marketplaces/chatflows", "packages/server/marketplaces/agentflows",
               "packages/server/marketplaces/agentflowsv2")


class LangflowTemplates(TemplateFolder):
    name = "langflow-templates"
    platform = "langflow"
    repo = "langflow-ai/langflow"
    folders = ("src/backend/base/langflow/initial_setup/starter_projects",)
    license = "mit"  # repository licence reported by GitHub

    def nodes(self, data: dict[str, Any]) -> list[dict[str, Any]]:
        inner = data.get("data") if isinstance(data.get("data"), dict) else {}
        return [n for n in inner.get("nodes") or [] if isinstance(n, dict)]


class GitHubTopics(Connector):
    """Repositories tagged with AI topics, via the GitHub search API (most-starred first).

    Unauthenticated search allows 10 requests a minute, so pages are spaced out;
    set GITHUB_TOKEN for more. GitHub returns at most 1,000 results per topic.
    """

    name = "github"
    API = "https://api.github.com/search/repositories"
    TOPICS: dict[str, tuple[str, str]] = {
        # topic: (category, subcategory)
        "mcp-server": ("mcp-servers", "Community"),
        "ai-agents": ("agents", "Open-source agents"),
        "llm-inference": ("local-inference", "Inference engines"),
        "vector-database": ("vector-databases", "Vector databases"),
        "retrieval-augmented-generation": ("rag", "RAG frameworks"),
        "llm-evaluation": ("evaluation", "Evaluation frameworks"),
        "llm-observability": ("observability", "Tracing"),
        "agent-skills": ("skills", "Skill collections"),
        "ai-coding-assistant": ("coding-agents", "Open-source coding agents"),
        # A key may add a second topic so that a broad topic stays about AI.
        "coding-agent": ("coding-agents", "Repository-level agents"),
        "claude-skills": ("skills", "Skill collections"),
        "agent-framework": ("frameworks", "Single-agent"),
        "multi-agent-systems": ("frameworks", "Multi-agent"),
        "a2a-protocol": ("orchestration", "Agent protocols"),
        "agent-orchestration": ("orchestration", "Multi-agent orchestration"),
        "ai-workflow": ("workflows", "Business automation"),
        "browser-automation topic:ai": ("browsers", "Automation libraries"),
        "browser-agent": ("browsers", "Autonomous browser agents"),
        "ai-tools": ("tools", "API integration"),
        "ocr topic:llm": ("tools", "OCR"),
        "web-scraping topic:ai": ("tools", "Web scraping"),
        "low-code topic:ai": ("low-code", "App builders"),
        "no-code topic:ai": ("low-code", "Visual agent builders"),
        "integrations topic:ai": ("integrations", "API integration"),
        "ai-sdk": ("sdks", "TypeScript / JavaScript"),
        "fine-tuning": ("tooling", "Fine-tuning"),
        "mlops": ("tooling", "Model development"),
        "llmops": ("observability", "Production evaluation"),
        "claude-code-plugin": ("plugins", "Agent plugins"),
        "vscode-extension topic:ai": ("plugins", "IDE plugins"),
        "agent-skills topic:cli": ("skill-packaging", "Installers"),
        "agent-harness": ("harness", "Agent harnesses"),
        "sandbox topic:ai-agents": ("harness", "Sandboxing"),
        "local-llm": ("local-inference", "Local runtimes"),
        "prompt-injection": ("security", "Prompt injection"),
        "llm-security": ("security", "Model security"),
        "guardrails": ("security", "Guardrails"),
        "llm-gateway": ("providers", "Model APIs"),
        "distributed-training": ("compute", "Distributed training"),
        "gpu topic:llm": ("compute", "Accelerators"),
        "paper topic:llm": ("research", "Implementations"),
        "chat-ui": ("ui", "Chat UI"),
        "generative-ui": ("ui", "Generative UI"),
        "agent-memory": ("memory", "Long-term"),
        "ai-memory": ("memory", "Long-term"),
        "speech-recognition": ("voice", "Speech recognition"),
        "text-to-speech": ("voice", "Speech synthesis"),
        "voice-ai": ("voice", "Real-time voice"),
    }
    CREATED_DAYS: int | None = None
    MIN_STARS = 0

    def query(self, topic: str) -> str:
        q = f"topic:{topic} archived:false"
        if self.CREATED_DAYS:
            q += f" created:>{(datetime.now(UTC) - timedelta(days=self.CREATED_DAYS)).date().isoformat()}"
        if self.MIN_STARS:
            q += f" stars:>={self.MIN_STARS}"
        return q

    def __init__(self, client: httpx.AsyncClient | None = None, *, delay: float = 6.5,
                 topics: list[str] | None = None):
        import os

        headers = {"User-Agent": USER_AGENT, "Accept": "application/vnd.github+json"}
        if os.environ.get("GITHUB_TOKEN"):
            headers["Authorization"] = f"Bearer {os.environ['GITHUB_TOKEN']}"
            delay = min(delay, 2.1)
        super().__init__(client or httpx.AsyncClient(timeout=30, headers=headers), delay=delay)
        self.topics = topics or list(self.TOPICS)

    async def records(self, limit: int) -> AsyncIterator[dict[str, Any]]:
        per_topic = max(1, limit // len(self.topics))
        seen, failed, asked = 0, [], False
        for topic in self.topics:
            page, got = 1, 0
            while got < per_topic and seen < limit and page <= 10:
                n = min(100, per_topic - got)
                if asked:  # one pause between requests keeps within the search limit
                    await asyncio.sleep(self.delay)
                asked = True
                try:
                    data = await self._get(self.API, {"q": self.query(topic), "sort": "stars",
                                                      "order": "desc", "per_page": n, "page": page})
                except SourceUnavailable as exc:  # one topic failing must not hide the topics after it
                    failed.append(f"{topic} ({exc})")
                    break
                items = data.get("items") if isinstance(data, dict) else None
                if not isinstance(items, list):
                    raise SourceUnavailable("github: unexpected response shape")
                for item in items:
                    record = self.map(item, topic)
                    if record:
                        got += 1
                        seen += 1
                        yield record
                if len(items) < n:
                    break
                page += 1
        if failed:
            raise SourceUnavailable(f"{self.name}: {len(failed)} of {len(self.topics)} topics failed: "
                                    + "; ".join(failed[:5]))

    @staticmethod
    def language(repo: dict[str, Any], category: str) -> dict[str, list[str]]:
        """GitHub's main language, where the category has that filter (a dataset's languages are human ones)."""
        facet = BY_SLUG[category].facet("languages") if category in BY_SLUG else None
        name = str(repo.get("language") or "").lower()
        if not name or not facet or not facet.options or name in ("html", "css", "jupyter notebook", "shell", "mdx"):
            return {}
        return {"languages": [name if name in facet.options else "other"]}

    @staticmethod
    def upkeep(pushed: Any) -> str:
        at = _parse_dt(pushed)
        if at is None:
            return "unknown"
        days = (datetime.now(UTC) - at).days
        return "active" if days <= ACTIVE_DAYS else "maintained" if days <= STALE_DAYS else "unmaintained"

    @classmethod
    def map(cls, repo: dict[str, Any], topic: str, place: tuple[str, str] | None = None) -> dict[str, Any] | None:
        full = repo.get("full_name")
        if not full or repo.get("fork") or repo.get("archived") or repo.get("private"):
            return None
        category, sub = place or cls.TOPICS[topic]
        spdx = ((repo.get("license") or {}).get("spdx_id") or "").lower()
        homepage = repo.get("homepage") or None
        return {
            "name": repo.get("name") or full.split("/")[-1],
            "slug": "gh-" + slugify(full),
            "resource_type": category,
            "categories": [category],
            "subcategories": [sub],
            "summary": (repo.get("description") or "").strip()[:500],
            "publisher": (repo.get("owner") or {}).get("login") or full.split("/")[0],
            "repo_url": f"https://github.com/{full}",
            "website_url": homepage if homepage and homepage.startswith("https://") else None,
            "license": spdx if spdx and spdx != "noassertion" else None,
            "pricing": "unknown",
            "tags": [t for t in (repo.get("topics") or []) if t != topic][:12],
            "attributes": {"github_stars": int(repo.get("stargazers_count") or 0), **cls.language(repo, category)},
            "maintenance_status": cls.upkeep(repo.get("pushed_at")),
            "popularity": int(repo.get("stargazers_count") or 0),
            "source": "github",
            "source_id": full,
            "source_url": f"https://github.com/{full}",
            "information_status": "extracted",
            "released_at": _parse_dt(repo.get("created_at")),
        }


class GitHubNew(GitHubTopics):
    """Repositories created in the last 30 days that already have stars, per topic."""

    name = "github-new"
    CREATED_DAYS = 30
    MIN_STARS = 10


class NpmPackages(Connector):
    """npm packages by keyword (``registry.npmjs.org/-/v1/search``)."""

    name = "npm"
    API = "https://registry.npmjs.org/-/v1/search"
    KEYWORDS: dict[str, tuple[str, str]] = {
        "mcp-server": ("mcp-servers", "Community"),
        "ai-sdk": ("sdks", "TypeScript SDKs"),
        "llm": ("sdks", "TypeScript SDKs"),
    }

    async def records(self, limit: int) -> AsyncIterator[dict[str, Any]]:
        per_kw = max(1, limit // len(self.KEYWORDS))
        seen = 0
        for keyword in self.KEYWORDS:
            offset = 0
            while offset < per_kw and seen < limit:
                size = min(250, per_kw - offset)
                data = await self._get(self.API, {"text": f"keywords:{keyword}", "size": size, "from": offset,
                                                  "popularity": 1.0})
                objects = data.get("objects") if isinstance(data, dict) else None
                if not isinstance(objects, list):
                    raise SourceUnavailable("npm: unexpected response shape")
                for obj in objects:
                    record = self.map(obj, keyword)
                    if record:
                        seen += 1
                        yield record
                if len(objects) < size:
                    break
                offset += size
                await asyncio.sleep(self.delay)

    @staticmethod
    def maker(name: str, username: str | None, repo: str | None) -> str | None:
        """Who publishes a package. npm names the robot when a release is automated, so
        that is replaced by the package's scope or the owner of its repository."""
        if username and username.lower() not in ("github actions", "github-actions", "gitlab ci/cd"):
            return username
        if name.startswith("@"):
            return name.split("/")[0].lstrip("@")
        owner = re.match(r"https://(?:github|gitlab)\.com/([^/]+)/", repo or "")
        return owner.group(1) if owner else None

    @classmethod
    def map(cls, obj: dict[str, Any], keyword: str, place: tuple[str, str] | None = None) -> dict[str, Any] | None:
        pkg = obj.get("package") or {}
        name = pkg.get("name")
        if not name or (obj.get("flags") or {}).get("deprecated") or (obj.get("flags") or {}).get("insecure"):
            return None
        category, sub = place or cls.KEYWORDS[keyword]
        links = pkg.get("links") or {}
        repo = links.get("repository") or ""
        repo = normalize_url(repo.removeprefix("git+")) if repo else None
        homepage = links.get("homepage")
        lic = pkg.get("license")
        attrs: dict[str, Any] = {}
        if category == "mcp-servers":
            attrs["install"] = ["npm"]
        else:
            attrs["registry"] = ["npm"]
        monthly = int((obj.get("downloads") or {}).get("monthly") or 0)
        return {
            "name": name,
            "slug": "npm-" + slugify(name),
            "resource_type": category,
            "categories": [category],
            "subcategories": [sub],
            "summary": (pkg.get("description") or "").strip()[:500],
            "publisher": cls.maker(name, (pkg.get("publisher") or {}).get("username"), repo),
            "repo_url": repo,
            "website_url": homepage if homepage and homepage.startswith("https://") and homepage != repo else None,
            "package": {"npm": name},
            "install": f"npm install {name}",
            "version": pkg.get("version"),
            "license": lic.lower() if isinstance(lic, str) else None,
            "pricing": "free",
            "tags": [k.lower() for k in (pkg.get("keywords") or []) if isinstance(k, str)][:12],
            "attributes": attrs,
            "popularity": monthly,
            "source": "npm",
            "source_id": name,
            "source_url": links.get("npm") or f"https://www.npmjs.com/package/{name}",
            "information_status": "extracted",
            "released_at": _parse_dt(pkg.get("date")),
        }


class FreeHub(Connector):
    """What our editors keep in the free hubs. Nothing is fetched."""

    name = "free-hub"

    async def records(self, limit: int) -> AsyncIterator[dict[str, Any]]:
        from app.catalogue import free_listings

        for record in free_listings.records():
            yield record


CONNECTORS: dict[str, type[Connector]] = {c.name: c for c in (FreeHub, HuggingFaceModels, HuggingFaceTrending, HuggingFaceDatasets, HuggingFaceDatasetsTrending, MCPRegistry, MCPRegistryRecent, Smithery, N8nTemplates, GitHubTopics, GitHubNew, NpmPackages, FlowiseTemplates, LangflowTemplates, DifyTemplates, UCIDatasets, DataGovDatasets, KaggleDatasets)}


# Which public signal a connector's ``popularity`` holds, for trend snapshots.
SNAPSHOT_METRIC = {"huggingface": "hf_downloads", "huggingface-trending": "hf_downloads",
                   "huggingface-datasets": "hf_downloads", "huggingface-datasets-trending": "hf_downloads",
                   "github": "github_stars", "github-new": "github_stars", "npm": "npm_downloads"}


async def ingest(db: AsyncSession, connector: Connector, limit: int = 200) -> IngestStats:
    """Pull up to ``limit`` records and upsert them. One bad record never aborts the run."""
    stats = IngestStats(source=connector.name)
    try:
        async for record in connector.records(limit):
            stats.seen += 1
            try:
                async with db.begin_nested():
                    resource, action = await service.upsert(db, record)
                    metric = SNAPSHOT_METRIC.get(connector.name)
                    if metric and resource is not None and resource.id is not None:
                        from app.intel.trends import snapshot

                        await snapshot(db, resource.id, metric, record.get("popularity"))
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
