"""Catalogue maintenance commands.

    python -m app.catalogue seed                       # load the editorial starter set
    python -m app.catalogue ingest huggingface --limit 200
    python -m app.catalogue ingest mcp-registry --limit 500
"""

from __future__ import annotations

import argparse
import asyncio
import json

from app.catalogue import service
from app.catalogue.connectors import CONNECTORS, ingest
from app.catalogue.seed_data import RELATIONS, SEED
from app.core.database import get_session_factory


async def seed() -> dict[str, int]:
    counts: dict[str, int] = {}
    async with get_session_factory()() as db:
        for record in SEED:
            _, action = await service.upsert(db, {**record, "source": "editorial"})
            counts[action] = counts.get(action, 0) + 1
        linked = 0
        for from_slug, relation, to_slug, evidence in RELATIONS:
            linked += await service.add_relation(
                db, from_slug, relation, to_slug, evidence_url=evidence, source="editorial"
            )
        await db.commit()
    counts["relations"] = linked
    return counts


async def run_ingest(source: str, limit: int) -> dict:
    connector = CONNECTORS[source]()
    try:
        async with get_session_factory()() as db:
            return (await ingest(db, connector, limit)).to_dict()
    finally:
        await connector.client.aclose()


def main() -> None:
    parser = argparse.ArgumentParser(prog="python -m app.catalogue")
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("seed", help="load the editorial starter set")
    ing = sub.add_parser("ingest", help="pull resources from an external source")
    ing.add_argument("source", choices=sorted(CONNECTORS))
    ing.add_argument("--limit", type=int, default=200)
    args = parser.parse_args()
    result = asyncio.run(seed() if args.cmd == "seed" else run_ingest(args.source, args.limit))
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
