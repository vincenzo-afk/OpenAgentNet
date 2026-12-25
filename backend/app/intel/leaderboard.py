"""Independent benchmark scores from the Open LLM Leaderboard v2 (Hugging Face).

Hugging Face ran these evaluations itself; the leaderboard stopped taking
submissions and its results dataset (``open-llm-leaderboard/contents``) was last
changed in March 2025, so every score is labelled as an archived snapshot. Rows
are read through the public datasets-server API and attached to catalogue
listings whose Hugging Face id matches.
"""

from __future__ import annotations

import asyncio
from typing import Any

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.catalogue.connectors import MAX_RATE_WAIT, USER_AGENT, SourceUnavailable, rate_limit_wait
from app.models.catalogue import CatalogueResource as R

ROWS = "https://datasets-server.huggingface.co/rows"
DATASET = "open-llm-leaderboard/contents"
SOURCE_URL = "https://huggingface.co/spaces/open-llm-leaderboard/open_llm_leaderboard"
BENCHES = ("IFEval", "BBH", "MATH Lvl 5", "GPQA", "MUSR", "MMLU-PRO")


def _average(row: dict[str, Any]) -> float | None:
    for k, v in row.items():
        if k.startswith("Average") and isinstance(v, (int, float)):
            return round(float(v), 2)
    return None


def map_row(row: dict[str, Any]) -> tuple[str, dict[str, Any]] | None:
    name = row.get("fullname")
    if not isinstance(name, str) or "/" not in name or row.get("Flagged"):
        return None
    scores = {b: round(float(row[b]), 2) for b in BENCHES if isinstance(row.get(b), (int, float))}
    if not scores:
        return None
    return name, {"average": _average(row), "scores": scores, "precision": row.get("Precision"),
                  "submitted": row.get("Submission Date"), "model_sha": row.get("Model sha"),
                  "source": "Open LLM Leaderboard v2 (Hugging Face; archived March 2025)", "url": SOURCE_URL}


async def fetch(client: httpx.AsyncClient | None = None, page: int = 100, delay: float = 1.0) -> dict[str, dict]:
    client = client or httpx.AsyncClient(timeout=30, headers={"User-Agent": USER_AGENT})
    out: dict[str, dict] = {}
    offset, total, waits = 0, None, 0
    while total is None or offset < total:
        try:
            resp = await client.get(ROWS, params={"dataset": DATASET, "config": "default", "split": "train",
                                                  "offset": offset, "length": page})
        except httpx.HTTPError as exc:
            raise SourceUnavailable(f"leaderboard: {exc.__class__.__name__}") from exc
        wait = rate_limit_wait(resp)
        if wait is not None and wait <= MAX_RATE_WAIT and waits < 6:
            waits += 1
            await asyncio.sleep(wait)
            continue
        if resp.status_code >= 400:
            raise SourceUnavailable(f"leaderboard: HTTP {resp.status_code}")
        data = resp.json()
        total = int(data.get("num_rows_total") or 0)
        rows = data.get("rows") or []
        if not rows:
            break
        for r in rows:
            m = map_row(r.get("row") or {})
            # Several precisions can exist for one model; keep the best average.
            if m and (m[0] not in out or (m[1]["average"] or 0) > (out[m[0]]["average"] or 0)):
                out[m[0]] = m[1]
        offset += len(rows)
        await asyncio.sleep(delay)
    return out


async def attach(db: AsyncSession, scores: dict[str, dict]) -> dict[str, int]:
    rows = (await db.execute(select(R).where(R.source == "huggingface", R.source_id.in_(list(scores)))
                             )).scalars().all()
    for r in rows:
        r.attributes = {**(r.attributes or {}), "leaderboard": scores[r.source_id]}
    await db.commit()
    return {"leaderboard_models": len(scores), "matched_listings": len(rows)}
