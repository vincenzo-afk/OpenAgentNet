"""Where arena records are kept: PostgreSQL for the full server, one file for the local preview.

A record is never changed or deleted. When a source stops showing a result, the record gets ``gone_at`` and
stays as history; a new score is a new record. A source that fails, or suddenly shows less than half of what
it had, changes nothing.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import os
import time
from collections import defaultdict
from collections.abc import Callable, Iterable
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

from sqlalchemy import func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.arena import registry as reg
from app.arena import sources
from app.arena.board import Board
from app.models.arena import ArenaRecord, ArenaRun
from app.models.catalogue import CatalogueResource
from app.models.intel import ModelPrice

log = logging.getLogger(__name__)
Doc = dict[str, Any]
KEEP_BOARD = 600.0  # seconds before the catalogue's facts and prices are read again
# What makes a result a different result. Dates, links and vote counts may be corrected without that.
IDENTITY = ("kind", "track", "name", "hf", "paper", "score", "lo", "hi", "setup", "hardware", "unit", "rate")


def record_id(source: str, r: Doc) -> str:
    parts = {k: r[k] for k in (IDENTITY if r["kind"] != "meta" else ("kind", "name", "hf")) if r.get(k) is not None}
    return hashlib.sha256((source + json.dumps(parts, sort_keys=True, ensure_ascii=False)).encode()).hexdigest()[:32]


def due(runs: dict[str, Doc], name: str, at: datetime) -> bool:
    """A source is read again after its own number of days; one that failed, after six hours."""
    states = [runs.get(s) or {} for s in sources.covers([name])]
    if any(not s.get("at") for s in states):
        return True
    if any(not s.get("error") and s["at"] < reg.CHANGED.get(source, "") <= at.isoformat() for source, s in zip(sources.covers([name]), states)):
        return True
    wait = timedelta(hours=6) if any(s.get("error") for s in states) else timedelta(days=min(reg.SOURCES[s]["days"] for s in sources.covers([name])))
    return at - min(datetime.fromisoformat(s["at"]) for s in states) >= wait


def complete(new: int, had: int) -> bool:
    return new * 2 >= had


def _day(value: Any) -> str | None:
    if isinstance(value, (datetime, date)):
        return value.isoformat()[:10]
    return str(value)[:10] if value else None


def fact(slug: str, name: str, attributes: Doc | None, license_: str | None, released: Any) -> Doc:
    a = attributes or {}
    return {"slug": slug, "name": name, "hf": a.get("hf_id"), "license": license_, "released": _day(released), "params_b": a.get("parameters_b"),
            "context": a.get("context_window"), "vram_gb": a.get("min_vram_gb"), "modalities": a.get("modalities") or None, "tools": a.get("tool_calling") or None,
            "hardware": a.get("hardware") or None, "formats": sorted({*(a.get("quantizations") or ()), *(a.get("inference_engines") or ())}) or None}


def price(p: Any) -> Doc:
    return {"model_id": p.model_id, "name": p.name, "hf": p.hf_id, "prompt": p.prompt_usd_per_mtok, "completion": p.completion_usd_per_mtok,
            "context": p.context_length, "at": _day(p.taken_at)}


# ------------------------------------------------------------------ file --
class ArenaFile:
    def __init__(self, path: Path):
        self.path = path
        self.records: dict[str, dict[str, Doc]] = {}  # source -> id -> record
        self.runs: dict[str, Doc] = {}
        self._loaded = False
        self._board: Board | None = None
        self._built = 0.0
        self._lock = asyncio.Lock()

    def load(self) -> None:
        if not self._loaded and self.path.exists():
            data = json.loads(self.path.read_text(encoding="utf-8"))
            self.records, self.runs = data["records"], data["runs"]
        self._loaded = True

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        with tmp.open("w", encoding="utf-8") as f:
            json.dump({"runs": self.runs, "records": self.records}, f, ensure_ascii=False)
        os.replace(tmp, self.path)

    def merge(self, source: str, found: Iterable[Doc], at: datetime) -> int:
        have, stamp = self.records.setdefault(source, {}), at.isoformat()
        new = {record_id(source, r): r for r in found}
        if not complete(len(new), sum(1 for r in have.values() if not r.get("gone_at"))):
            raise sources.Unavailable(f"{source}: only {len(new)} records, which looks incomplete")
        for key, r in new.items():
            have[key] = {**r, "seen_at": (have.get(key) or {}).get("seen_at") or stamp}
        for key, r in have.items():
            if key not in new and not r.get("gone_at"):
                r["gone_at"] = stamp
        return len(new)

    async def refresh(self, names: Iterable[str] | None = None) -> int:
        """Read the sources whose turn it is, one after another."""
        await asyncio.to_thread(self.load)
        total, changed = 0, False
        for name in names or sources.READERS:
            at = datetime.now(UTC)
            if names is None and not due(self.runs, name, at):
                continue
            changed = True
            try:
                for source, found in (await sources.read(name)).items():
                    n = self.merge(source, found, at)
                    self.runs[source] = {"at": at.isoformat(), "ok_at": at.isoformat(), "count": n, "error": None}
                    total += n
                log.info("arena %s: read", name)
            except sources.Unavailable as exc:
                log.warning("arena: %s", exc)
                for source in sources.covers([name]):
                    self.runs[source] = {**(self.runs.get(source) or {}), "at": at.isoformat(), "error": str(exc)[:300]}
        if changed:
            await asyncio.to_thread(self.save)
            self._built = 0.0
        return total

    async def board(self, facts: Callable[[], list[Doc]], prices: Callable[[], list[Doc]]) -> Board:
        if self._board and self._built and time.monotonic() - self._built < KEEP_BOARD:
            return self._board
        async with self._lock:
            if self._board is None or not self._built or time.monotonic() - self._built >= KEEP_BOARD:
                await asyncio.to_thread(self.load)
                known, listed, started = facts(), prices(), time.monotonic()
                rows = [r for of in self.records.values() for r in of.values()]
                self._board = await asyncio.to_thread(build, rows, dict(self.runs), known, listed)
                self._built = started
        return self._board


def build(rows: list[Doc], runs: dict[str, Doc], facts: list[Doc], prices: list[Doc]) -> Board:
    return Board([r for r in rows if not r.get("gone_at")], gone=[r for r in rows if r.get("gone_at")], runs=runs, facts=facts, prices=prices)


# ------------------------------------------------------------- PostgreSQL --
async def _runs(db: AsyncSession) -> dict[str, Doc]:
    return {r.source: {"at": r.at.isoformat(), "ok_at": r.ok_at.isoformat() if r.ok_at else None, "count": r.count, "error": r.error}
            for r in (await db.execute(select(ArenaRun))).scalars()}


async def merge(db: AsyncSession, source: str, found: Iterable[Doc], at: datetime) -> int:
    new = {record_id(source, r): r for r in found}
    live = set((await db.execute(select(ArenaRecord.id).where(ArenaRecord.source == source, ArenaRecord.gone_at.is_(None)))).scalars())
    if not complete(len(new), len(live)):
        raise sources.Unavailable(f"{source}: only {len(new)} records, which looks incomplete")
    rows = [{"id": k, "kind": r["kind"], "source": source, "track": r.get("track"), "name": r["name"], "score": r.get("score", r.get("rate")), "doc": r, "seen_at": at}
            for k, r in new.items()]
    for i in range(0, len(rows), 1000):
        q = insert(ArenaRecord).values(rows[i: i + 1000])
        await db.execute(q.on_conflict_do_update(index_elements=["id"], set_={"doc": q.excluded.doc, "gone_at": None}))
    missing = list(live - new.keys())
    for i in range(0, len(missing), 1000):
        await db.execute(update(ArenaRecord).where(ArenaRecord.id.in_(missing[i: i + 1000])).values(gone_at=at))
    return len(new)


async def _note(db: AsyncSession, source: str, at: datetime, count: int | None, error: str | None) -> None:
    ok = {"ok_at": at, "count": count} if error is None else {}
    q = insert(ArenaRun).values(source=source, at=at, error=error, **ok)
    await db.execute(q.on_conflict_do_update(index_elements=["source"], set_={"at": at, "error": error, **ok}))


async def refresh(db: AsyncSession, names: Iterable[str] | None = None) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for name in names or sources.READERS:
        at = datetime.now(UTC)
        if names is None and not due(await _runs(db), name, at):
            continue
        try:
            for source, found in (await sources.read(name)).items():
                out[source] = await merge(db, source, found, at)
                await _note(db, source, at, out[source], None)
            await db.commit()
        except sources.Unavailable as exc:
            await db.rollback()
            for source in sources.covers([name]):
                out[source] = {"error": str(exc)[:300]}
                await _note(db, source, at, None, str(exc)[:300])
            await db.commit()
    return out


class SqlBoards:
    """One board per process, built again when a source was read or after ten minutes."""

    def __init__(self) -> None:
        self.current: Board | None = None
        self.stamp: datetime | None = None
        self.built = 0.0
        self.lock = asyncio.Lock()

    async def get(self, db: AsyncSession) -> Board:
        if self.current and time.monotonic() - self.built < 60:
            return self.current
        async with self.lock:
            if self.current and time.monotonic() - self.built < 60:
                return self.current
            stamp = (await db.execute(select(func.max(ArenaRun.at)))).scalar()
            if self.current is None or stamp != self.stamp or time.monotonic() - self.built >= KEEP_BOARD:
                self.current = await self._load(db)
                self.stamp, self.built = stamp, time.monotonic()
        return self.current

    @staticmethod
    async def _load(db: AsyncSession) -> Board:
        rows = [{**doc, "seen_at": seen.isoformat(), "gone_at": gone.isoformat() if gone else None}
                for doc, seen, gone in await db.execute(select(ArenaRecord.doc, ArenaRecord.seen_at, ArenaRecord.gone_at))]
        hf = CatalogueResource.attributes["hf_id"].astext
        wanted = {r["hf"] for r in rows if r.get("hf")}
        by_name: defaultdict[str, list[Doc]] = defaultdict(list)
        found = await db.execute(select(CatalogueResource.slug, CatalogueResource.name, CatalogueResource.attributes, CatalogueResource.license, CatalogueResource.released_at)
                                 .where(CatalogueResource.resource_type == "models", hf.is_not(None)))
        for r in found:
            by_name["all" if r.attributes.get("hf_id") not in wanted else "exact"].append(fact(*r))
        latest = select(ModelPrice).distinct(ModelPrice.model_id).order_by(ModelPrice.model_id, ModelPrice.taken_at.desc())
        prices = [price(p) for p in (await db.execute(latest)).scalars() if p.available]
        return await asyncio.to_thread(build, rows, await _runs(db), by_name["exact"] + by_name["all"], prices)
