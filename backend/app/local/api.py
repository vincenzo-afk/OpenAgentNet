"""The website's read API served from the local store, in the same shapes as ``app.api.v1``."""

from __future__ import annotations

import asyncio
import contextlib
import difflib
import functools
import gc
import heapq
import math
import re
import time
from collections import Counter
from datetime import datetime, timedelta
from typing import Annotated, Any, Literal

from fastapi import FastAPI, HTTPException, Query, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, StreamingResponse

from app.api.mcp import router as mcp_router
from app.api.v1.catalogue import parse_facet_params
from app.api.v1.arena import get_board
from app.api.v1.arena import router as arena_router
from app.api.v1.free import router as free_router
from app.api.v1.profiles import get_store as get_profile_store
from app.api.v1.profiles import get_relay
from app.api.v1.profiles import router as profiles_router
from app.api.v1.security import open_router as security_open_router
from app.profiles.relay import MemoryRelay
from app.api.v1.intel import _arxiv, community_news
from app.catalogue import archive, extras, facts, insights, live, security, service
from app.catalogue.connectors import SourceUnavailable
from app.catalogue.identity import VERIFICATION_CHECKS, WORD, fold, publisher_slug
from app.catalogue.query import BROADEN_BELOW, ParsedQuery, parse_query, typed_words
from app.catalogue.taxonomy import BY_SLUG, CATEGORIES, COLUMN_FACETS, COMMON_FACETS, FREE_GPU
from app.core.rate_limit import SecurityHeadersMiddleware
from app.intel import announcements, conferences, feed, hackathons, papers, pricing, prompts, releases, trends
from app.profiles.stores import FileStore
from app.local.accounts import AccountFile, make_router
from app.local.store import Row, Store, default_path, now

EPOCH = datetime.fromisoformat("1970-01-01T00:00:00+00:00")
store = Store(default_path())


@contextlib.asynccontextmanager
async def lifespan(_: FastAPI):
    store.load()
    gc.collect()
    gc.freeze()  # what was loaded stays for good; checking it again and again would hold up requests
    task = asyncio.create_task(store.keep_fresh())
    yield
    task.cancel()
    store.save()


app = FastAPI(title="InterAgent Protocol local preview", lifespan=lifespan)
app.add_middleware(SecurityHeadersMiddleware)
app.add_middleware(CORSMiddleware, allow_origin_regex=r"http://(localhost|127\.0\.0\.1)(:\d+)?", allow_methods=["*"],
                   allow_headers=["*"])
app.include_router(free_router, prefix="/v1")
app.include_router(arena_router, prefix="/v1")
app.include_router(security_open_router, prefix="/v1")
app.include_router(mcp_router, prefix="/v1")
app.include_router(mcp_router)


async def _board():
    return await store.arena.board(store.model_facts, store.price_list)


app.dependency_overrides[get_board] = _board
app.include_router(profiles_router, prefix="/v1")
profile_file = FileStore(default_path().with_name("profiles.json"))
app.dependency_overrides[get_profile_store] = lambda: profile_file
app.include_router(make_router(AccountFile(default_path().with_name("accounts.json")), lambda: store))
relay = MemoryRelay()
app.dependency_overrides[get_relay] = lambda: relay
card = service.card
archive.leave_out_own()


BRIEF_SECONDS = 60
_answers: dict[str, tuple[Store, float, bytes]] = {}


def _brief(route):
    """Keep the answer of a route that reads the whole catalogue for a minute, unless it was quick to make."""
    @functools.wraps(route)
    async def kept() -> Response:
        hit = _answers.get(route.__name__)
        if hit is None or hit[0] is not store or time.monotonic() - hit[1] > BRIEF_SECONDS:
            began = time.monotonic()
            hit = (store, began, JSONResponse(await route()).body)
            if time.monotonic() - began > 0.05:
                _answers[route.__name__] = hit
        return Response(hit[2], media_type="application/json")
    return kept


def _404(what: str = "not found") -> HTTPException:
    return HTTPException(404, what)


