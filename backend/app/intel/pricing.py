"""Hosted-model price and availability history from OpenRouter's public model list.

OpenRouter publishes list prices per token for every model it routes to
(``openrouter.ai/api/v1/models``, no key needed). A row is written only when a
model first appears, when its price or context length changes, or when it is no
longer listed, so the table is a change log rather than a daily copy. Prices are
OpenRouter's prices; a provider's own price can differ.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

import httpx
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.catalogue.connectors import USER_AGENT, SourceUnavailable
from app.models.intel import ModelPrice as P

API = "https://openrouter.ai/api/v1/models"
SOURCE = "openrouter"


def _per_mtok(v: Any) -> float | None:
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return round(f * 1_000_000, 6) if f >= 0 else None  # -1 means "variable" on OpenRouter


def map_model(m: dict[str, Any]) -> dict[str, Any] | None:
    if not m.get("id") or not m.get("name"):
        return None
    pricing = m.get("pricing") if isinstance(m.get("pricing"), dict) else {}
    return {"model_id": str(m["id"])[:300], "name": str(m["name"])[:300],
            "hf_id": m.get("hugging_face_id") or None,
            "prompt_usd_per_mtok": _per_mtok(pricing.get("prompt")),
            "completion_usd_per_mtok": _per_mtok(pricing.get("completion")),
            "context_length": m.get("context_length") if isinstance(m.get("context_length"), int) else None}


def changed(prev: P | None, cur: dict[str, Any]) -> bool:
    if prev is None or not prev.available:
        return True
    return any(getattr(prev, k) != cur[k] for k in ("prompt_usd_per_mtok", "completion_usd_per_mtok",
                                                     "context_length", "name"))


async def _latest(db: AsyncSession) -> dict[str, P]:
    sub = (select(P.model_id, func.max(P.taken_at).label("t")).where(P.source == SOURCE)
           .group_by(P.model_id).subquery())
    rows = (await db.execute(select(P).join(sub, (P.model_id == sub.c.model_id) & (P.taken_at == sub.c.t))
                             .where(P.source == SOURCE))).scalars().all()
    return {r.model_id: r for r in rows}


async def snapshot(db: AsyncSession, client: httpx.AsyncClient | None = None) -> dict[str, int]:
    client = client or httpx.AsyncClient(timeout=30, headers={"User-Agent": USER_AGENT})
    try:
        resp = await client.get(API)
    except httpx.HTTPError as exc:
        raise SourceUnavailable(f"openrouter: {exc.__class__.__name__}") from exc
    if resp.status_code >= 400:
        raise SourceUnavailable(f"openrouter: HTTP {resp.status_code}")
    items = [x for x in (map_model(m) for m in (resp.json() or {}).get("data") or []) if x]
    if len(items) < 10:  # an empty or truncated answer must not mark every model as withdrawn
        raise SourceUnavailable("openrouter: model list looks incomplete; nothing recorded")
    latest = await _latest(db)
    now = datetime.now(UTC)
    added = changes = removed = 0
    seen = set()
    for cur in items:
        seen.add(cur["model_id"])
        prev = latest.get(cur["model_id"])
        if changed(prev, cur):
            added += prev is None
            changes += prev is not None
            db.add(P(source=SOURCE, available=True, taken_at=now, **cur))
    for mid, prev in latest.items():
        if mid not in seen and prev.available:
            db.add(P(source=SOURCE, model_id=mid, name=prev.name, hf_id=prev.hf_id, available=False, taken_at=now,
                     prompt_usd_per_mtok=prev.prompt_usd_per_mtok, completion_usd_per_mtok=prev.completion_usd_per_mtok,
                     context_length=prev.context_length))
            removed += 1
    await db.commit()
    return {"listed": len(items), "new_models": added, "changed": changes, "withdrawn": removed}


def row(p: P) -> dict[str, Any]:
    return {"model_id": p.model_id, "name": p.name, "hf_id": p.hf_id, "available": p.available,
            "prompt_usd_per_mtok": p.prompt_usd_per_mtok, "completion_usd_per_mtok": p.completion_usd_per_mtok,
            "context_length": p.context_length, "at": p.taken_at.isoformat(), "source": p.source}


async def current(db: AsyncSession, q: str = "", sort: str = "name", limit: int = 200) -> dict[str, Any]:
    latest = list((await _latest(db)).values())
    if q:
        ql = q.lower()
        latest = [p for p in latest if ql in p.model_id.lower() or ql in p.name.lower()]
    key = {"name": lambda p: p.name.lower(),
           "input": lambda p: (p.prompt_usd_per_mtok is None, p.prompt_usd_per_mtok or 0),
           "output": lambda p: (p.completion_usd_per_mtok is None, p.completion_usd_per_mtok or 0),
           "context": lambda p: -(p.context_length or 0)}.get(sort, lambda p: p.name.lower())
    latest.sort(key=key)
    return {"items": [row(p) for p in latest[:limit]], "total": len(latest), "source": "OpenRouter list prices"}


async def history(db: AsyncSession, model_id: str) -> list[dict[str, Any]]:
    rows = (await db.execute(select(P).where(P.source == SOURCE, P.model_id == model_id)
                             .order_by(P.taken_at.asc()))).scalars().all()
    return [row(p) for p in rows]


async def recent_changes(db: AsyncSession, limit: int = 50) -> list[dict[str, Any]]:
    """Latest price changes and withdrawals (first sightings are not counted as changes)."""
    rows = (await db.execute(select(P).where(P.source == SOURCE).order_by(P.taken_at.desc()).limit(limit * 4))
            ).scalars().all()
    firsts = dict((await db.execute(select(P.model_id, func.min(P.taken_at)).where(P.source == SOURCE)
                                    .group_by(P.model_id))).all())
    return [row(p) for p in rows if p.taken_at != firsts.get(p.model_id)][:limit]


async def for_hf_id(db: AsyncSession, hf_id: str) -> list[dict[str, Any]]:
    ids = (await db.execute(select(P.model_id).where(P.source == SOURCE, P.hf_id == hf_id).distinct())).scalars().all()
    return [{"model_id": m, "history": await history(db, m)} for m in ids]
