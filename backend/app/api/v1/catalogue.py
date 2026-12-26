"""Public API of the universal AI resource catalogue (read-only, plus moderated submissions).

Filters use one query parameter per facet value, so filtered searches are plain
shareable URLs::

    /v1/catalogue/resources?category=models&f.tasks=coding&f.hardware=cpu&max.parameters_b=4
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from dataclasses import replace
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.concurrency import run_in_threadpool

from app.catalogue import archive, extras, service
from app.catalogue.identity import VERIFICATION_CHECKS, normalize_url
from app.catalogue.query import parse_query, typed_words
from app.catalogue.taxonomy import BY_SLUG, CATEGORIES, AttributeError_, Facet
from app.core.database import get_session_factory
from app.core.dependencies import get_db_session, require_scope
from app.intel import free
from app.models.catalogue import CatalogueResource, CatalogueSubmission

router = APIRouter(prefix="/catalogue", tags=["catalogue"])
DB = Annotated[AsyncSession, Depends(get_db_session, scope="function")]


def parse_facet_params(
    params: list[tuple[str, str]], category: str | None
) -> tuple[dict[str, list[str]], dict[str, tuple[float | None, float | None]]]:
    """Read ``f.<facet>``, ``min.<facet>`` and ``max.<facet>`` parameters, rejecting unknown facets."""
    known: dict[str, Facet] = {}
    for f in (f for c in ([BY_SLUG[category]] if category else CATEGORIES) for f in c.all_facets):
        have = known.setdefault(f.key, f)
        if have is not f and have.options:  # searching everything: an option of any category will do
            known[f.key] = replace(have, options=tuple(dict.fromkeys((*have.options, *f.options))) if f.options else ())
    filters: dict[str, list[str]] = {}
    ranges: dict[str, list[float | None]] = {}
    for name, value in params:
        prefix, _, key = name.partition(".")
        if prefix not in ("f", "min", "max") or not key:
            continue
        facet = known.get(key)
        if facet is None:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, f"Unknown filter '{key}'" + (
                f" for category '{category}'" if category else ""))
        if prefix == "f":
            if facet.type == "range":
                raise HTTPException(status.HTTP_400_BAD_REQUEST, f"Use min.{key} / max.{key} for '{key}'")
            if facet.options and value not in facet.options:
                raise HTTPException(
                    status.HTTP_400_BAD_REQUEST, f"'{value}' is not a value of '{key}' ({', '.join(facet.options)})"
                )
            if facet.type == "bool" and value not in ("true", "false"):
                raise HTTPException(status.HTTP_400_BAD_REQUEST, f"'{key}' takes true or false")
            filters.setdefault(key, [])
            if value not in filters[key]:
                filters[key].append(value)
        else:
            if facet.type != "range":
                raise HTTPException(status.HTTP_400_BAD_REQUEST, f"'{key}' is not a numeric filter")
            try:
                number = float(value)
            except ValueError as exc:
                raise HTTPException(status.HTTP_400_BAD_REQUEST, f"{name} must be a number") from exc
            bounds = ranges.setdefault(key, [None, None])
            bounds[0 if prefix == "min" else 1] = number
    return filters, {k: (v[0], v[1]) for k, v in ranges.items()}


async def _shared(response: Response) -> None:
    """The same for everyone: caches near the visitors may keep it for a few minutes, and show it while they fetch the next."""
    response.headers["Cache-Control"] = "public, max-age=0, s-maxage=300, stale-while-revalidate=86400"
    response.headers["Vary"] = "Origin"


SHARED = [Depends(_shared)]


@router.get("/categories", dependencies=SHARED)
async def list_categories(db: DB) -> dict[str, Any]:
    archive.keep_fresh()
    counts, more = await service.category_overview(db), archive.counts()
    return {
        "categories": [{**c.to_dict(), "count": counts.get(c.slug, 0) + more.get(c.slug, 0)} for c in CATEGORIES],
        "total_resources": await _total(db) + sum(more.values()),
        "news": archive.news(),
    }


async def _total(db: AsyncSession) -> int:
    from sqlalchemy import func

    return (
        await db.execute(select(func.count()).select_from(CatalogueResource).where(CatalogueResource.hidden.is_(False)))
    ).scalar() or 0


@router.get("/categories/{slug}", dependencies=SHARED)
async def get_category(slug: str, db: DB) -> dict[str, Any]:
    cat = BY_SLUG.get(slug)
    if cat is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Category not found")
    counts = await service.category_overview(db)
    return {**cat.to_dict(detail=True), "count": counts.get(slug, 0) + archive.counts().get(slug, 0)}


@router.get("/resources")
async def search_resources(
    request: Request,
    response: Response,
    db: DB,
    q: Annotated[str, Query(max_length=200)] = "",
    category: str | None = None,
    subcategory: str | None = None,
    sort: str = "relevance",
    page: Annotated[int, Query(ge=1, le=1000)] = 1,
    per_page: Annotated[int, Query(ge=1, le=50)] = 24,
    understand: bool = True,
    facets: bool = False,
) -> dict[str, Any]:
    if category and category not in BY_SLUG:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"Unknown category '{category}'")
    filters, ranges = parse_facet_params(list(request.query_params.multi_items()), category)
    result = await service.search(
        db,
        q=q,
        category=category,
        subcategory=subcategory,
        filters=filters,
        ranges=ranges,
        sort=sort,
        page=page,
        per_page=per_page,
        understand=understand,
        with_facets=facets,
    )
    result = await run_in_threadpool(archive.go_on, result, subcategory, sort)
    if not q.strip():
        await _shared(response)
    elif page == 1:
        from app.catalogue import insights

        await insights.log_search(db, q.strip(), category, result["total"])
    return result


@router.get("/live")
async def live_batch(
    request: Request,
    db: DB,
    q: Annotated[str, Query(max_length=200)] = "",
    category: str | None = None,
    subcategory: str | None = None,
    cursor: Annotated[str, Query(max_length=6000)] = "",
    stream: bool = False,
) -> Any:
    """The next batch read from public sources now. New listings are saved; ``cursor`` continues the scroll.
    With ``stream`` the answer comes in lines of JSON, a few listings each, as the sources answer."""
    from app.catalogue import live

    if category and category not in BY_SLUG:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"Unknown category '{category}'")
    filters, ranges = parse_facet_params(list(request.query_params.multi_items()), category)

    async def save(records: list[dict[str, Any]], session: AsyncSession) -> list[dict[str, Any]]:
        items: dict[str, dict[str, Any]] = {}
        for record in records:
            try:
                async with session.begin_nested():
                    r, _ = await service.upsert(session, record)
            except (ValueError, TypeError, IntegrityError):  # a bad record, or another visitor saved it first
                continue
            if not r.hidden and live.fits(r, subcategory, filters, ranges):
                items[r.slug] = service.card(r)
        await session.commit()
        return list(items.values())

    try:
        if stream:
            if cursor:
                live.decode(cursor, live.feeds(category))  # a broken one is refused before the answer begins

            async def answer() -> AsyncIterator[str]:
                async with get_session_factory()() as own:  # the request's own session ends before a stream does
                    async for line in live.lines(category, typed_words(q), cursor, lambda records: save(records, own)):
                        yield line

            return StreamingResponse(answer(), media_type="application/x-ndjson", headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"})
        batch = await live.gather(category, typed_words(q), cursor)
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    records = batch.pop("records")
    return {**batch, "items": await save(records, db)}


@router.get("/interpret")
async def interpret(q: Annotated[str, Query(max_length=200)]) -> dict[str, Any]:
    """How a natural-language request is turned into filters (no database access)."""
    return parse_query(q).to_dict()


@router.get("/suggest")
async def suggest(db: DB, q: Annotated[str, Query(max_length=100)] = "", limit: int = 8) -> dict[str, Any]:
    return {"suggestions": await service.suggest(db, q, limit)}


@router.get("/compare")
async def compare(db: DB, slugs: Annotated[str, Query(max_length=600)]) -> dict[str, Any]:
    """Side-by-side comparison of up to four resources: ``?slugs=a,b,c``."""
    wanted = [s.strip() for s in slugs.split(",") if s.strip()]
    if len(wanted) < 2:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Give at least two slugs")
    return await extras.compare(db, wanted)


@router.get("/hardware-match")
async def hardware_match(
    db: DB,
    device: Literal["cpu", "nvidia-gpu", "amd-gpu", "apple-silicon"],
    ram_gb: Annotated[float, Query(gt=0, le=4096)],
    vram_gb: Annotated[float | None, Query(gt=0, le=4096)] = None,
    task: str | None = None,
) -> dict[str, Any]:
    """Open models that should load on this machine (memory estimates, not benchmarks)."""
    tasks = next(f for f in BY_SLUG["models"].all_facets if f.key == "tasks").options
    if task and task not in tasks:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, f"Unknown task '{task}'")
    return await extras.hardware_match(db, device=device, ram_gb=ram_gb, vram_gb=vram_gb, task=task)


@router.get("/collections")
async def list_collections(db: DB) -> dict[str, Any]:
    return {"collections": await extras.all_collections(db)}


@router.get("/collections/{slug}")
async def get_collection(slug: str, db: DB) -> dict[str, Any]:
    data = await extras.collection(db, slug)
    if data is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Collection not found")
    return data


@router.get("/changes")
async def changes(
    db: DB, category: str | None = None, limit: Annotated[int, Query(ge=1, le=100)] = 50,
) -> dict[str, Any]:
    """Most recently changed listings, newest first (powers the Atom feeds)."""
    if category and category not in BY_SLUG:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"Unknown category '{category}'")
    query = select(CatalogueResource).where(CatalogueResource.hidden.is_(False))
    if category:
        query = query.where(CatalogueResource.categories.contains([category]))
    rows = (await db.execute(query.order_by(CatalogueResource.updated_at.desc()).limit(limit))).scalars().all()
    return {"items": [service.card(r) for r in rows]}


@router.get("/resources/{slug}")
async def get_resource(slug: str, db: DB) -> dict[str, Any]:
    data = await service.get_resource(db, slug) or await run_in_threadpool(archive.detail, slug)
    if data is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Resource not found")
    r = (await db.execute(select(CatalogueResource).where(CatalogueResource.slug == slug))).scalar_one()
    data["works_with"] = await extras.works_with(db, r)
    from app.intel import releases

    data["releases"] = await releases.history(db, r.id, limit=15)
    return data


@router.get("/publishers")
async def list_publishers(db: DB) -> dict[str, Any]:
    from app.catalogue import insights

    return {"publishers": await insights.publishers(db)}


@router.get("/publishers/{slug}")
async def get_publisher(slug: str, db: DB) -> dict[str, Any]:
    from app.catalogue import insights

    data = await insights.publisher(db, slug)
    if data is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Publisher not found")
    return data


@router.get("/highlights")
async def highlights(db: DB) -> dict[str, Any]:
    """Shelves for the homepage: recently added, trending (from real clicks), popular and new."""
    from app.catalogue import insights

    return await insights.highlights(db)


@router.get("/quality")
async def quality(db: DB) -> dict[str, Any]:
    """Catalogue quality, counted from the data: coverage, freshness, verification, search success."""
    from app.catalogue import insights

    return await insights.quality(db)


@router.get("/stack")
async def stack(
    db: DB, goal: str = "rag", open_source: bool = False, self_hosted: bool = False,
) -> dict[str, Any]:
    from app.catalogue import insights

    data = await insights.stack(db, goal, open_source=open_source, self_hosted=self_hosted)
    if data is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"Unknown goal; use one of {', '.join(insights.GOALS)}")
    return {**data, "goals": {k: v[0] for k, v in insights.GOALS.items()}}


@router.get("/graph/{slug}")
async def graph(db: DB, slug: str, depth: Annotated[int, Query(ge=1, le=3)] = 2) -> dict[str, Any]:
    """Resources linked to this one through recorded relations, up to `depth` hops (max 60 nodes)."""
    from app.catalogue import graph as g

    data = await g.neighbourhood(db, slug, depth)
    if data is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "resource not found")
    return data


class ClickIn(BaseModel):
    slug: Annotated[str, Field(max_length=200)]
    q: Annotated[str | None, Field(max_length=200)] = None


@router.post("/events/click", status_code=status.HTTP_204_NO_CONTENT)
async def click(body: ClickIn, db: DB) -> None:
    """A search result was opened (anonymous; feeds click-through and trending)."""
    from app.catalogue import insights

    await insights.log_click(db, body.slug, body.q)


@router.get("/security")
async def security_flagged(db: DB) -> dict[str, Any]:
    from app.catalogue import security

    return {"items": await security.flagged(db)}


@router.get("/security/{slug}")
async def security_report(slug: str, db: DB) -> dict[str, Any]:
    from app.catalogue import security

    r = (await db.execute(select(CatalogueResource).where(CatalogueResource.slug == slug))).scalar_one_or_none()
    if r is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Resource not found")
    return security.report(r)


@router.get("/verification-checks")
async def verification_checks() -> dict[str, Any]:
    return {"checks": [{"key": k, "label": label} for k, label in VERIFICATION_CHECKS]}


@router.get("/sitemap")
async def sitemap(db: DB) -> dict[str, Any]:
    """Every indexable resource with its last change, for the website's sitemap.xml."""
    rows = (
        await db.execute(
            select(CatalogueResource.slug, CatalogueResource.updated_at)
            .where(CatalogueResource.hidden.is_(False))
            .order_by(CatalogueResource.updated_at.desc())
            .limit(45000)
        )
    ).all()
    return {
        "resources": [{"slug": s, "updated_at": u.isoformat() if u else None} for s, u in rows],
        "categories": [c.slug for c in CATEGORIES],
    }


