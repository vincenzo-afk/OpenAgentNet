"""An in-memory catalogue filled from the real connectors and saved to a JSON file.

It holds only what the sources returned: there is no sample data. It exists so the read-only website can be
run on a machine without Postgres. The full backend remains the source of truth for writes and accounts.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import os
import uuid
from collections import Counter
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, Awaitable, Callable, Iterator
from xml.etree.ElementTree import ParseError

import httpx

from app.arena import store as arena_store
from app.arena.store import ArenaFile
from app.catalogue import facts, live, live_lists, service
from app.catalogue.connectors import CONNECTORS, SNAPSHOT_METRIC, USER_AGENT, NpmPackages, SourceUnavailable
from app.catalogue.identity import build_search_text, fold, github_repo, slugify
from app.catalogue.seed_data import RELATIONS, SEED
from app.catalogue.taxonomy import BY_SLUG
from app.intel import announcements, hackathons, leaderboard, papers, pricing, prompts, releases

log = logging.getLogger("openagentnet.local")


def now() -> datetime:
    return datetime.now(UTC)


class Row(dict):
    """A record with attribute access; a field that was never set reads as None, like a NULL column."""

    def __getattr__(self, key: str) -> Any:
        return self.get(key)

    def __missing__(self, key: str) -> None:
        return None

    def __setattr__(self, key: str, value: Any) -> None:
        self[key] = value


def _encode(value: Any) -> Any:
    if isinstance(value, datetime):
        return {"$dt": value.isoformat()}
    raise TypeError(f"cannot save {type(value).__name__}")


_shared: dict[Any, Any] = {}  # equal short texts and times are kept once: listings repeat them a hundred thousand times


def _share(value: Any) -> Any:
    if isinstance(value, str):
        return _shared.setdefault(value, value) if len(value) <= 40 else value
    if isinstance(value, list) and value and isinstance(value[0], str):
        return [_share(x) for x in value]
    return value


def _decode(obj: dict[str, Any]) -> Any:
    if len(obj) == 1 and "$dt" in obj:
        text = obj["$dt"]
        if (at := _shared.get(("$dt", text))) is None:
            at = _shared["$dt", text] = datetime.fromisoformat(text)
        return at
    return {k: _share(v) for k, v in obj.items()}


def _lean(row: dict[str, Any]) -> Row:
    """A listing without its empty fields: a field that is missing reads as None anyway."""
    return Row({k: v for k, v in row.items() if v is not None})


FAST, SLOW = timedelta(hours=1), timedelta(hours=12)
THIN = 1000  # categories with fewer listings than this are read ahead faster
KEPT_FOR_THIN = 20_000  # room that only those categories may fill once the rest has reached the limit
MAX_GATHERED = 225_000  # everything is held in memory, so reading ahead stops here; scrolling still adds more
KEPT_FOR_AGENTS = int(os.environ.get("OAN_LOCAL_AGENTS", 75_000))  # agents have room of their own beside that
SECTIONS = ("resources", "relations", "papers", "releases", "events", "news", "prices", "prompts", "snapshots",
            "clicks", "runs", "places")


class Store:
    def __init__(self, path: Path):
        self.path = path
        self.resources: dict[str, Row] = {}
        self.relations: list[dict[str, Any]] = []
        self.papers: dict[str, Row] = {}
        self.releases: dict[str, Row] = {}
        self.events: dict[str, Row] = {}
        self.news: dict[str, Row] = {}
        self.prices: list[Row] = []
        self.prompts: dict[str, Row] = {}
        self.snapshots: dict[str, dict[str, dict[str, int]]] = {}
        self.clicks: list[dict[str, Any]] = []
        self.runs: dict[str, dict[str, Any]] = {}
        self.places: dict[str, str] = {}  # where background gathering stopped, per category
        self._index: dict[str, str] = {}
        self.by_category: dict[str, dict[str, Row]] = {}
        self.lines: dict[str, tuple[str, str, Row]] = {}  # name and text of every listing as searching compares them
        self._dirty = self._writing = False
        self.arena = ArenaFile(path.with_name("arena.json"))

    # ------------------------------------------------------------ saving --
    def load(self, data: dict[str, Any] | None = None) -> None:
        """From the saved file, or from what was read elsewhere."""
        if data is None and self.path.exists():
            data = json.loads(self.path.read_text(encoding="utf-8"), object_hook=_decode)
        if data is not None:
            for name in SECTIONS:
                if name in data:
                    setattr(self, name, data[name])
            _shared.clear()
            self.resources = {k: _lean(v) for k, v in self.resources.items()}
            for name in ("papers", "releases", "events", "news", "prompts"):
                setattr(self, name, {k: Row(v) for k, v in getattr(self, name).items()})
            self.prices = [Row(p) for p in self.prices]
            for e in self.events.values():
                if e.format == "in-person":  # the word sources used before; the filter says "offline"
                    e.format = "offline"
        self._index, self.by_category, self.lines = {}, {}, {}
        for slug, r in list(self.resources.items()):
            if (kept := facts.shelves(r)) != r.categories:  # saved before the registries were read more strictly
                self._dirty = True
                if not kept:
                    del self.resources[slug]
                    continue
                r.categories = kept
                r.resource_type = r.resource_type if r.resource_type in kept else kept[0]
            if r.search_text is None:
                r.search_text = build_search_text(r)
            if r.source == "npm" and str(r.publisher).lower() == "github actions":  # saved before this was corrected
                r.publisher = NpmPackages.maker(r.name, None, r.repo_url)
                r.search_text = build_search_text(r)
                self._dirty = True
            stars = r.attributes.get("github_stars")
            if r.source == "github" and isinstance(stars, int) and 0 < stars < r.popularity:  # saved when downloads were counted as stars
                r.popularity = stars
                self._dirty = True
            self._remember(r)

    def save(self) -> None:
        for _ in self._saving():
            pass

    async def save_gently(self) -> None:
        """Save in small steps, so that requests are answered while a large catalogue is written."""
        if self._writing:  # one at a time; what changed since is written by the next save
            return
        self._writing = True
        try:
            for _ in self._saving():
                await asyncio.sleep(0)
        finally:
            self._writing = False

    def _saving(self) -> Iterator[None]:
        if not self._dirty:
            return
        self._dirty = False  # anything changed from here on belongs to the next save
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(f".{uuid.uuid4().hex[:8]}.tmp")
        try:
            with tmp.open("w", encoding="utf-8") as f:
                for i, name in enumerate(SECTIONS):
                    f.write(("{" if i == 0 else ", ") + json.dumps(name) + ": ")
                    value = getattr(self, name)
                    skip = {"search_text"} if name == "resources" else set()  # worked out again when loading
                    keyed = isinstance(value, dict)
                    f.write("{" if keyed else "[")
                    for n, x in enumerate(list(value.items()) if keyed else list(value)):
                        text = json.dumps(str(x[0])) + ": " + json.dumps({k: v for k, v in x[1].items() if k not in skip} if skip else x[1], default=_encode) if keyed else json.dumps(
                            x, default=_encode)
                        f.write((", " if n else "") + text)
                        if n % 25 == 24:
                            yield
                    f.write("}" if keyed else "]")
                    yield
                f.write("}")
            tmp.replace(self.path)
        except BaseException:
            self._dirty = True
            tmp.unlink(missing_ok=True)
            raise

    # --------------------------------------------------------- resources --
    @staticmethod
    def _keys(r: dict[str, Any]) -> list[str]:
        keys = [f"{r.get('source')}#{r['source_id']}"] if r.get("source_id") else [f"editorial#{slugify(r['name'])}"] if r.get("source") == "editorial" else []
        if github_repo(r.get("repo_url")):
            keys.append(f"repo#{r['repo_url'].lower()}")
        keys += [f"pkg#{reg}#{name}" for reg, name in (r.get("package") or {}).items() if name]
        if hf := (r.get("attributes") or {}).get("hf_id"):
            keys.append(f"hf#{r.get('resource_type')}#{hf.lower()}")
        return keys

    def _remember(self, r: Row) -> None:
        if (text := r.search_text) and not text.islower():
            r.search_text = text.lower()  # once here, instead of for every listing in every search
        for key in self._keys(r):
            self._index.setdefault(key, r.slug)
        self.lines[r.slug] = (fold(r.name.lower()), r.search_text or "", r)
        for c in r.categories:
            self.by_category.setdefault(c, {})[r.slug] = r

    def upsert(self, record: dict[str, Any]) -> Row:
        """The same merge rules as ``catalogue.service.upsert``: one listing per project, first source kept."""
        rec = service.prepare(record)
        slug = next((self._index[k] for k in self._keys(rec) if k in self._index), None)
        at = now()
        if slug is None:
            base = slug = rec.get("slug") or slugify(rec["name"])
            n = 2
            while slug in self.resources:
                slug, n = f"{base}-{n}", n + 1
            r = _lean({k: rec.get(k) for k in (
                "name", "resource_type", "categories", "subcategories", "summary", "description", "publisher",
                "website_url", "repo_url", "docs_url", "api_url", "download_url", "install", "version", "license",
                "license_class", "tags", "attributes", "source", "source_id", "source_url", "released_at",
                "search_text")})
            r.update(id=str(uuid.uuid4()), slug=slug, package=rec.get("package") or {},
                     pricing=rec.get("pricing") or "unknown",
                     maintenance_status=rec.get("maintenance_status") or "unknown",
                     information_status=rec.get("information_status") or "unverified", verification={},
                     popularity=int(rec.get("popularity") or 0), created_at=at, updated_at=at, last_checked_at=at,
                     versions=[], sources={})
            self.resources[slug] = r
        else:
            r = self.resources[slug]
            same = r.source == rec["source"]
            before = (r.version, r.summary, r.license, len(r.categories))
            for key in service.MERGEABLE_FIELDS:
                new = rec.get(key)
                if new not in (None, "") and (same or r.get(key) in (None, "")):
                    r[key] = new
            r.categories = list(dict.fromkeys([*r.categories, *rec["categories"]]))
            r.attributes = facts.merge(r.attributes, rec["attributes"], same)
            r.subcategories = list(dict.fromkeys([*(r.subcategories or []), *rec["subcategories"]]))
            if (rec.get("maintenance_status") or "unknown") != "unknown":
                r.maintenance_status = rec["maintenance_status"]
            r.tags = sorted(set(r.tags) | set(rec["tags"]))[:30]
            r.package = {**(rec.get("package") or {}), **(r.package or {})}
            r.popularity = facts.joint_popularity(r.source, r.popularity, rec["source"], rec.get("popularity"))
            if r.license and r.license_class == "unknown":
                r.license_class = rec["license_class"]
            r.search_text = build_search_text(r)
            r.last_checked_at = at
            if before != (r.version, r.summary, r.license, len(r.categories)):
                r.updated_at = at
        if rec.get("source_id"):
            r.sources[rec["source"]] = {"source_id": rec["source_id"], "source_url": rec.get("source_url"),
                                        "fetched_at": at}
        version = str(rec.get("version") or "")[:100]
        if version and all(v["version"] != version for v in r.versions):
            r.versions.append({"version": version, "source": rec["source"], "seen_at": at})
        self._remember(r)
        self._dirty = True
        return r

    def snapshot(self, slug: str, metric: str, value: Any) -> None:
        if isinstance(value, int) and value > 0:
            self.snapshots.setdefault(slug, {}).setdefault(metric, {})[now().date().isoformat()] = value

    # ------------------------------------------------------------- steps --
    async def seed(self) -> int:
        for record in SEED:
            self.upsert({**record, "source": "editorial"})
        for frm, relation, to, evidence in RELATIONS:
            edge = {"from": frm, "to": to, "relation": relation, "evidence_url": evidence, "source": "editorial"}
            if frm in self.resources and to in self.resources and edge not in self.relations:
                self.relations.append(edge)
        for s in prompts.SEED:
            slug = slugify(s["title"])[:60]
            if slug not in self.prompts:
                at = now()
                self.prompts[slug] = Row({"language": "en", "license": "CC0-1.0", "author": "OpenAgentNet editors",
                                          "stated_models": [], "tags": [], **s, "slug": slug, "version": 1,
                                          "variables": prompts.variables(s["content"]), "helpful": 0,
                                          "status": "published", "created_at": at, "updated_at": at})
        return len(SEED)

    async def ingest(self, name: str, limit: int) -> int:
        connector = CONNECTORS[name]()
        seen = 0
        try:
            async for record in connector.records(limit):
                try:
                    r = self.upsert(record)
                except (ValueError, TypeError) as exc:
                    log.info("%s: skipped %s: %s", name, record.get("source_id"), exc)
                    continue
                if metric := SNAPSHOT_METRIC.get(name):
                    self.snapshot(r.slug, metric, record.get("popularity"))
                seen += 1
                if seen >= limit:
                    break
        finally:
            await connector.client.aclose()
        return seen

    async def fetch_news(self) -> int:
        new, failed = 0, []

        async def one(client: httpx.AsyncClient, publisher: str, url: str) -> None:
            nonlocal new
            try:
                resp = await client.get(url)
                resp.raise_for_status()
                entries = announcements.parse_feed(resp.text)
            except (httpx.HTTPError, ParseError, ValueError) as exc:
                failed.append(f"{publisher} ({exc.__class__.__name__})")
                return
            for e in entries:
                if e["url"] not in self.news:
                    self.news[e["url"]] = Row({**e, "publisher": publisher, "feed_url": url, "discovered_at": now()})
                    new += 1

        async with httpx.AsyncClient(timeout=30, follow_redirects=True, headers={"User-Agent": USER_AGENT}) as client:
            await asyncio.gather(*(one(client, p, u) for p, u in announcements.ALL_FEEDS.items()))
        self._dirty = True
        if failed:
            log.warning("news feeds that did not answer: %s", ", ".join(sorted(failed)))
        if len(failed) == len(announcements.ALL_FEEDS):
            raise SourceUnavailable("no news feed answered")
        return new

    async def fetch_prices(self) -> int:
        async with httpx.AsyncClient(timeout=30, headers={"User-Agent": USER_AGENT}) as client:
            resp = await client.get(pricing.API)
        if resp.status_code >= 400:
            raise SourceUnavailable(f"openrouter: HTTP {resp.status_code}")
        items = [x for x in map(pricing.map_model, resp.json().get("data") or []) if x]
        if len(items) < 10:
            raise SourceUnavailable("openrouter: model list looks incomplete")
        latest, at, seen = self.latest_prices(), now(), set()
        for cur in items:
            seen.add(cur["model_id"])
            if pricing.changed(latest.get(cur["model_id"]), cur):
                self.prices.append(Row({**cur, "source": pricing.SOURCE, "available": True, "taken_at": at}))
        for mid, prev in latest.items():
            if mid not in seen and prev.available:
                self.prices.append(Row({**prev, "available": False, "taken_at": at}))
        self._dirty = True
        return len(items)

    def latest_prices(self) -> dict[str, Row]:
        return {p.model_id: p for p in self.prices}  # appended in time order, so the last one wins

    async def fetch_papers(self, limit: int) -> int:
        connector = papers.ArxivConnector()
        try:
            found = await connector.fetch(limit=limit, page_size=500)
        finally:
            await connector.client.aclose()
        return len(self.add_papers(found))

    def add_papers(self, found: list[dict[str, Any]]) -> list[Row]:
        at = now()
        for p in found:
            old = self.papers.get(p["slug"])
            self.papers[p["slug"]] = Row({**(old or {"discovered_at": at, "source": "arxiv"}), **p, "last_checked_at": at})
        self._dirty = True
        return [self.papers[p["slug"]] for p in found]

    async def gather(self, whole: bool = False) -> int:
        """Listings that scrolling would find, read ahead of time until the catalogue is large enough for one process."""
        def full(category: str = "") -> bool:
            agents = len(self.by_category.get("agents", ()))
            return agents >= KEPT_FOR_AGENTS if category == "agents" else len(self.resources) - agents >= MAX_GATHERED

        if not whole and full() and len(self.resources) - len(self.by_category.get("agents", ())) >= MAX_GATHERED + KEPT_FOR_THIN:
            return 0

        async def save(records: list[dict[str, Any]]) -> int:
            before = len(self.resources)
            for record in records:
                with contextlib.suppress(ValueError, TypeError):
                    self.upsert(record)
            return len(self.resources) - before

        if whole:
            return await live.sweep(save, self.places, full=full)
        held = Counter(c for r in self.resources.values() for c in r.categories)
        return await live.harvest(save, self.places, thin={c for c in BY_SLUG if held[c] < THIN},
                                  only_thin=full())

    async def work_out_facts(self) -> int:
        """Listings saved under older rules get their filter facts again, a few at a time between requests."""
        if (self.runs.get("facts") or {}).get("version") == facts.VERSION:
            return 0
        rows = list(self.resources.values())
        for n, r in enumerate(rows):
            facts.derive(r)
            if n % 20 == 19:
                await asyncio.sleep(0)
        self.runs["facts"] = {"at": now(), "version": facts.VERSION, "count": len(rows), "ok_at": now(), "error": None}
        self._dirty = True
        return len(rows)

    async def sweep(self) -> int:
        """Registries that can be read to the end."""
        return await self.gather(whole=True)

    async def fetch_events(self) -> int:
        total, errors = 0, []
        for cls in (hackathons.CodabenchCompetitions, hackathons.UnstopHackathons, hackathons.HackerEarthHackathons,
                    hackathons.HackClubHackathons):
            source = cls()
            try:
                found = await source.fetch()
            except SourceUnavailable as exc:
                errors.append(str(exc))
                continue
            finally:
                await source.client.aclose()
            for e in found:
                key, at = f"{e['source']}#{e['source_id']}", now()
                old = self.events.get(key)
                if old is None:
                    year = e["starts_at"].year if e.get("starts_at") else ""
                    base = slug = slugify(f"{e['name']} {year}")[:70] or "event"
                    taken, n = {x.slug for x in self.events.values()}, 2
                    while slug in taken:
                        slug, n = f"{base}-{n}", n + 1
                    old = Row(slug=slug, discovered_at=at, changes=[], cancelled=False, themes=[], technologies=[],
                              details={}, description="")
                else:
                    old.changes = (old.changes + hackathons.track_changes(old, e))[-hackathons.MAX_CHANGES:]
                self.events[key] = Row({**old, **e, "updated_at": at, "last_checked_at": at})
                total += 1
        self._dirty = True
        if not total and errors:
            raise SourceUnavailable("; ".join(errors))
        return total

    async def fetch_releases(self, limit: int) -> int:
        """Newest releases of the best-known project in every category, then of the most-starred ones overall."""
        repos = sorted((r for r in self.resources.values() if github_repo(r.repo_url)),
                       key=lambda r: (r.source != "editorial", -int(r.attributes.get("github_stars") or 0)))
        fetcher, gate, new = releases.AtomReleases(), asyncio.Semaphore(4), 0

        async def one(r: Row) -> None:
            nonlocal new
            async with gate:
                try:
                    found = await fetcher.fetch(github_repo(r.repo_url))
                except SourceUnavailable as exc:
                    log.info("%s: %s", r.slug, exc)
                    return
                await asyncio.sleep(0.25)
            for rel in found:
                rid = str(uuid.uuid5(uuid.NAMESPACE_URL, rel["url"]))
                new += rid not in self.releases
                first_seen = self.releases[rid].discovered_at if rid in self.releases else now()
                self.releases[rid] = Row({**rel, "id": rid, "slug": r.slug, "discovered_at": first_seen})

        try:
            await asyncio.gather(*(one(r) for r in repos[:limit]))
        finally:
            await fetcher.client.aclose()
        self._dirty = True
        return new

    def model_facts(self) -> list[dict[str, Any]]:
        """What the catalogue knows about models, for the arena's pages."""
        return [arena_store.fact(r.slug, r.name, r.attributes, r.license, r.released_at) for r in self.by_category.get("models", {}).values()]

    def price_list(self) -> list[dict[str, Any]]:
        return [arena_store.price(p) for p in self.latest_prices().values() if p.available]

    async def fetch_leaderboard(self) -> int:
        scores = await leaderboard.fetch()
        n = 0
        for r in self.resources.values():
            if (hf := r.attributes.get("hf_id")) in scores and r.resource_type == "models":
                r.attributes = {**r.attributes, "leaderboard": scores[hf]}
                n += 1
        self._dirty = True
        return n

    # ---------------------------------------------------------- schedule --
    def lanes(self) -> list[list[tuple[str, timedelta, Callable[[], Awaitable[int]]]]]:
        """Steps grouped by host: lanes run side by side, steps inside a lane one after another."""
        # Registries that were never read are due soon, not at the sweep's next turn.
        unread = any(f"all:{key}" not in self.places for key in live_lists.whole())

        def src(name: str, limit: int, every: timedelta = SLOW):
            return (name, every, lambda: self.ingest(name, limit))

        return [
            [("news", FAST, self.fetch_news)],
            [("prices", FAST, self.fetch_prices)],
            [("arena", FAST, self.arena.refresh)],  # each of its sources has its own, slower turn
            [src("huggingface-trending", 500, FAST), src("huggingface-datasets-trending", 200, FAST),
             src("huggingface", 6000), src("huggingface-datasets", 1000),
             ("leaderboard", timedelta(days=30), self.fetch_leaderboard)],
            [src("mcp-registry-recent", 600, FAST), src("mcp-registry", 1500)],
            [src("github", 2400), src("github-new", 900), ("releases-wide", SLOW, lambda: self.fetch_releases(350))],
            [("releases", FAST, lambda: self.fetch_releases(200))],
            [("papers", FAST, lambda: self.fetch_papers(1000)), ("papers-back", SLOW, lambda: self.fetch_papers(9500))],
            [("hackathons", FAST, self.fetch_events)],
            [src("smithery", 600)], [src("n8n-templates", 800)], [src("npm", 750)],
            [src("flowise-templates", 60), src("langflow-templates", 60), src("dify-templates", 60)],
            [("gather", FAST, self.gather)], [("sweep", timedelta(minutes=15) if unread else FAST, self.sweep)],
            [src("free-hub", 2000, FAST)], [src("uci-datasets", 80)], [src("datagov-datasets", 90)],
        ]

    async def run(self, name: str, every: timedelta, step: Callable[[], Awaitable[int]]) -> None:
        last = self.runs.get(name) or {}
        # A failed step is tried again after fifteen minutes instead of waiting for its normal turn.
        wait = min(every, timedelta(minutes=15)) if last.get("error") else every
        if last.get("at") and now() - last["at"] < wait:
            return
        try:
            count, error = await step(), None
        except (SourceUnavailable, httpx.HTTPError, ValueError, KeyError, TypeError) as exc:
            count, error = 0, f"{exc.__class__.__name__}: {exc}"[:300]
            log.warning("%s failed: %s", name, error)
        ok_at = now() if error is None else last.get("ok_at")
        self.runs[name] = {"at": now(), "ok_at": ok_at, "count": count, "error": error}
        self._dirty = True
        log.info("%s: %s", name, count if error is None else "failed")

    async def refresh(self) -> None:
        async def lane(steps) -> None:
            for step in steps:
                await self.run(*step)

        if not self.resources:
            await self.seed()
        await self.work_out_facts()
        await asyncio.gather(*(lane(s) for s in self.lanes()))
        await self.save_gently()

    async def keep_fresh(self) -> None:
        async def autosave() -> None:
            while True:
                await asyncio.sleep(300)
                await self.save_gently()

        saver = asyncio.create_task(autosave())
        try:
            while True:
                await self.refresh()
                await asyncio.sleep(300)  # each step decides for itself whether it is due
        finally:
            saver.cancel()


def default_path() -> Path:
    return Path(os.environ.get("OAN_LOCAL_DATA", Path(__file__).resolve().parents[2] / ".local-data" / "catalogue.json"))
