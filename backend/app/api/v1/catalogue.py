"""Public API of the universal AI resource catalogue (read-only, plus moderated submissions).

Filters use one query parameter per facet value, so filtered searches are plain
shareable URLs::

    /v1/catalogue/resources?category=models&f.tasks=coding&f.hardware=cpu&max.parameters_b=4
"""

from __future__ import annotations

from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.catalogue import service
from app.catalogue.identity import VERIFICATION_CHECKS
from app.catalogue.query import parse_query
from app.catalogue.taxonomy import BY_SLUG, CATEGORIES, AttributeError_
from app.core.dependencies import get_db_session
from app.models.catalogue import CatalogueResource, CatalogueSubmission

router = APIRouter(prefix="/catalogue", tags=["catalogue"])
DB = Annotated[AsyncSession, Depends(get_db_session)]


def parse_facet_params(
    params: list[tuple[str, str]], category: str | None
) -> tuple[dict[str, list[str]], dict[str, tuple[float | None, float | None]]]:
    """Read ``f.<facet>``, ``min.<facet>`` and ``max.<facet>`` parameters, rejecting unknown facets."""
    known = (
        {f.key: f for f in BY_SLUG[category].all_facets}
        if category
        else {f.key: f for c in CATEGORIES for f in c.all_facets}
    )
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


@router.get("/categories")
async def list_categories(db: DB) -> dict[str, Any]:
    counts = await service.category_overview(db)
    return {
        "categories": [{**c.to_dict(), "count": counts.get(c.slug, 0)} for c in CATEGORIES],
        "total_resources": await _total(db),
    }


async def _total(db: AsyncSession) -> int:
    from sqlalchemy import func

    return (
        await db.execute(select(func.count()).select_from(CatalogueResource).where(CatalogueResource.hidden.is_(False)))
    ).scalar() or 0


@router.get("/categories/{slug}")
async def get_category(slug: str, db: DB) -> dict[str, Any]:
    cat = BY_SLUG.get(slug)
    if cat is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Category not found")
    counts = await service.category_overview(db)
    return {**cat.to_dict(detail=True), "count": counts.get(slug, 0)}


@router.get("/resources")
async def search_resources(
    request: Request,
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
    return await service.search(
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


@router.get("/interpret")
async def interpret(q: Annotated[str, Query(max_length=200)]) -> dict[str, Any]:
    """How a natural-language request is turned into filters (no database access)."""
    return parse_query(q).to_dict()


@router.get("/suggest")
async def suggest(db: DB, q: Annotated[str, Query(max_length=100)] = "", limit: int = 8) -> dict[str, Any]:
    return {"suggestions": await service.suggest(db, q, limit)}


@router.get("/resources/{slug}")
async def get_resource(slug: str, db: DB) -> dict[str, Any]:
    data = await service.get_resource(db, slug)
    if data is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Resource not found")
    return data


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
    kind: Literal["new", "correction", "duplicate", "claim"]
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
    elif not body.resource_slug:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "resource_slug is required for this kind")
    if body.resource_slug:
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
