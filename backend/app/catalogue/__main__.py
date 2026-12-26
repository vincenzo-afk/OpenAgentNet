"""Catalogue maintenance commands.

    python -m app.catalogue seed                       # load the editorial starter set
    python -m app.catalogue ingest huggingface --limit 200
    python -m app.catalogue ingest mcp-registry --limit 500
    python -m app.catalogue update --every 60          # everything, on a schedule
    python -m app.catalogue refresh --limit 100        # GitHub/PyPI/npm metadata + link checks
    python -m app.catalogue moderator-token alice      # sign-in token for the /moderate page
    python -m app.catalogue operator-token alice       # sign-in token for /security/operator and /moderate; may stop any agent
    python -m app.catalogue derive                     # work out filter facts again for saved listings
    python -m app.catalogue embed                      # meaning-based search (needs CATALOGUE_EMBEDDING_URL)
    python -m app.catalogue papers --limit 300         # recent AI papers from the arXiv API
    python -m app.catalogue citations --limit 100      # citation counts from OpenAlex
    python -m app.catalogue releases --limit 100       # GitHub Releases of popular listings
    python -m app.catalogue hackathons-kaggle          # Kaggle competitions (needs KAGGLE_USERNAME/KAGGLE_KEY)
    python -m app.catalogue free-check                 # free hubs: broken entries, dead links, stale checks
    python -m app.catalogue seed-prompts               # editorial starter prompts (CC0)
"""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
from datetime import timedelta

from app.catalogue import service
from app.catalogue.connectors import CONNECTORS, ingest
from app.catalogue.enrich import refresh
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


async def run_embed() -> dict:
    from app.catalogue import semantic

    if not semantic.enabled():
        raise SystemExit("Set CATALOGUE_EMBEDDING_URL (e.g. http://localhost:11434/v1 for Ollama) first.")
    async with get_session_factory()() as db:
        return await semantic.embed_missing(db)


async def run_derive() -> dict[str, int]:
    from app.catalogue import facts

    async with get_session_factory()() as db:
        return await facts.derive_saved(db)


async def run_refresh(limit: int, days: int, links: bool) -> dict:
    async with get_session_factory()() as db:
        stats = await refresh(db, limit=limit, older_than=timedelta(days=days), check_links=links)
        return stats.to_dict()


async def run_intel(cmd: str, limit: int) -> dict:
    from app.intel import hackathons, papers, prompts, releases

    async with get_session_factory()() as db:
        if cmd == "papers":
            conn = papers.ArxivConnector()
            try:
                return await papers.upsert_papers(db, await conn.fetch(limit=limit))
            finally:
                await conn.client.aclose()
        if cmd == "citations":
            return await papers.refresh_citations(db, limit=limit)
        if cmd == "prices":
            from app.intel import pricing

            return await pricing.snapshot(db)
        if cmd == "announcements":
            from app.intel import announcements

            return await announcements.refresh(db)
        if cmd == "arena":
            from app.arena import store as arena

            return await arena.refresh(db)
        if cmd == "leaderboard":
            from app.intel import leaderboard

            return await leaderboard.attach(db, await leaderboard.fetch())
        if cmd == "exec-check":
            from app.catalogue import exec_check

            return await exec_check.check(db, limit=limit)
        if cmd == "scholar":
            return await papers.refresh_scholar(db, limit=limit)
        if cmd == "crossref":
            return await papers.refresh_crossref(db, limit=limit)
        if cmd == "changelogs":
            return await releases.refresh_changelogs(db, limit=limit)
        if cmd == "releases":
            return await releases.refresh_releases(db, limit=limit)
        if cmd == "hackathons-kaggle":
            return await hackathons.store(db, await hackathons.KaggleCompetitions().fetch())
        if cmd in ("hackathons-codabench", "hackathons-unstop", "hackathons-hackerearth", "hackathons-hackclub"):
            src = {"hackathons-codabench": hackathons.CodabenchCompetitions, "hackathons-unstop": hackathons.UnstopHackathons,
                   "hackathons-hackerearth": hackathons.HackerEarthHackathons,
                   "hackathons-hackclub": hackathons.HackClubHackathons}[cmd]()
            try:
                return await hackathons.store(db, await src.fetch())
            finally:
                await src.client.aclose()
        if cmd == "install-check":
            from app.catalogue import install_check

            return await install_check.check(db, limit=limit)
        if cmd == "send-digests":
            from app.intel import accounts

            return await accounts.send_digests(db)
        return {"created": await prompts.seed(db)}