class SubmissionIn(BaseModel):
    kind: Literal["new", "correction", "duplicate", "claim", "collection"]
    resource_slug: Annotated[str | None, Field(max_length=200)] = None
    payload: dict[str, Any] = Field(default_factory=dict)
    note: Annotated[str | None, Field(max_length=2000)] = None


@router.post("/submissions", status_code=status.HTTP_202_ACCEPTED)
async def submit(body: SubmissionIn, db: DB) -> dict[str, Any]:
    """Suggest a resource or report a problem. Nothing is published until a moderator accepts it."""
    if len(str(body.payload)) > 20_000:
        raise HTTPException(status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, "Submission is too large")
    if body.kind == "new":
        try:
            service.prepare({**body.payload, "source": "community"})
        except (ValueError, AttributeError_) as exc:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, str(exc)) from exc
    elif body.kind == "collection":
        title = str(body.payload.get("title") or "").strip()
        slugs = body.payload.get("slugs")
        if not (3 <= len(title) <= 120) or not isinstance(slugs, list) or not 2 <= len(slugs) <= 30:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY,
                                "A collection needs a title (3-120 characters) and 2-30 listing slugs")
        found = set((await db.execute(
            select(CatalogueResource.slug).where(CatalogueResource.slug.in_([str(x) for x in slugs]))
        )).scalars())
        missing = [str(x) for x in slugs if str(x) not in found]
        if missing:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, f"Unknown listings: {', '.join(missing[:10])}")
    elif not body.resource_slug:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "resource_slug is required for this kind")
    if body.resource_slug and body.resource_slug.startswith("free:"):  # an entry of the free API or compute hub
        if body.kind != "correction" or free.detail(body.resource_slug[5:]) is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Entry not found")
    elif body.resource_slug:
        exists = (
            await db.execute(select(CatalogueResource.id).where(CatalogueResource.slug == body.resource_slug))
        ).first()
        if not exists:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Resource not found")
    sub = CatalogueSubmission(kind=body.kind, resource_slug=body.resource_slug, payload=body.payload, note=body.note)
    db.add(sub)
    await db.flush()
    await db.commit()
    return {"id": str(sub.id), "status": "pending", "message": "Thanks. A moderator will review it."}


