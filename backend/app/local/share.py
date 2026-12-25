"""Take a part of the locally gathered catalogue somewhere else.

    python -m app.local.share export --most 45000 share.json.gz    # the best of every category, with all news and scores
    python -m app.local.share load share.json.gz                   # into the database at DATABASE_URL; what is there already stays

A free database holds half a gigabyte and a small server two gigabytes of memory, so everything does not fit there.
"""

from __future__ import annotations

import argparse
import asyncio
import gzip
import json
import uuid
from collections import defaultdict
from collections.abc import Iterable, Iterator
from datetime import datetime
from pathlib import Path
from typing import Any

from app.catalogue import facts
from app.catalogue.identity import build_search_text
from app.local.store import SECTIONS, Row, _decode, default_path

Doc = dict[str, Any]
PRIVATE = ("clicks", "places")  # what visitors opened, and where this machine's gathering stopped


def choose(resources: dict[str, Doc], most: int, always: Iterable[str] = ()) -> list[str]:
    """An equal share for every category, and what a small one leaves goes to the others. Best known first."""
    shelves: defaultdict[str, list[str]] = defaultdict(list)
    chosen = {s: None for s in always if s in resources}
    chosen |= {slug: None for slug, r in resources.items() if r.get("source") == "editorial" or (r.get("attributes") or {}).get("free_gpu")}
    for slug in sorted(resources, key=lambda s: -facts.standing(resources[s].get("source"), resources[s].get("popularity") or 0)):
        shelves[resources[slug]["resource_type"]].append(slug)
    queues = [iter(v) for v in shelves.values()]
    while queues and len(chosen) < most:
        for q in list(queues):
            slug = next((s for s in q if s not in chosen), None)
            if slug is None:
                queues.remove(q)
            elif len(chosen) < most:
                chosen[slug] = None
    return list(chosen)


def pick(data: Doc, most: int) -> Doc:
    linked = {x for rel in data.get("relations", ()) for x in (rel["from"], rel["to"])}
    keep = choose(data["resources"], most, linked)
    out = {k: data[k] for k in SECTIONS if k in data and k not in PRIVATE}
    out["resources"] = {s: {k: v for k, v in data["resources"][s].items() if k != "search_text" and v not in (None, "", [], {})} for s in keep}
    for r in out["resources"].values():  # fields the store expects to be there
        for key, empty in (("tags", []), ("attributes", {}), ("categories", []), ("versions", []), ("sources", {}), ("verification", {}), ("package", {})):
            r.setdefault(key, empty)
    out["releases"] = {k: v for k, v in data.get("releases", {}).items() if v["slug"] in out["resources"]}
    out["snapshots"] = {k: v for k, v in data.get("snapshots", {}).items() if k in out["resources"]}
    return out


def export(most: int, target: Path) -> Doc:
    source = default_path()
    with source.open(encoding="utf-8") as f:
        out = pick(json.load(f), most)
    arena = source.with_name("arena.json")
    if arena.exists():
        out["arena"] = json.loads(arena.read_text(encoding="utf-8"))
    with gzip.open(target, "wt", encoding="utf-8", compresslevel=6) as f:
        f.write(json.dumps(out, ensure_ascii=False, separators=(",", ":")))
    return {"listings": len(out["resources"]), "bytes": target.stat().st_size}


def read(archive: Path) -> Doc:
    with gzip.open(archive, "rb") as f:
        return json.loads(f.read(), object_hook=_decode)


# ------------------------------------------------------------- into the database --
def rows_for(model: Any, docs: Iterable[Doc]) -> Iterator[Doc]:
    """Only the columns the table has. Every row names the same ones, because they are inserted together."""
    columns = [c for c in model.__table__.columns if c.computed is None and c.name != "embedding"]
    for doc in docs:
        row = {}
        for c in columns:
            value = doc.get(c.name)
            if value is None and c.default is not None:
                value = c.default.arg(None) if c.default.is_callable else c.default.arg
            row[c.name] = value
        yield row


def _id(value: Any) -> uuid.UUID:
    return value if isinstance(value, uuid.UUID) else uuid.UUID(str(value))


