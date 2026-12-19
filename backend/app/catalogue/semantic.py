"""Optional meaning-based search: embeddings from any OpenAI-compatible /embeddings endpoint.

Off unless ``CATALOGUE_EMBEDDING_URL`` is set. When the embedding server is down,
search quietly falls back to keyword matching, so it can never break the catalogue.
"""

from __future__ import annotations

import hashlib
import logging
import time

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.models.catalogue import EMBEDDING_DIM, CatalogueResource

logger = logging.getLogger(__name__)
R = CatalogueResource
_cache: dict[str, list[float]] = {}
_down_until = 0.0


def enabled() -> bool:
    return bool(get_settings().catalogue_embedding_url)


def document_text(r: CatalogueResource) -> str:
    """What a listing means, in prose: the text that gets embedded."""
    parts = [r.name, r.summary or "", " ".join(r.categories or []), " ".join(r.subcategories or []),
             " ".join(r.tags or []), (r.description or "")[:1500]]
    return "\n".join(p for p in parts if p)


def _hash(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()[:32]


async def embed(texts: list[str], client: httpx.AsyncClient | None = None) -> list[list[float]]:
    s = get_settings()
    headers = {"Authorization": f"Bearer {s.catalogue_embedding_api_key}"} if s.catalogue_embedding_api_key else {}
    own = client is None
    client = client or httpx.AsyncClient(timeout=30)
    try:
        resp = await client.post(s.catalogue_embedding_url.rstrip("/") + "/embeddings",
                                 json={"model": s.catalogue_embedding_model, "input": texts}, headers=headers)
        resp.raise_for_status()
        vectors = [d["embedding"] for d in sorted(resp.json()["data"], key=lambda d: d.get("index", 0))]
    finally:
        if own:
            await client.aclose()
    if len(vectors) != len(texts) or any(len(v) != EMBEDDING_DIM for v in vectors):
        raise ValueError(f"Embedding model must return {EMBEDDING_DIM} dimensions per input")
    return vectors


async def query_vector(text: str) -> list[float] | None:
    """Embedding for a search query, or None (disabled, or the server failed recently)."""
    global _down_until
    if not enabled() or not text or time.monotonic() < _down_until:
        return None
    key = text.lower().strip()
    if key in _cache:
        return _cache[key]
    try:
        vector = (await embed([key]))[0]
    except Exception as exc:  # noqa: BLE001 - search must keep working without embeddings
        logger.warning("Catalogue embedding unavailable, using keyword search: %s", exc)
        _down_until = time.monotonic() + 60
        return None
    if len(_cache) > 2000:
        _cache.clear()
    _cache[key] = vector
    return vector


async def embed_missing(db: AsyncSession, *, batch: int = 32, limit: int = 5000) -> dict[str, int]:
    """Embed listings that have no embedding or whose text changed since."""
    rows = (
        await db.execute(select(R).where(R.hidden.is_(False)).limit(limit))
    ).scalars().all()
    todo = [(r, document_text(r)) for r in rows]
    todo = [(r, t) for r, t in todo if r.embedding_hash != _hash(t) or r.embedding_hash is None]
    async with httpx.AsyncClient(timeout=60) as client:
        for i in range(0, len(todo), batch):
            chunk = todo[i:i + batch]
            vectors = await embed([t for _, t in chunk], client)
            for (r, t), v in zip(chunk, vectors, strict=True):
                r.embedding, r.embedding_hash = v, _hash(t)
            await db.commit()
    return {"seen": len(rows), "embedded": len(todo)}


__all__ = ["document_text", "embed", "embed_missing", "enabled", "query_vector"]