# --------------------------------------------------------------------------- #
# Moderation (operators holding catalogue:moderate or admin)                  #
# --------------------------------------------------------------------------- #

Moderator = Annotated[dict, Depends(require_scope("catalogue:moderate"))]


async def _resource_or_404(db: AsyncSession, slug: str) -> CatalogueResource:
    r = (await db.execute(select(CatalogueResource).where(CatalogueResource.slug == slug))).scalar_one_or_none()
    if r is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Resource not found")
    return r


@router.get("/moderation/submissions")
async def list_submissions(
    db: DB, _: Moderator, status_: Annotated[str, Query(alias="status")] = "pending",
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
) -> dict[str, Any]:
    rows = (
        await db.execute(
            select(CatalogueSubmission)
            .where(CatalogueSubmission.status == status_)
            .order_by(CatalogueSubmission.created_at.asc())
            .limit(limit)
        )
    ).scalars().all()
    return {
        "submissions": [
            {"id": str(r.id), "kind": r.kind, "resource_slug": r.resource_slug, "payload": r.payload,
             "note": r.note, "status": r.status, "created_at": r.created_at.isoformat()}
            for r in rows
        ]
    }


class ReviewIn(BaseModel):
    decision: Literal["accept", "reject"]


@router.post("/moderation/submissions/{submission_id}")
async def review_submission(submission_id: str, body: ReviewIn, db: DB, _: Moderator) -> dict[str, Any]:
    """Accepting a "new" submission publishes it as community information; other kinds are applied by
    editing the resource, then accepted here to close them."""
    import uuid as _uuid
    from datetime import UTC, datetime

    try:
        sid = _uuid.UUID(submission_id)
    except ValueError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Submission not found") from exc
    sub = await db.get(CatalogueSubmission, sid)
    if sub is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Submission not found")
    if sub.status != "pending":
        raise HTTPException(status.HTTP_409_CONFLICT, f"Submission is already {sub.status}")
    result: dict[str, Any] = {"id": str(sub.id)}
    if body.decision == "accept" and sub.kind == "new":
        record = {**sub.payload, "source": "community", "information_status": "community",
                  "source_id": f"submission:{sub.id}"}
        try:
            resource, action = await service.upsert(db, record)
        except (ValueError, AttributeError_) as exc:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, str(exc)) from exc
        result.update({"resource_slug": resource.slug, "action": action})
    elif body.decision == "accept" and sub.kind == "collection":
        from app.catalogue.identity import slugify
        from app.models.catalogue import CatalogueCollection

        base = slugify(str(sub.payload.get("title", "collection")))[:80] or "collection"
        slug, n = base, 2
        while slug in extras.COLLECTIONS_BY_SLUG or (
            await db.execute(select(CatalogueCollection.id).where(CatalogueCollection.slug == slug))
        ).first():
            slug, n = f"{base}-{n}", n + 1
        db.add(CatalogueCollection(
            slug=slug, title=str(sub.payload["title"])[:120], summary=str(sub.payload.get("summary") or "")[:500],
            resource_slugs=[str(x) for x in sub.payload.get("slugs", [])][:30],
            curator=str(sub.payload.get("curator") or "")[:80] or None,
        ))
        result["collection_slug"] = slug
    sub.status = "accepted" if body.decision == "accept" else "rejected"
    sub.reviewed_at = datetime.now(UTC)
    await db.commit()
    return {**result, "status": sub.status}


