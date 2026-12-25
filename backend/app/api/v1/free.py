"""The Free API Hub and the Free Compute Hub. Read-only, no database: used by the full API and the local one alike."""

from __future__ import annotations

from typing import Annotated, Any, Literal

from fastapi import APIRouter, HTTPException, Query

from app.intel import free

router = APIRouter(prefix="/intel/free", tags=["free hubs"])
Word = Annotated[str | None, Query(max_length=80)]


@router.get("")
async def all_slugs() -> dict[str, Any]:
    """Every entry's address, for the website's sitemap."""
    return {"items": free.slugs()}


@router.get("/entry/{slug}")
async def one(slug: str) -> dict[str, Any]:
    entry = free.detail(slug)
    if entry is None:
        raise HTTPException(404, "Entry not found")
    return entry


@router.get("/search")
async def search(q: Annotated[str, Query(max_length=200)] = "") -> dict[str, Any]:
    """The best hub entries for a site-wide search, from both hubs."""
    return free.search(q)


@router.get("/{hub}")
async def hub_page(
    hub: Literal["api", "compute"],
    q: Annotated[str, Query(max_length=100)] = "",
    want: Annotated[str | None, Query(max_length=20, description="One of the questions the answer lists")] = None,
    type: Word = None, access: Word = None, hardware: Word = None, gpu: Word = None, framework: Word = None,
    modality: Word = None, audience: Word = None, country: Word = None,
    card: Literal["needed", "not-needed", "unknown"] | None = None, status: Word = None,
    sort: Literal["fit", "checked", "name", "type"] = "fit",
    page: Annotated[int, Query(ge=1, le=200)] = 1,
    per_page: Annotated[int, Query(ge=1, le=100)] = 24,
) -> dict[str, Any]:
    """Free AI APIs or free compute, with filters. Unknown details are null."""
    return free.listing(hub, q=q, want=want, sort=sort, page=page, per_page=per_page, type=type, access=access, hardware=hardware,
                        gpu=gpu, framework=framework, modality=modality, audience=audience, country=country, card=card, status=status)