def _paged(items: list[Any], page: int, per_page: int) -> dict[str, Any]:
    return {"total": len(items), "page": page, "per_page": per_page,
            "pages": (len(items) + per_page - 1) // per_page, "items": items[(page - 1) * per_page: page * per_page]}


def _words(text: str) -> list[str]:
    return [w[:-1] if len(w) > 3 and w.endswith("s") else w for w in WORD.findall(fold(text.lower()))]


# --------------------------------------------------------------- catalogue --
def _has(r: Row, key: str, values: list[Any]) -> bool:
    if key in COLUMN_FACETS:
        return r[key] in values
    got = r.attributes.get(key)
    have = {str(x).lower() for x in (got if isinstance(got, list) else [got]) if x is not None}
    return any(str(v).lower() in have for v in values)


def _in_range(r: Row, key: str, low: float | None, high: float | None) -> bool:
    v = r.attributes.get(key)
    return isinstance(v, (int, float)) and not isinstance(v, bool) and (low is None or v >= low) and (
        high is None or v <= high)


class _Close:
    """How close a name is to what was typed. Prepared once per search: most names are ruled out by a letter count."""

    def __init__(self, text: str):
        self.size, self.matcher = len(text), difflib.SequenceMatcher(None, "", text)
        self.known = {ord(c): None for c in text}

    def ratio(self, name: str, wanted: bool) -> float:
        if abs(len(name) - self.size) >= 6:
            return 0.0
        if not wanted:
            shared = len(name) - len(name.translate(self.known))
            if 2 * min(shared, self.size) < 0.75 * (len(name) + self.size):
                return 0.0
        self.matcher.set_seq1(name)
        return self.matcher.ratio() if wanted or self.matcher.quick_ratio() >= 0.75 else 0.0


FEW = 24  # with fewer results than this, names that are merely close to what was typed count too
DOES = 9.0  # what does the asked-for job ranks with the names that match, and among itself by how much it is used


def _score(name: str, r: Row, text: str, words: list[str], close: _Close) -> float:
    s = 1 + 2 * close.ratio(name, True) + 2 * sum(w in name for w in words) / max(1, len(words))
    s += 5 * (name == text) + 1.5 * name.startswith(text) + 0.5 * (r.source == "editorial")
    return s + math.log10(1 + facts.standing(r.source, r.popularity)) / 3


def _does(r: Row, does: dict[str, list[str]]) -> bool:
    attrs = r["attributes"]
    stated = any(attrs.get(k) for k in does if k != "subcategories")  # what a listing states itself decides; its topics only where it states nothing
    for key, wanted in does.items():
        have = attrs.get(key) or () if key != "subcategories" else () if stated else r["subcategories"] or ()
        if any(w in have for w in wanted):
            return True
    return False


def _found(lines: list[tuple[str, str, Row]], text: str, does: dict[str, list[str]], either: bool) -> list[tuple[float, Row]]:
    """The listings that hold every word, best first by score. ``does`` narrows them, or adds to them when ``either`` is set."""
    words, close = _words(text), _Close(text)
    hits = lines
    for w in sorted(words, key=len, reverse=True):  # the longest word leaves the fewest for the others
        hits = [x for x in hits if w in x[1]]
    out = [(_score(name, r, text, words, close), r) for name, _, r in hits] if words else [(1.0, r) for _, _, r in hits]
    if words and len(out) < FEW:
        have = {r.slug for _, r in out}
        out += [(_score(name, r, text, words, close), r) for name, _, r in lines if close.ratio(name, False) >= 0.75 and r.slug not in have]
    if does and either:
        score = {r.slug: s for s, r in out}
        job = [r for _, _, r in lines if _does(r, does)]
        better = {r.slug: max(score.get(r.slug, 0), DOES + math.log10(1 + facts.standing(r.source, r.popularity)) / 2) for r in job}
        out = [(s, r) for s, r in out if r.slug not in better] + [(better[r.slug], r) for r in job]
    elif does:
        out = [(s, r) for s, r in out if _does(r, does)]
    return out


def _match(parsed: ParsedQuery, subcategory: str | None,
           near: dict[str, list[Row]] | None = None) -> list[tuple[float, Row]]:
    """Matching listings with their score. ``near`` collects those that miss by a single filter, under its name:
    they are what that filter's other options would add."""
    text, out = fold(parsed.text.lower()), []
    pool = store.by_category.get(parsed.category, {}) if parsed.category else store.resources
    filters, ranges = [(k, v) for k, v in parsed.filters.items() if v], list(parsed.ranges.items())
    if text or parsed.does:
        lines = [store.lines[slug] for slug in pool] if parsed.category else list(store.lines.values())
        found = _found(lines, text, parsed.does, not parsed.category)
    else:
        found = [(1.0, r) for r in pool.values()]
    if not (filters or ranges or subcategory):
        return found
    for s, r in found:
        if not all(_in_range(r, k, lo, hi) for k, (lo, hi) in ranges):
            continue
        missed = [k for k, v in filters if not _has(r, k, v)]
        if subcategory and subcategory not in (r["subcategories"] or ()):
            missed.append("subcategory")
        if missed and (near is None or len(missed) > 1):
            continue
        if missed:
            near.setdefault(missed[0], []).append(r)
        else:
            out.append((s, r))
    return out


def _facet_counts(category: str | None, rows: list[Row], near: dict[str, list[Row]]) -> tuple[dict, dict]:
    """How many listings each filter option and topic would show. One pass, as a category can hold 50,000 listings."""
    known = BY_SLUG[category].all_facets if category else COMMON_FACETS
    keys, ranges = [f.key for f in known if f.type != "range"], [f.key for f in known if f.type == "range"]
    counts: dict[str, dict[Any, int]] = {k: {} for k in (*keys, "subcategory")}
    stated = dict.fromkeys(ranges, 0)  # a number can only be asked for where it is known
    columns = [k for k in keys if k in COLUMN_FACETS]

    def add(key: str, value: Any) -> None:
        c = counts[key]
        for x in value if isinstance(value, list) else (value,):
            if x is not None:
                x = str(x).lower() if isinstance(x, bool) else str(x)
                c[x] = c.get(x, 0) + 1

    for r in rows:
        for k in columns:
            add(k, r[k])
        for k, v in r["attributes"].items():
            if k in stated:
                stated[k] += isinstance(v, (int, float)) and not isinstance(v, bool)
            elif k in counts and k not in COLUMN_FACETS:
                add(k, v)
        add("subcategory", r["subcategories"] or [])
    for key, missed in near.items():  # those that miss only because of this filter: what its other options would add
        if key in counts:
            for r in missed:
                add(key, (r["subcategories"] or []) if key == "subcategory" else r[key] if key in COLUMN_FACETS else r["attributes"].get(key))
    kinds = {} if category else {"category": dict(Counter(c for r in rows for c in r["categories"] or ()))}
    return {**kinds, **{k: counts[k] for k in keys}, **{k: {"stated": n} for k, n in stated.items()}}, counts["subcategory"]


def _counts() -> Counter:
    return Counter(c for r in store.resources.values() for c in r.categories)


def _top(category: str | None = None, n: int = 6, key=lambda r: facts.standing(r.source, r.popularity)) -> list[Row]:
    rows = (store.by_category.get(category, {}) if category else store.resources).values()
    return heapq.nlargest(n, rows, key=key)


@app.get("/v1/status")
async def status() -> dict[str, Any]:
    """What was loaded, when, and what failed."""
    return {"mode": "local preview", "resources": len(store.resources), "papers": len(store.papers),
            "releases": len(store.releases), "news": len(store.news), "hackathons": len(store.events),
            "prices": len(store.latest_prices()), "steps": store.runs}


@app.get("/v1/catalogue/categories")
@_brief
async def categories() -> dict[str, Any]:
    archive.keep_fresh()
    n, more = _counts(), archive.counts()
    return {"categories": [{**c.to_dict(), "count": n[c.slug] + more.get(c.slug, 0)} for c in CATEGORIES],
            "total_resources": len(store.resources) + sum(more.values()), "news": archive.news()}


@app.get("/v1/catalogue/categories/{slug}")
async def category(slug: str) -> dict[str, Any]:
    if slug not in BY_SLUG:
        raise _404()
    return {**BY_SLUG[slug].to_dict(detail=True), "count": _counts()[slug] + archive.counts().get(slug, 0)}


@app.get("/v1/catalogue/resources")
async def search(request: Request, q: str = "", category: str | None = None, subcategory: str | None = None,
                 sort: str = "relevance", page: int = 1, per_page: int = 24, understand: bool = True,
                 facets: bool = False) -> dict[str, Any]:
    if category and category not in BY_SLUG:
        raise _404()
    filters, ranges = parse_facet_params(list(request.query_params.multi_items()), category)
    parsed = parse_query(q, category) if understand and q else ParsedQuery(text=q.strip(), category=category)
    parsed.filters.update({k: list(v) for k, v in filters.items()})
    parsed.ranges.update(ranges)
    near: dict[str, list[Row]] = {}
    rows, relaxed = _match(parsed, subcategory, near if facets else None), False
    if not rows and q and understand and parsed.understood:
        parsed = ParsedQuery(text=" ".join(q.split()), category=category, filters=filters, ranges=ranges)
        near.clear()
        rows, relaxed = _match(parsed, subcategory, near if facets else None), True
    exact_total = len(rows)
    if 0 < exact_total < BROADEN_BELOW and understand and parsed.understood and "free_gpu" not in parsed.filters and (words := typed_words(q)):
        broad = ParsedQuery(text=words, category=category, filters={k: list(v) for k, v in filters.items()},
                            ranges=dict(ranges))
        have = {r.slug for _, r in rows}
        rows = [(s + 100, r) for s, r in rows]  # exact matches stay first
        rows += [x for x in _match(broad, subcategory) if x[1].slug not in have]
    order = {"newest": lambda x: x[1].released_at or EPOCH, "updated": lambda x: x[1].updated_at,
             "popular": lambda x: facts.standing(x[1].source, x[1].popularity)}
    if sort == "name":
        rows.sort(key=lambda x: x[1].name.lower())
    elif sort in order:
        rows.sort(key=order[sort], reverse=True)
    elif parsed.category == "models" and parsed.ranges.get("min_vram_gb", (None, None))[1] is not None:
        # With a memory limit, the most capable models that fit come first, not the most downloaded small ones.
        typed = _words(parsed.text)
        rows.sort(key=lambda x: (x[0] >= 100, all(w in x[1].name.lower() for w in typed),
                                 facts.fit_score(x[1].attributes.get("parameters_b") or 0, x[1].popularity)), reverse=True)
    elif "free_gpu" in parsed.filters:
        rows.sort(key=lambda x: (FREE_GPU.index(x[1].attributes["free_gpu"]), x[1].name.lower()))
    else:
        kind = parsed.category if not parsed.text else None  # looking through a kind: things of that kind before those that also belong to it
        rows.sort(key=lambda x: (x[0], x[1].resource_type == kind, facts.standing(x[1].source, x[1].popularity)), reverse=True)
    out = _paged([r for _, r in rows], max(1, page), min(max(1, per_page), 50))
    result = {**out, "items": [card(r) for r in out["items"]], "query": parsed.to_dict(), "relaxed": relaxed,
              "exact_total": exact_total,
              "semantic": False}
    if facets:
        result["facets"], result["subcategories"] = _facet_counts(parsed.category, [r for _, r in rows], near)
    return archive.go_on(result, subcategory, sort)


@app.get("/v1/catalogue/live")
async def live_batch(request: Request, q: str = "", category: str | None = None, subcategory: str | None = None,
                     cursor: str = "", stream: bool = False) -> Any:
    if category and category not in BY_SLUG:
        raise _404()
    filters, ranges = parse_facet_params(list(request.query_params.multi_items()), category)

    async def save(records: list[dict[str, Any]]) -> list[dict[str, Any]]:
        items: dict[str, dict[str, Any]] = {}
        for record in records:
            try:
                r = store.upsert(record)
            except (ValueError, TypeError):
                continue
            if live.fits(r, subcategory, filters, ranges):
                items[r.slug] = card(r)
        return list(items.values())

    try:
        if stream:
            if cursor:
                live.decode(cursor, live.feeds(category))
            return StreamingResponse(live.lines(category, typed_words(q), cursor, save), media_type="application/x-ndjson")
        batch = await live.gather(category, typed_words(q), cursor)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    records = batch.pop("records")
    return {**batch, "items": await save(records)}


@app.get("/v1/catalogue/interpret")
async def interpret(q: str) -> dict[str, Any]:
    return parse_query(q).to_dict()


@app.get("/v1/catalogue/suggest")
async def suggest(q: str = "", limit: int = 8) -> dict[str, Any]:
    t = q.strip().lower()
    if len(t) < 2:
        return {"suggestions": []}
    cats = [{"type": "category", "slug": c.slug, "name": c.name} for c in CATEGORIES
            if c.name.lower().startswith(t) or any(k.startswith(t) for k in c.keywords)][:3]
    rows = [r for r in store.resources.values() if t in r.name.lower()]
    rows.sort(key=lambda r: (not r.name.lower().startswith(t), r.source != "editorial", -(r.popularity or 0)))
    return {"suggestions": cats + [{"type": "resource", "slug": r.slug, "name": r.name,
                                    "resource_type": r.resource_type} for r in rows[:min(limit, 20)]]}


@app.get("/v1/catalogue/resources/{slug}")
async def resource(slug: str) -> dict[str, Any]:
    r = store.resources.get(slug)
    if r is None:
        if found := archive.detail(slug):
            return found
        raise _404()

    def end(edge: dict[str, Any], side: str, direction: str) -> dict[str, Any]:
        o = store.resources[edge[side]]
        return {"relation": edge["relation"], "direction": direction, "evidence_url": edge["evidence_url"],
                "source": edge["source"], "resource": {"slug": o.slug, "name": o.name, "resource_type": o.resource_type}}

    rels = [end(e, "to", "out") for e in _edges(slug) if e["from"] == slug]
    rels += [end(e, "from", "in") for e in _edges(slug) if e["to"] == slug]
    sources = [Row(s, source=name, fields={}) for name, s in (r.sources or {}).items()]
    data = service.detail(r, rels[:60], sources)
    tags, subs = set(r.tags), set(r.subcategories)
    alike = [x for x in store.resources.values() if x is not r and x.resource_type == r.resource_type
             and (subs & set(x.subcategories) or tags & set(x.tags))]
    alike.sort(key=lambda x: (len(tags & set(x.tags)), x.popularity or 0), reverse=True)
    data["alternatives"] = [card(x) for x in alike[:6]]
    data["versions"] = [{**v, "seen_at": v["seen_at"].isoformat()} for v in reversed(r.versions)][:20]
    groups = [c.slugs for c in extras.COLLECTIONS if slug in c.slugs]
    data["works_with"] = [card(store.resources[s]) for s in dict.fromkeys(s for g in groups for s in g)
                          if s in store.resources and store.resources[s].resource_type != r.resource_type][:6]
    rows = sorted((x for x in store.releases.values() if x.slug == slug), key=lambda x: x.published_at or EPOCH,
                  reverse=True)
    data["releases"] = [releases._row(x, previous=_previous(rows, x)) for x in rows[:15]]
    return data


def _previous(rows: list[Row], rel: Row) -> str:
    """The stable release before ``rel`` in a newest-first list."""
    older = [x for x in rows if x.kind == "release" and (x.published_at or EPOCH) < (rel.published_at or EPOCH)]
    return older[0].tag if older else ""


def _edges(slug: str) -> list[dict[str, Any]]:
    """Recorded relations plus the base model a Hugging Face card itself names."""
    out = [e for e in store.relations if slug in (e["from"], e["to"])]
    r = store.resources[slug]
    if r.resource_type == "models":
        mine, base = (r.attributes.get("hf_id") or "").lower(), (r.attributes.get("base_model") or "").lower()
        for x in store.resources.values():
            if x is r or x.resource_type != "models":
                continue
            hf = (x.attributes.get("hf_id") or "").lower()
            if base and hf == base:
                out.append(_derived(r, x))
            elif mine and (x.attributes.get("base_model") or "").lower() == mine:
                out.append(_derived(x, r))
    return out


def _derived(child: Row, parent: Row) -> dict[str, Any]:
    return {"from": child.slug, "to": parent.slug, "relation": "derived_from", "evidence_url": child.source_url,
            "source": "huggingface"}


@app.get("/v1/catalogue/graph/{slug}")
async def graph(slug: str, depth: int = 2) -> dict[str, Any]:
    if slug not in store.resources:
        raise _404()
    nodes, edges, frontier, truncated = {slug: 0}, {}, [slug], False
    for level in range(1, max(1, min(depth, 3)) + 1):
        nxt = []
        for s in frontier:
            for e in _edges(s):
                other = e["to"] if e["from"] == s else e["from"]
                if other not in nodes:
                    if len(nodes) >= 60:
                        truncated = True
                        continue
                    nodes[other] = level
                    nxt.append(other)
                edges[(e["from"], e["to"], e["relation"])] = e
        frontier = nxt
    rows = [store.resources[s] for s in nodes]
    return {"root": slug, "depth": depth, "truncated": truncated, "edges": list(edges.values()),
            "nodes": [{"slug": r.slug, "name": r.name, "resource_type": r.resource_type, "publisher": r.publisher,
                       "distance": nodes[r.slug]} for r in rows]}


@app.get("/v1/catalogue/compare")
async def compare(slugs: str) -> dict[str, Any]:
    wanted = list(dict.fromkeys(s.strip() for s in slugs.split(",") if s.strip()))[:extras.MAX_COMPARE]
    if len(wanted) < 2:
        raise HTTPException(422, "Give at least two slugs")
    found = [store.resources[s] for s in wanted if s in store.resources]
    return {"resources": [card(r) for r in found], "missing": [s for s in wanted if s not in store.resources],
            "rows": extras.compare_rows(found)}


@app.get("/v1/catalogue/hardware-match")
async def hardware_match(device: str, ram_gb: float, vram_gb: float | None = None, task: str | None = None) -> dict:
    if device not in extras.DEVICES:
        raise HTTPException(422, "unknown device")
    rows = (r for r in store.by_category.get("models", {}).values() if not task or _has(r, "tasks", [task]))
    return extras.match_models(rows, device=device, ram_gb=ram_gb, vram_gb=vram_gb)


@app.get("/v1/catalogue/collections")
async def collections() -> dict[str, Any]:
    return {"collections": [{**c.to_dict(), "curator": "InterAgent Protocol editors"} for c in extras.COLLECTIONS]}


@app.get("/v1/catalogue/collections/{slug}")
async def collection(slug: str) -> dict[str, Any]:
    c = extras.COLLECTIONS_BY_SLUG.get(slug)
    if c is None:
        raise _404()
    return {**c.to_dict(), "curator": "InterAgent Protocol editors",
            "items": [card(store.resources[s]) for s in c.slugs if s in store.resources]}


@app.get("/v1/catalogue/changes")
async def changes(category: str | None = None, limit: int = 50) -> dict[str, Any]:
    return {"items": [card(r) for r in _top(category, min(limit, 100), key=lambda r: r.updated_at)]}


def _publishers() -> dict[str, list[Row]]:
    out: dict[str, list[Row]] = {}
    for r in store.resources.values():
        if key := publisher_slug(r.publisher):
            out.setdefault(key, []).append(r)
    return out


@app.get("/v1/catalogue/publishers")
@_brief
async def publishers() -> dict[str, Any]:
    rows = [{"slug": k, "name": Counter(r.publisher for r in v).most_common(1)[0][0], "count": len(v)}
            for k, v in _publishers().items()]
    return {"publishers": sorted(rows, key=lambda p: (-p["count"], p["name"].lower()))[:500]}


@app.get("/v1/catalogue/publishers/{slug}")
async def publisher(slug: str) -> dict[str, Any]:
    rows = sorted(_publishers().get(slug) or [], key=lambda r: -(r.popularity or 0))[:200]
    if not rows:
        raise _404()
    return {"slug": slug, "name": rows[0].publisher, "count": len(rows), "verified_listings": [],
            "categories": sorted({c for r in rows for c in r.categories}),
            "last_updated": max(r.updated_at for r in rows).isoformat(), "items": [card(r) for r in rows]}


@app.get("/v1/catalogue/highlights")
@_brief
async def highlights() -> dict[str, Any]:
    fresh = {(now() - timedelta(days=d)).date().isoformat() for d in (0, 1, 2)}

    def hub(r: Row) -> int:
        return r.attributes.get("trending_score") or 0 if r.attributes.get("trending_on") in fresh else 0

    newest = lambda r: r.released_at or EPOCH  # noqa: E731
    recent = now() - timedelta(days=30)
    shelves = [
        {"key": "hub_models", "title": "Trending models", "note": "By Hugging Face's trending score, read today",
         "category": "models", "items": [r for r in _top("models", 6, hub) if hub(r)]},
        {"key": "new_repos", "title": "New and climbing", "note": "Repositories created in the last 30 days",
         "items": _top(None, 6, lambda r: (r.popularity or 0) if r.source == "github" and newest(r) >= recent else -1)},
        {"key": "new_mcp_servers", "title": "New MCP servers", "category": "mcp-servers",
         "items": _top("mcp-servers", 6, newest)},
        {"key": "popular_agents", "title": "Popular agents", "category": "agents", "items": _top("agents")},
        {"key": "developer_tools", "title": "Coding agents", "category": "coding-agents", "items": _top("coding-agents")},
        {"key": "hub_datasets", "title": "Trending datasets", "category": "datasets",
         "items": [r for r in _top("datasets", 6, hub) if hub(r)]},
    ]
    return {"shelves": [{**s, "items": [card(r) for r in s["items"]]} for s in shelves if s["items"]]}


@app.get("/v1/catalogue/stack")
async def stack(goal: str = "rag", open_source: bool = False, self_hosted: bool = False) -> dict[str, Any]:
    if goal not in insights.GOALS:
        raise _404()
    title, layers = insights.GOALS[goal]
    out = []
    for layer in layers:
        rows = [r for r in _top(layer.category, len(store.resources))
                if all(_has(r, k, [v]) for k, v in layer.filters)]
        if open_source:
            ok = ("open-source", "open-weight") if layer.category == "models" else ("open-source",)
            rows = [r for r in rows if r.license_class in ok]
        if self_hosted:
            cat = BY_SLUG[layer.category]
            if cat.facet("deployment"):
                rows = [r for r in rows if _has(r, "deployment", ["self-hosted", "local"])]
            elif layer.category == "models":
                rows = [r for r in rows if _has(r, "availability", ["open-weight"])]
            else:
                rows = [r for r in rows if r.repo_url]
        out.append({"key": layer.key, "label": layer.label, "category": layer.category, "why": layer.why,
                    "items": [card(r) for r in rows[:3]]})
    return {"goal": goal, "title": title, "open_source": open_source, "self_hosted": self_hosted, "layers": out,
            "goals": {k: v[0] for k, v in insights.GOALS.items()}}


@app.get("/v1/catalogue/quality")
async def quality() -> dict[str, Any]:
    rows, pct = list(store.resources.values()), insights._pct
    core = ("summary", "publisher", "license", "version", "docs_url")
    filled = sum(bool(r[k]) for r in rows for k in core) + sum(bool(r.website_url or r.repo_url) for r in rows)
    month = now() - timedelta(days=30)
    names = Counter(r.name.lower() for r in rows)
    return {
        "generated_at": now().isoformat(), "resources": len(rows), "by_source": dict(Counter(r.source for r in rows)),
        "source_attribution_pct": pct(sum(bool(r.source_url or r.website_url or r.repo_url) for r in rows), len(rows)),
        "license_identified_pct": pct(sum(r.license_class != "unknown" for r in rows), len(rows)),
        "metadata_completeness_pct": pct(filled, len(rows) * (len(core) + 1)),
        "checked_last_30_days_pct": pct(sum(r.last_checked_at >= month for r in rows), len(rows)),
        "links": {"checked": 0, "working": 0, "working_pct": None},
        "duplicates": {"merged_from_several_sources": sum(len(r.sources) > 1 for r in rows),
                       "names_listed_more_than_once": sum(n > 1 for n in names.values())},
        "verification": [{"key": k, "label": label, "checked": 0, "passed": 0} for k, label in VERIFICATION_CHECKS],
        "search_last_30_days": {"searches": 0, "success_pct": None, "click_through_pct": None}, "submissions": {},
        "version_updates_last_30_days": sum(v["seen_at"] >= month for r in rows for v in r.versions)}


@app.get("/v1/catalogue/security")
async def security_flagged() -> dict[str, Any]:
    return {"items": [x for x in (security.report(r) for r in store.resources.values()) if x["flagged"]][:100]}


@app.get("/v1/catalogue/security/{slug}")
async def security_report(slug: str) -> dict[str, Any]:
    if slug not in store.resources:
        raise _404()
    return security.report(store.resources[slug])


@app.get("/v1/catalogue/verification-checks")
async def checks() -> dict[str, Any]:
    return {"checks": [{"key": k, "label": label} for k, label in VERIFICATION_CHECKS]}


@app.get("/v1/catalogue/sitemap")
@_brief
async def sitemap() -> dict[str, Any]:
    latest = heapq.nlargest(45_000, store.resources.values(), key=lambda r: r["updated_at"])  # a sitemap may hold 50,000
    return {"resources": [{"slug": r.slug, "updated_at": r.updated_at.isoformat()} for r in latest],
            "categories": [c.slug for c in CATEGORIES]}


@app.post("/v1/catalogue/events/click", status_code=204)
async def click(request: Request) -> None:
    slug = str((await request.json()).get("slug") or "")
    if slug in store.resources:
        store.clicks = [*store.clicks[-5000:], {"slug": slug, "at": now()}]
        store._dirty = True


# ------------------------------------------------------------------- intel --
def _papers(q: str = "", topic: str | None = None, author: str | None = None, has_code: bool | None = None,
            paper_type: str | None = None, since_days: int | None = None, min_citations: int | None = None,
            institution: str | None = None, venue: str | None = None, new_code: bool = False,
            sort: str = "newest") -> list[Row]:
    words, out, at = _words(q), [], now()
    for p in store.papers.values():
        when = p.published_at or EPOCH
        if (topic and topic not in p.topics) or (has_code is not None and bool(p.code_urls) != has_code):
            continue
        if (paper_type and p.paper_type != paper_type) or (since_days and when < at - timedelta(days=since_days)):
            continue
        if author and author.lower() not in "|".join(p.authors).lower():
            continue
        if institution and institution.lower() not in "|".join(p.affiliations or []).lower():
            continue
        if (venue and venue.lower() not in (p.venue or "").lower()) or (
                min_citations and (p.citation_count or 0) < min_citations):
            continue
        if new_code and not (p.code_urls and when < at - timedelta(days=30)
                             and (p.source_updated_at or EPOCH) >= at - timedelta(days=30)):
            continue
        if words:
            title, hay = p.title.lower(), f"{p.title} {' '.join(p.authors)} {p.abstract}".lower()
            if not all(w in hay for w in words):
                continue
            out.append((sum(w in title for w in words) if sort == "relevance" else 0, when, p))
        else:
            out.append(((p.citation_count or 0) if sort == "citations" else 0, when, p))
    return [p for *_, p in sorted(out, key=lambda x: x[:2], reverse=True)]


def _paper_page(rows: list[Row], page: int, per_page: int = 24) -> dict[str, Any]:
    out = _paged(rows, page, per_page)
    return {**out, "items": [papers.card(p) for p in out["items"]],
            "topics": [{"slug": k, "name": v[0]} for k, v in papers.TOPICS.items()]}


@app.get("/v1/intel/papers")
async def list_papers(q: str = "", topic: str | None = None, author: str | None = None, has_code: bool | None = None,
                      paper_type: str | None = None, since_days: int | None = None, min_citations: int | None = None,
                      institution: str | None = None, venue: str | None = None, new_code: bool = False,
                      sort: str = "newest", page: int = 1) -> dict[str, Any]:
    return _paper_page(_papers(q, topic, author, has_code, paper_type, since_days, min_citations, institution, venue,
                               new_code, sort), page)


@app.get("/v1/intel/conferences")
async def list_conferences(view: Literal["open", "upcoming", "past"] = "open",
                           q: Annotated[str, Query(max_length=100)] = "",
                           page: Annotated[int, Query(ge=1, le=200)] = 1) -> dict[str, Any]:
    """AI conferences with submission deadlines, from two open lists."""
    try:
        return await conferences.listing(view, q, page)
    except SourceUnavailable as exc:
        raise HTTPException(503, "The conference list cannot be reached right now") from exc


@app.get("/v1/intel/papers/live")
async def older_papers(q: str = "", topic: str | None = None, cursor: str = "") -> dict[str, Any]:
    if topic and topic not in papers.TOPICS:
        raise HTTPException(400, "unknown topic")
    found, nxt = await _arxiv(q, topic, cursor)
    rows = store.add_papers(found)
    return {"items": [papers.card(p) for p in rows], "cursor": nxt, "sources": ["arXiv"], "retry_after": 0}


app.get("/v1/intel/news/live")(community_news)


@app.get("/v1/intel/papers/{slug}")
async def paper(slug: str) -> dict[str, Any]:
    p = store.papers.get(slug)
    if p is None:
        raise _404("paper not found")
    names, topics, when = set(p.authors), set(p.topics), p.published_at or EPOCH
    others = [x for x in store.papers.values() if x is not p]
    same = sorted((x for x in others if names & set(x.authors)), key=lambda x: x.published_at or EPOCH, reverse=True)
    later = sorted((x for x in others if (x.published_at or EPOCH) > when and len(topics & set(x.topics)) >= min(
        2, len(topics) or 9)), key=lambda x: x.published_at)
    repos = {u.lower().rstrip("/") for u in p.code_urls}
    linked = []
    for r in store.resources.values():
        if p.arxiv_id and p.arxiv_id in (r.attributes.get("arxiv_ids") or []):
            linked.append((r, "cites this paper on its source card"))
        elif r.repo_url and r.repo_url.lower() in repos:
            linked.append((r, "is the code repository the authors link"))
    return {**papers.card(p), "scholar": None, "references": [], "cited_by_tracked": [], "abstract": p.abstract,
            "authors": p.authors, "affiliations": p.affiliations or [], "source_categories": p.source_categories,
            "topic_names": {t: papers.TOPICS[t][0] for t in p.topics if t in papers.TOPICS},
            "paper_type": p.paper_type, "doi": p.doi, "arxiv_id": p.arxiv_id, "pdf_url": p.pdf_url,
            "code_urls": p.code_urls, "project_url": p.project_url, "citation_source": p.citation_source,
            "source_updated_at": p.source_updated_at.isoformat() if p.source_updated_at else None,
            "last_checked_at": p.last_checked_at.isoformat(), "source": p.source,
            "resources": [{"slug": r.slug, "name": r.name, "resource_type": r.resource_type, "evidence": e}
                          for r, e in linked[:30]],
            "by_same_authors": [papers.card(x) for x in same[:6]],
            "later_on_same_topics": [papers.card(x) for x in later[:6]]}


def _releases(days: int = 30, category: str | None = None, flag: str | None = None, prereleases: bool = False,
              publisher: str | None = None, slugs: list[str] | None = None) -> list[tuple[Row, Row]]:
    since, out = now() - timedelta(days=days), []
    for rel in store.releases.values():
        r = store.resources.get(rel.slug)
        if r is None or (rel.published_at or rel.discovered_at) < since:
            continue
        if (category and category not in r.categories) or (flag and flag not in rel.flags):
            continue
        if (not prereleases and rel.kind != "release") or (slugs and r.slug not in slugs):
            continue
        if publisher and (r.publisher or "").lower() != publisher.lower():
            continue
        out.append((rel, r))
    return sorted(out, key=lambda x: x[0].published_at or x[0].discovered_at, reverse=True)


def _release_page(rows: list[tuple[Row, Row]], page: int = 1, per_page: int = 30, days: int = 30) -> dict[str, Any]:
    out = _paged(rows, page, per_page)
    return {**out, "days": days, "items": [releases._row(rel, r) for rel, r in out["items"]]}


@app.get("/v1/intel/releases")
async def list_releases(days: int = 30, category: str | None = None, flag: str | None = None, prereleases: bool = False,
                        publisher: str | None = None, slugs: str | None = None, latest: bool = False,
                        page: int = 1) -> dict[str, Any]:
    rows = _releases(days, category, flag, prereleases, publisher, slugs.split(",") if slugs else None)
    if latest:  # rows are newest first, so the first one seen for a project is its latest
        seen: set[str] = set()
        rows = [x for x in rows if x[1].slug not in seen and not seen.add(x[1].slug)]
    return _release_page(rows, page, days=days)


def _full_release(rid: str) -> dict[str, Any]:
    rel = store.releases.get(rid)
    if rel is None or rel.slug not in store.resources:
        raise _404("release not found")
    rows = sorted((x for x in store.releases.values() if x.slug == rel.slug), key=lambda x: x.published_at or EPOCH,
                  reverse=True)
    return releases._row(rel, store.resources[rel.slug], _previous(rows, rel), full=True)


@app.get("/v1/intel/releases/compare")
async def compare_releases(a: str, b: str) -> dict[str, Any]:
    x, y = _full_release(a), _full_release(b)
    if x["resource"]["slug"] != y["resource"]["slug"]:
        raise HTTPException(400, "pick two releases of the same resource")
    older, newer = sorted((x, y), key=lambda r: r["published_at"] or "")
    between = sorted((r for r in store.releases.values() if r.slug == x["resource"]["slug"] and r.published_at
                      and (older["published_at"] or "") < r.published_at.isoformat() < (newer["published_at"] or "")),
                     key=lambda r: r.published_at)
    full = [releases._row(r, full=True) for r in between]
    return {"older": older, "newer": newer, "between": full,
            "flags_since": sorted({f for r in [newer, *full] for f in r["flags"]})}


@app.get("/v1/intel/releases/{rid}")
async def release(rid: str) -> dict[str, Any]:
    return _full_release(rid)


@app.get("/v1/intel/new")
async def new(window: str = "week", view: str = "released", category: str | None = None, source: str | None = None,
              publisher: str | None = None, license_class: str | None = None, pricing: str | None = None, q: str = "",
              sort: str = "newest", page: int = 1) -> dict[str, Any]:
    days = feed.WINDOWS.get(window, 7)
    since = now() - timedelta(days=days)
    rows = list(store.resources.values())
    out = {r.slug for r in rows if (r.released_at or EPOCH) >= since}
    base = {"view": view, "window": window, "since": since.isoformat(),
            "counts": {"released": len(out), "listed": sum(r.created_at >= since and r.slug not in out for r in rows)}}
    if view == "papers":
        return {**_paper_page(_papers(q, since_days=days), page, 30), **base}
    if view == "releases":
        return {**_release_page(_releases(days, category, publisher=publisher), page, days=days), **base}

    def seen(r: Row) -> datetime:
        return max((v["seen_at"] for v in r.versions), default=EPOCH)

    picks = {"released": lambda r: r.slug in out, "listed": lambda r: r.created_at >= since and r.slug not in out,
             "community": lambda r: r.source == "community",
             "updated": lambda r: len(r.versions) > 1 and seen(r) >= since}
    order = {"released": lambda r: r.released_at or EPOCH, "updated": seen}.get(view, lambda r: r.created_at)
    kind = {"listed": "newly-listed", "community": "community", "updated": "updated"}.get(view, "new-release")
    found = [r for r in rows if picks.get(view, picks["released"])(r)
             and (not category or category in r.categories) and (not source or r.source == source)
             and (not publisher or (r.publisher or "").lower() == publisher.lower())
             and (not license_class or r.license_class == license_class) and (not pricing or r.pricing == pricing)
             and all(w in (r.name + " " + r.summary).lower() for w in _words(q))]
    found.sort(key=(lambda r: r.popularity or 0) if sort == "popular" else order, reverse=True)
    res = _paged(found, page, 30)
    items = [feed._item(r, kind, {"version": r.version, "version_seen_at": seen(r).isoformat()}
                        if view == "updated" else None) for r in res["items"]]
    return {**res, **base, "items": items}


def _movers(metric: str, days: int, category: str | None, limit: int, declining: bool = False) -> list[dict[str, Any]]:
    start, today, out = (now() - timedelta(days=days)).date().isoformat(), now().date().isoformat(), []
    for slug, metrics in store.snapshots.items():
        r, series = store.resources.get(slug), sorted((metrics.get(metric) or {}).items())
        before = [x for x in series if x[0] <= start]
        if r is None or not before or series[-1][0] <= start or (category and category not in r.categories):
            continue
        (d0, v0), (d1, v1) = before[-1], series[-1]
        delta = v1 - v0
        if (delta <= -trends.MIN_DELTA[metric]) if declining else (delta >= trends.MIN_DELTA[metric]):
            out.append({"slug": slug, "name": r.name, "resource_type": r.resource_type, "publisher": r.publisher,
                        "from": v0, "to": v1, "change": delta, "change_pct": round(100 * delta / max(v0, 1), 1),
                        "measured_from": f"{d0}T00:00:00+00:00", "measured_to": f"{d1 or today}T00:00:00+00:00"})
    return sorted(out, key=lambda x: x["change_pct"], reverse=not declining)[:limit]


def _activity(days: int, category: str | None = None, limit: int = 20) -> list[dict[str, Any]]:
    start, cur, prev = now() - timedelta(days=days), Counter(), Counter()
    for rel, r in _releases(2 * days, category):
        (cur if (rel.published_at or rel.discovered_at) >= start else prev)[r.slug] += 1
    rows = [{"slug": s, "name": store.resources[s].name, "resource_type": store.resources[s].resource_type,
             "releases": n, "previous_window": prev[s]} for s, n in cur.items()]
    return sorted(rows, key=lambda x: (x["releases"] - x["previous_window"], x["releases"]), reverse=True)[:limit]


def _topics(days: int) -> list[dict[str, Any]]:
    """Papers per topic against the window before it, only when the loaded papers reach back that far."""
    at = now()
    oldest = min((p.published_at for p in store.papers.values() if p.published_at), default=at)
    covered = oldest <= at - timedelta(days=2 * days - 1)
    cur, prev = Counter(), Counter()
    for p in _papers(since_days=2 * days):
        (cur if p.published_at >= at - timedelta(days=days) else prev).update(p.topics)
    if not covered:
        return []
    rows = [{"topic": t, "name": papers.TOPICS[t][0], "papers": n, "previous_window": prev[t],
             "change_pct": round(100 * (n - prev[t]) / prev[t], 1) if prev[t] else None} for t, n in cur.items()]
    return sorted(rows, key=lambda x: x["papers"] - x["previous_window"], reverse=True)


def _families(days: int | None = None, q: str = "") -> dict[str, list[Row]]:
    out: dict[str, list[Row]] = {}
    since = now() - timedelta(days=days) if days else None
    for r in store.resources.values():
        base = r.attributes.get("base_model")
        if base and r.resource_type == "models" and q.lower() in base.lower() and (
                since is None or (r.released_at or EPOCH) >= since):
            out.setdefault(base, []).append(r)
    return dict(sorted(out.items(), key=lambda kv: -len(kv[1])))


@app.get("/v1/intel/trends")
async def get_trends(days: int = 7, category: str | None = None) -> dict[str, Any]:
    at = now()
    today = (at - timedelta(days=2)).date().isoformat()
    in_cat = [r for r in store.resources.values() if not category or category in r.categories]
    hub = sorted((r for r in in_cat if (r.attributes.get("trending_on") or "") >= today),
                 key=lambda r: -r.attributes.get("trending_score", 0))
    fresh = [trends.breakout_row(r, at) for r in in_cat if r.source == "github" and r.released_at
             and r.released_at >= at - timedelta(days=30)]
    coverage: dict[str, list[str]] = {}
    for metrics in store.snapshots.values():
        for m, series in metrics.items():
            coverage.setdefault(m, []).append(min(series))
    clicks, before = Counter(), Counter()
    for c in store.clicks:
        if c["at"] >= at - timedelta(days=2 * days) and c["slug"] in store.resources:
            (clicks if c["at"] >= at - timedelta(days=days) else before)[c["slug"]] += 1
    name = lambda s: {"slug": s, "name": store.resources[s].name,  # noqa: E731
                      "resource_type": store.resources[s].resource_type}
    rising = {m: _movers(m, days, category, 10) for m in trends.METRICS}
    falling = {m: _movers(m, days, category, 5, True) for m in ("hf_downloads", "npm_downloads")}
    return {"window_days": days, "generated_at": at.isoformat(), "metrics": trends.METRICS,
            "coverage": [{"metric": m, "resources": len(d), "since": f"{min(d)}T00:00:00+00:00"}
                         for m, d in coverage.items()],
            "rising": {k: v for k, v in rising.items() if v}, "falling": {k: v for k, v in falling.items() if v},
            "hub_trending": [trends.hub_row(r) for r in hub[:20]],
            "breakout_repositories": sorted(fresh, key=lambda x: -x["stars_per_day"])[:20],
            "release_activity": _activity(days, category), "research_topics": _topics(max(days, 7)),
            "platform_engagement": [{**name(s), "clicks": n, "previous_window": before[s]}
                                    for s, n in clicks.most_common(15)],
            "losing_activity": [{**name(r.slug), "status": r.maintenance_status,
                                 "checked_at": r.last_checked_at.isoformat()} for r in in_cat
                                if r.maintenance_status in ("archived", "unmaintained")][:20],
            "emerging_model_families": [{"base_model": b, "new_derivatives": len(v)}
                                        for b, v in list(_families(max(days, 30)).items())[:10]]}


@app.get("/v1/intel/trends/resource/{slug}")
async def resource_trend(slug: str) -> dict[str, Any]:
    return {"slug": slug, "metrics": trends.METRICS,
            "series": {m: [{"day": d, "value": v} for d, v in sorted(s.items())]
                       for m, s in (store.snapshots.get(slug) or {}).items()}}


@app.get("/v1/intel/report")
async def report(period: str = "week") -> dict[str, Any]:
    days = 30 if period == "month" else 7
    since = now() - timedelta(days=days)
    fresh = [r for r in store.resources.values() if (r.released_at or EPOCH) >= since]
    recent = _releases(days)
    return {"period": "month" if days == 30 else "week", "since": since.isoformat(), "until": now().isoformat(),
            "released_by_type": [{"resource_type": t, "count": n}
                                 for t, n in Counter(r.resource_type for r in fresh).most_common()],
            "papers": len(_papers(since_days=days)), "releases": len(recent),
            "most_popular_new": [feed._item(r, "new-release")
                                 for r in sorted(fresh, key=lambda r: -(r.popularity or 0))[:10]],
            "breaking_releases": _release_page(_releases(days, flag="breaking"), per_page=10)["items"],
            "security_releases": _release_page(_releases(days, flag="security"), per_page=10)["items"],
            "papers_most_cited": [papers.card(p) for p in _papers(since_days=days, sort="citations")[:8]],
            "research_topics": _topics(days)[:8], "release_activity": _activity(days)[:8],
            "rising_stars": _movers("github_stars", days, None, 8)}


@app.get("/v1/intel/model-history")
async def model_history(q: str = "") -> dict[str, Any]:
    def span(rows: list[Row]) -> list[str | None]:
        dates = sorted(r.released_at for r in rows if r.released_at)
        return [dates[0].isoformat(), dates[-1].isoformat()] if dates else [None, None]

    return {"items": [{"base_model": b, "derivatives": len(v), "first_derivative_at": span(v)[0],
                       "latest_derivative_at": span(v)[1]} for b, v in list(_families(q=q.strip()).items())[:60]]}


@app.get("/v1/intel/model-history/family")
async def family(base: str) -> dict[str, Any]:
    b = base.lower()
    models = [r for r in store.resources.values() if r.resource_type == "models"]
    root = next((r for r in models if (r.attributes.get("hf_id") or "").lower() == b), None)
    kids = [r for r in models if (r.attributes.get("base_model") or "").lower() == b]
    if root is None and not kids:
        raise _404("model family not found")

    def event(r: Row, kind: str, label: str, official: bool) -> dict[str, Any]:
        return {"date": r.released_at.isoformat() if r.released_at else None, "kind": kind, "label": label,
                "slug": r.slug, "name": r.name, "publisher": r.publisher, "official": official, "source": r.source}

    events = [event(root, "first-listed", "Hugging Face repository created", True)] if root else []
    for r in kids:
        rel = r.attributes.get("base_relation") or "derivative"
        events.append(event(r, rel, feed.RELATION_LABEL.get(rel, "Derivative"),
                            (r.publisher or "").lower() == b.split("/")[0]))
    events.sort(key=lambda e: e["date"] or "9999")
    official = sum(e["official"] for e in events)
    return {"base_model": base, "root": card(root) if root else None, "events": events, "official_count": official,
            "community_count": len(events) - official,
            "completeness": "Incomplete. This timeline only holds the Hugging Face repository creation dates of the "
                            "models loaded here whose card names this base model."}


@app.get("/v1/intel/prompts")
async def list_prompts(q: str = "", category: str | None = None, complexity: str | None = None,
                       output_format: str | None = None, page: int = 1) -> dict[str, Any]:
    rows = [p for p in store.prompts.values() if (not category or p.category == category)
            and (not complexity or p.complexity == complexity) and (not output_format or p.output_format == output_format)
            and all(w in prompts._search_text(p).lower() for w in _words(q))]
    n = Counter(p.category for p in store.prompts.values())
    out = _paged(rows, page, 24)
    return {**out, "items": [prompts.card(p) for p in out["items"]],
            "categories": [{"slug": k, "name": v, "count": n[k]} for k, v in prompts.CATEGORIES.items()]}


@app.get("/v1/intel/prompts/{slug}")
async def prompt(slug: str) -> dict[str, Any]:
    p = store.prompts.get(slug)
    if p is None:
        raise _404("prompt not found")
    return {**prompts.detail(p), "forks": [], "versions": [
        {"version": 1, "content": p.content, "note": "First version", "created_at": p.created_at.isoformat()}]}


@app.get("/v1/intel/hackathons")
async def list_events(view: str = "upcoming", q: str = "", country: str | None = None, city: str | None = None,
                      format: str | None = None, students: bool | None = None, individuals: bool | None = None,
                      beginner: bool | None = None, free: bool | None = None, organizer: str | None = None,
                      organizer_type: str | None = None, theme: str | None = None, min_prize: int | None = None,
                      page: int = 1) -> dict[str, Any]:
    at = now()
    views = {
        "upcoming": lambda h: not h.cancelled and (not h.ends_at or h.ends_at >= at),
        "active": lambda h: not h.cancelled and h.starts_at and h.starts_at <= at and (not h.ends_at or h.ends_at >= at),
        "closing-soon": lambda h: not h.cancelled and h.registration_deadline
        and at <= h.registration_deadline <= at + timedelta(days=7),
        "new": lambda h: h.discovered_at >= at - timedelta(days=14),
        "past": lambda h: h.cancelled or (h.ends_at and h.ends_at < at), "all": lambda h: True}
    same = {"country": country, "city": city, "organizer": organizer, "organizer_type": organizer_type, "format": format}
    flags = {"students": students, "individuals": individuals, "beginner_friendly": beginner, "free": free}
    rows = [h for h in store.events.values() if h.status == "published" and views.get(view, views["upcoming"])(h)
            and all(not v or (h[k] or "").lower() == v.lower() for k, v in same.items())
            and all(v is None or h[k] is v for k, v in flags.items())
            and (not theme or theme.lower() in h.themes) and (not min_prize or (h.prize_usd or 0) >= min_prize)
            and all(w in " ".join([h.name, h.description or "", h.organizer, *h.themes, *h.technologies]).lower()
                    for w in _words(q))]
    far = at + timedelta(days=9999)
    if view == "past":
        rows.sort(key=lambda h: h.ends_at or EPOCH, reverse=True)
    else:
        rows.sort(key=lambda h: h.registration_deadline or h.starts_at or h.ends_at or far)
    out = _paged(rows, page, 24)
    return {**out, "items": [hackathons.card(h) for h in out["items"]], "view": view}


@app.get("/v1/intel/hackathons.ics")
async def calendar(slug: str | None = None) -> Response:
    rows = [h for h in store.events.values() if (h.slug == slug if slug else not h.ends_at or h.ends_at >= now())]
    return Response(hackathons.ics([hackathons.card(h) for h in rows[:200]], "http://localhost:3000"),
                    media_type="text/calendar; charset=utf-8")


@app.get("/v1/intel/hackathons/{slug}")
async def event(slug: str) -> dict[str, Any]:
    h = next((x for x in store.events.values() if x.slug == slug), None)
    if h is None:
        raise _404("event not found")
    related = [x for x in store.events.values() if x is not h and not x.cancelled
               and (not x.ends_at or x.ends_at >= now()) and (x.organizer == h.organizer or set(x.themes) & set(h.themes))]
    return {**hackathons.detail(h), "related": [hackathons.card(x) for x in related[:6]]}


@app.get("/v1/intel/announcements")
async def news(publisher: str | None = None, kind: str | None = None, q: str = "", page: int = 1) -> dict[str, Any]:
    names = {"press": announcements.PRESS, "official": announcements.FEEDS}.get(kind or "", announcements.ALL_FEEDS)
    # An undated entry is placed by when it was first seen, and a post dated ahead of time waits for its date.
    rows = [a for a in store.news.values() if a.publisher in names and (a.published_at or a.discovered_at) <= now()
            and (not publisher or a.publisher.lower() == publisher.lower())
            and all(w in a.title.lower() for w in _words(q))]
    rows.sort(key=lambda a: a.published_at or a.discovered_at, reverse=True)
    out = _paged(rows, page, 40)
    return {**out, "items": [announcements.row(a) for a in out["items"]], "publishers": sorted(names)}


@app.get("/v1/intel/prices")
async def prices(q: str = "", sort: str = "name") -> dict[str, Any]:
    rows = [p for p in store.latest_prices().values() if q.lower() in f"{p.model_id} {p.name}".lower()]
    num = lambda k: lambda p: (p[k] is None, p[k] or 0)  # noqa: E731
    rows.sort(key={"input": num("prompt_usd_per_mtok"), "output": num("completion_usd_per_mtok"),
                   "context": lambda p: -(p.context_length or 0)}.get(sort, lambda p: p.name.lower()))
    return {"items": [pricing.row(p) for p in rows], "total": len(rows), "source": "OpenRouter list prices"}


@app.get("/v1/intel/prices/changes")
async def price_changes() -> dict[str, Any]:
    first: dict[str, Row] = {}
    for p in store.prices:
        first.setdefault(p.model_id, p)
    return {"items": [pricing.row(p) for p in reversed(store.prices) if p is not first[p.model_id]][:50]}


@app.get("/v1/intel/prices/model/{mid:path}")
async def price_history(mid: str) -> dict[str, Any]:
    rows = [pricing.row(p) for p in store.prices if p.model_id == mid]
    if not rows:
        raise _404("model not found")
    return {"model_id": mid, "history": rows}


@app.get("/v1/intel/prices/hf/{hf:path}")
async def prices_for_hf(hf: str) -> dict[str, Any]:
    ids = dict.fromkeys(p.model_id for p in store.prices if p.hf_id == hf)
    return {"hf_id": hf, "models": [{"model_id": m, "history": [pricing.row(p) for p in store.prices if p.model_id == m]}
                                    for m in ids]}


@app.get("/v1/public/agents")
async def agents() -> dict[str, Any]:
    return {"agents": []}  # network agents live in the full backend


@app.api_route("/{path:path}", methods=["GET", "POST", "PUT", "PATCH", "DELETE"])
async def unsupported(path: str, request: Request) -> JSONResponse:
    if request.method == "GET" and not path.startswith(("v1/intel/account", "v1/tasks")):
        return JSONResponse({"detail": "not found"}, 404)
    return JSONResponse({"detail": "This local preview is read-only. Run the full backend for submissions "
                                   "and network agents."}, 503)