async def load(archive: Path) -> dict[str, int]:
    from sqlalchemy import select
    from sqlalchemy.dialects.postgresql import insert

    from app.core.database import get_session_factory
    from app.intel import papers, prompts
    from app.models.arena import ArenaRecord, ArenaRun
    from app.models.catalogue import CatalogueRelation, CatalogueResource, CatalogueSourceRecord, CatalogueVersion
    from app.models.intel import Announcement, Hackathon, MetricSnapshot, ModelPrice, Prompt, ResearchPaper, ResourceRelease

    data = read(archive)
    done: dict[str, int] = {}
    async with get_session_factory()() as db:

        async def put(model: Any, docs: Iterable[Doc], at_once: int = 500) -> None:
            rows = list(rows_for(model, docs))
            # One statement for many rows: a database far away answers once for all of them, not once for each.
            at_once = min(at_once, 30_000 // len(rows[0])) if rows else at_once  # it takes 32,767 values at most
            for i in range(0, len(rows), at_once):
                await db.execute(insert(model).values(rows[i: i + at_once]).on_conflict_do_nothing())
                await db.commit()
            done[model.__tablename__] = len(rows)

        listings = data["resources"].values()
        await put(CatalogueResource, ({**r, "id": _id(r["id"]), "network_agent_id": None, "search_text": build_search_text(r)} for r in listings))
        ids = dict((await db.execute(select(CatalogueResource.slug, CatalogueResource.id))).all())
        await put(CatalogueSourceRecord, ({"resource_id": ids[s], "source": name, "content_hash": "", **found} for s, r in data["resources"].items() if s in ids
                                          for name, found in r["sources"].items()))
        await put(CatalogueVersion, ({"resource_id": ids[s], **v} for s, r in data["resources"].items() if s in ids for v in r["versions"]))
        await put(CatalogueRelation, ({**x, "from_id": ids[x["from"]], "to_id": ids[x["to"]]} for x in data.get("relations", ()) if x["from"] in ids and x["to"] in ids))
        await put(ResourceRelease, ({**x, "id": _id(x["id"]), "resource_id": ids[x["slug"]]} for x in data.get("releases", {}).values() if x["slug"] in ids))
        await put(MetricSnapshot, ({"resource_id": ids[s], "metric": m, "value": v, "day": day} for s, metrics in data.get("snapshots", {}).items() if s in ids
                                   for m, days in metrics.items() for day, v in days.items()))
        await put(ResearchPaper, ({**p, "search_text": papers._search_text(p)} for p in data.get("papers", {}).values()))
        await put(Hackathon, data.get("events", {}).values())
        await put(Announcement, data.get("news", {}).values())
        await put(ModelPrice, data.get("prices", ()))
        await put(Prompt, ({**p, "search_text": prompts._search_text(Row(p))} for p in data.get("prompts", {}).values()))
        if scores := data.get("arena"):
            def when(value: str | None) -> datetime | None:
                return datetime.fromisoformat(value) if value else None

            await put(ArenaRecord, ({"id": key, "kind": r["kind"], "source": source, "track": r.get("track"), "name": r["name"], "score": r.get("score", r.get("rate")),
                                     "doc": {k: v for k, v in r.items() if k not in ("seen_at", "gone_at")}, "seen_at": when(r["seen_at"]), "gone_at": when(r.get("gone_at"))}
                                    for source, records in scores["records"].items() for key, r in records.items()))
            await put(ArenaRun, ({**r, "source": s, "at": when(r["at"]), "ok_at": when(r.get("ok_at"))} for s, r in scores["runs"].items()))
    return done


def main() -> None:
    p = argparse.ArgumentParser(prog="python -m app.local.share", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    out = sub.add_parser("export")
    out.add_argument("--most", type=int, default=45_000)
    out.add_argument("file", type=Path)
    sub.add_parser("load").add_argument("file", type=Path)
    args = p.parse_args()
    print(json.dumps(export(args.most, args.file) if args.cmd == "export" else asyncio.run(load(args.file))))


if __name__ == "__main__":
    main()