class ResourcePatch(BaseModel):
    summary: Annotated[str | None, Field(max_length=500)] = None
    description: Annotated[str | None, Field(max_length=20_000)] = None
    publisher: Annotated[str | None, Field(max_length=200)] = None
    license: Annotated[str | None, Field(max_length=100)] = None
    license_class: Literal["open-source", "open-weight", "source-available", "proprietary", "unknown"] | None = None
    pricing: Literal["free", "freemium", "paid", "usage-based", "unknown"] | None = None
    maintenance_status: Literal["active", "maintained", "unmaintained", "archived", "unknown"] | None = None
    information_status: Literal["official", "extracted", "community", "verified", "unverified"] | None = None
    website_url: Annotated[str | None, Field(max_length=500)] = None
    docs_url: Annotated[str | None, Field(max_length=500)] = None
    tags: Annotated[list[str] | None, Field(max_length=30)] = None
    attributes: dict[str, Any] | None = None
    hidden: bool | None = None


@router.patch("/moderation/resources/{slug}")
async def patch_resource(slug: str, body: ResourcePatch, db: DB, _: Moderator) -> dict[str, Any]:
    from app.catalogue.taxonomy import validate_attributes

    r = await _resource_or_404(db, slug)
    changes = body.model_dump(exclude_unset=True)
    for key in ("website_url", "docs_url"):
        if changes.get(key):
            changes[key] = normalize_url(changes[key])
            if changes[key] is None:
                raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, f"{key} must be an http(s) URL")
    if "attributes" in changes:
        try:
            changes["attributes"] = validate_attributes(list(r.categories), {**(r.attributes or {}),
                                                                            **changes["attributes"]})
        except AttributeError_ as exc:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, str(exc)) from exc
    for key, value in changes.items():
        setattr(r, key, value)
    await db.commit()
    return {"slug": r.slug, "changed": sorted(changes)}