INTEL_COMMANDS = ("papers", "citations", "scholar", "crossref", "changelogs", "prices", "announcements", "leaderboard",
                  "exec-check", "releases", "hackathons-kaggle", "hackathons-codabench", "hackathons-unstop", "hackathons-hackerearth",
                  "hackathons-hackclub",
                  "send-digests", "install-check", "seed-prompts", "arena")


_places: dict[str, str] = {}


async def run_gather(rounds: int) -> dict:
    """Read a few batches per category from every live source, going on where the last pass stopped."""
    from sqlalchemy.exc import IntegrityError

    from app.catalogue import live

    async def save(records: list[dict]) -> int:
        created = 0
        async with get_session_factory()() as db:
            for record in records:
                try:
                    async with db.begin_nested():
                        created += (await service.upsert(db, record))[1] == "created"
                except (ValueError, TypeError, IntegrityError):  # one bad record never stops the rest
                    continue
            await db.commit()
        return created

    return {"created": await live.harvest(save, _places, rounds) + await live.sweep(save, _places)}


def main() -> None:
    parser = argparse.ArgumentParser(prog="python -m app.catalogue")
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("seed", help="load the editorial starter set")
    ing = sub.add_parser("ingest", help="pull resources from an external source")
    ing.add_argument("source", choices=sorted(CONNECTORS))
    ing.add_argument("--limit", type=int, default=200)
    ref = sub.add_parser("refresh", help="re-check listings against GitHub, PyPI, npm and their own links")
    ref.add_argument("--limit", type=int, default=100)
    ref.add_argument("--older-than-days", type=int, default=7)
    ref.add_argument("--no-links", action="store_true")
    gat = sub.add_parser("gather", help="read ahead from every source that endless lists use")
    gat.add_argument("--rounds", type=int, default=3, help="batches per category")
    sub.add_parser("derive", help="work out missing filter facts again for every saved listing")
    sub.add_parser("embed", help="compute embeddings for meaning-based search")
    upd = sub.add_parser("update", help="run every source once, or keep running with --every")
    upd.add_argument("--every", type=int, metavar="MINUTES", help="repeat the fast steps this often")
    sub.add_parser("free-check", help="list the free API and compute entries that a person should look at again")
    sub.add_parser("vapid-keys", help="generate keys for browser push notifications")
    mod = sub.add_parser("moderator-token", help="issue a catalogue:moderate token (needs the server's signing key)")
    mod.add_argument("name")
    sub.add_parser("operator-token", help="issue an admin token, which may also stop agents and suspend people (needs the server's signing key)").add_argument("name")
    for name in INTEL_COMMANDS:
        cmd = sub.add_parser(name)
        cmd.add_argument("--limit", type=int, default=100)
    args = parser.parse_args()
    if args.cmd in INTEL_COMMANDS:
        print(json.dumps(asyncio.run(run_intel(args.cmd, args.limit)), indent=2, default=str))
        return
    if args.cmd == "gather":
        print(json.dumps(asyncio.run(run_gather(args.rounds)), indent=2))
        return
    if args.cmd == "free-check":
        from app.intel import free

        found = asyncio.run(free.recheck())
        print(json.dumps(found, indent=2, ensure_ascii=False))
        raise SystemExit(1 if found["review"] else 0)
    if args.cmd == "vapid-keys":
        from app.intel import push

        for k, v in push.generate_keys().items():
            print(f"{k}={v}")
        return
    if args.cmd == "moderator-token":
        from app.core.security import create_access_token

        print(create_access_token(subject=f"moderator:{args.name}", scopes=["catalogue:moderate"]))
        return
    if args.cmd == "operator-token":
        from app.core.security import create_access_token

        print(create_access_token(subject=f"operator:{args.name}", scopes=["admin"]))
        return
    if args.cmd == "update":
        from app.catalogue import updater

        logging.basicConfig(level=logging.INFO)
        print(json.dumps(asyncio.run(updater.run(args.every)), indent=2, default=str))
        return
    if args.cmd == "embed":
        job = run_embed()
    elif args.cmd == "derive":
        job = run_derive()
    elif args.cmd == "seed":
        job = seed()
    elif args.cmd == "ingest":
        job = run_ingest(args.source, args.limit)
    else:
        job = run_refresh(args.limit, args.older_than_days, not args.no_links)
    result = asyncio.run(job)
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