class CheckIn(BaseModel):
    check: str
    passed: bool
    note: Annotated[str, Field(min_length=3, max_length=500)]


@router.post("/moderation/resources/{slug}/verification")
async def record_check(slug: str, body: CheckIn, db: DB, who: Moderator) -> dict[str, Any]:
    """A reviewer records one verification dimension, with a note saying what was checked."""
    from datetime import UTC, datetime

    if body.check not in dict(VERIFICATION_CHECKS):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, f"Unknown check '{body.check}'")
    r = await _resource_or_404(db, slug)
    verification = dict(r.verification or {})
    verification[body.check] = {"passed": body.passed, "checked_at": datetime.now(UTC).isoformat(),
                                "note": body.note, "by": f"reviewer:{who.get('sub', 'unknown')}"}
    r.verification = verification
    await db.commit()
    return {"slug": r.slug, "verification": verification[body.check]}


class RelationIn(BaseModel):
    relation: Annotated[str, Field(pattern=r"^[a-z][a-z_]{1,39}$")]
    to_slug: Annotated[str, Field(max_length=200)]
    evidence_url: Annotated[str | None, Field(max_length=500)] = None


@router.post("/moderation/resources/{slug}/relations", status_code=status.HTTP_201_CREATED)
async def add_relation(slug: str, body: RelationIn, db: DB, _: Moderator) -> dict[str, Any]:
    evidence = normalize_url(body.evidence_url) if body.evidence_url else None
    added = await service.add_relation(db, slug, body.relation, body.to_slug, evidence_url=evidence,
                                       source="moderator")
    if not added:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Both resources must exist and differ")
    await db.commit()
    return {"added": True}


# --------------------------------------------------------------------------- #
# Publishers: claim a listing by proving control of its website or repository #
# --------------------------------------------------------------------------- #


class ClaimIn(BaseModel):
    resource_slug: Annotated[str, Field(max_length=200)]
    contact: Annotated[str | None, Field(max_length=200)] = None


@router.post("/claims", status_code=status.HTTP_201_CREATED)
async def start_claim(body: ClaimIn, db: DB) -> dict[str, Any]:
    from app.catalogue import claims

    r = await _resource_or_404(db, body.resource_slug)
    places = claims.proof_urls(r)
    if not places:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY,
                            "This listing has no https website or GitHub repository to prove control of. "
                            "Send a correction through Suggest a resource instead.")
    sub, code = claims.new_claim(r, body.contact)
    db.add(sub)
    await db.flush()
    await db.commit()
    return {
        "claim_id": str(sub.id),
        "code": code,
        "put_code_in_one_of": places,
        "message": "Publish the code as the content of one of these files, then verify. The code is shown once.",
    }


class VerifyIn(BaseModel):
    code: Annotated[str, Field(min_length=10, max_length=100)]


@router.post("/claims/{claim_id}/verify")
async def verify_claim(claim_id: str, body: VerifyIn, db: DB) -> dict[str, Any]:
    import uuid as _uuid

    from app.catalogue import claims

    try:
        sub = await db.get(CatalogueSubmission, _uuid.UUID(claim_id))
    except ValueError:
        sub = None
    if sub is None or sub.kind != "claim":
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Claim not found")
    if sub.status != "pending":
        raise HTTPException(status.HTTP_409_CONFLICT, f"Claim is already {sub.status}")
    r = await _resource_or_404(db, sub.resource_slug or "")
    result = await claims.verify(r, sub, body.code)
    if result is None:
        raise HTTPException(status.HTTP_400_BAD_REQUEST,
                            "The code was not found at " + " or ".join(claims.proof_urls(r)))
    await db.commit()
    return {"resource_slug": r.slug, **result}


class PublisherPatch(BaseModel):
    summary: Annotated[str | None, Field(max_length=500)] = None
    description: Annotated[str | None, Field(max_length=20_000)] = None
    docs_url: Annotated[str | None, Field(max_length=500)] = None
    install: Annotated[str | None, Field(max_length=500)] = None
    tags: Annotated[list[str] | None, Field(max_length=30)] = None
    attributes: dict[str, Any] | None = None


Publisher = Annotated[dict, Depends(require_scope("catalogue:publish"))]


@router.patch("/publisher/resources/{slug}")
async def publisher_edit(slug: str, body: PublisherPatch, db: DB, who: Publisher) -> dict[str, Any]:
    """A verified publisher edits descriptive fields of their own listing (licence and links stay moderated)."""
    from app.catalogue.taxonomy import validate_attributes

    if who.get("resource_slug") != slug and "admin" not in who.get("scopes", []):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "This publisher token is for another listing")
    r = await _resource_or_404(db, slug)
    changes = body.model_dump(exclude_unset=True)
    if changes.get("docs_url"):
        changes["docs_url"] = normalize_url(changes["docs_url"])
        if changes["docs_url"] is None:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "docs_url must be an http(s) URL")
    if "attributes" in changes:
        try:
            changes["attributes"] = validate_attributes(list(r.categories), {**(r.attributes or {}),
                                                                            **changes["attributes"]})
        except AttributeError_ as exc:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, str(exc)) from exc
    for key, value in changes.items():
        setattr(r, key, value)
    if r.information_status != "verified":
        r.information_status = "official"
    await db.commit()
    return {"slug": r.slug, "changed": sorted(changes), "information_status": r.information_status}
