"""The Model Arena: published benchmark results with their sources. Read-only; nothing here runs a model."""

from __future__ import annotations

from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.arena import registry as reg
from app.arena.board import Board
from app.arena.store import SqlBoards
from app.core.dependencies import get_db_session

router = APIRouter(prefix="/arena", tags=["model arena"])
_boards = SqlBoards()


async def get_board(db: Annotated[AsyncSession, Depends(get_db_session, scope="function")]) -> Board:
    return await _boards.get(db)


Arena = Annotated[Board, Depends(get_board)]
Page = Annotated[int, Query(ge=1, le=2000)]
Size = Annotated[int, Query(ge=1, le=100)]
Slug = Annotated[str, Query(max_length=200)]
Q = Annotated[str, Query(max_length=100)]


async def _filters(
    q: Q = "", maker: Annotated[str, Query(max_length=80)] = "", access: Literal["", "open", "closed"] = "",
    max_price: Annotated[float | None, Query(ge=0, description="US$ per million output tokens")] = None,
    since: Annotated[str, Query(pattern=r"^(\d{4}(-\d\d(-\d\d)?)?)?$", description="Released on or after")] = "",
    max_params: Annotated[float | None, Query(ge=0, description="Billion parameters")] = None,
    max_vram: Annotated[float | None, Query(ge=0, description="GB of graphics memory, by our estimate for the smallest published version")] = None,
    min_context: Annotated[float | None, Query(ge=0, description="Tokens")] = None,
    terms: Annotated[Literal["", "free", "limits"], Query(description="free: a licence that allows any use")] = "",
    takes: Annotated[Literal["", "image", "audio", "video", "tools"], Query(description="Works with pictures, sound or video, or can call tools")] = "",
) -> dict[str, Any]:
    """Filters on models. A model whose detail is unknown is left out when that detail is asked for."""
    given = {"q": q, "maker": maker, "access": access, "max_price": max_price, "since": since, "max_params": max_params,
             "max_vram": max_vram, "min_context": min_context, "terms": terms, "takes": takes}
    return {k: v for k, v in given.items() if v not in ("", None)}


Filters = Annotated[dict[str, Any], Depends(_filters)]


def _found(answer: Any, what: str) -> Any:
    if answer is None:
        raise HTTPException(404, f"{what} not found")
    return answer


@router.get("")
async def overview(board: Arena) -> dict[str, Any]:
    """Categories with their leaders, how much there is, and where it comes from."""
    return board.overview()


@router.get("/slugs")
async def slugs(board: Arena) -> dict[str, Any]:
    return board.slugs()


@router.get("/lookup")
async def lookup(board: Arena, hf: Slug = "", name: Slug = "") -> dict[str, Any]:
    """The arena's page for a model of the catalogue, or null."""
    return {"slug": board.lookup(hf, name) if hf or name else None}


@router.get("/categories/{category}")
async def ranking(board: Arena, filters: Filters, category: str, value: bool = False, page: Page = 1, per_page: Size = 50) -> dict[str, Any]:
    """The ranking of one category, how it is made, and every benchmark of that category."""
    if category not in reg.CATEGORIES:
        raise HTTPException(404, "Category not found")
    return board.ranking(category, page=page, per_page=per_page, value=value, **filters)


@router.get("/benchmarks")
async def benchmarks(board: Arena, q: Q = "", category: Slug = "", tier: Literal["", "independent", "collected", "community", "official", "estimated"] = "",
                     sort: Literal["models", "name", "new"] = "models", page: Page = 1, per_page: Size = 60) -> dict[str, Any]:
    return board.benchmarks(q=q, category=category, tier=tier, sort=sort, page=page, per_page=per_page)


@router.get("/benchmarks/{slug}")
async def benchmark(board: Arena, filters: Filters, slug: str, track: Slug = "", every: bool = False, page: Page = 1, per_page: Size = 50) -> dict[str, Any]:
    """One benchmark: its facts, who measured it, and the results of one of them. ``every`` lists all runs, not only each model's best."""
    return _found(board.benchmark(slug, track=track, every=every, page=page, per_page=per_page, **filters), "Benchmark")


@router.get("/models")
async def models(board: Arena, filters: Filters, category: Slug = "", sort: Literal["results", "new", "name", "price", "size"] = "results",
                 page: Page = 1, per_page: Size = 50) -> dict[str, Any]:
    return board.model_list(category=category, sort=sort, page=page, per_page=per_page, **filters)


@router.get("/models/{slug}")
async def model(board: Arena, slug: str) -> dict[str, Any]:
    """One model: what is known, its place in every test, speeds, and results that were replaced."""
    return _found(board.model(slug), "Model")


@router.get("/compare")
async def compare(board: Arena, ids: Annotated[str, Query(max_length=1200, description="Up to six models, separated by commas")]) -> dict[str, Any]:
    """Models side by side. Each row is one test by one source, so its scores can be compared."""
    keys = [k for k in ids.split(",") if k]
    if len(keys) > 6:
        raise HTTPException(422, "Up to six models can be compared")
    return board.compare(keys)


@router.get("/costs/{track}")
async def costs(board: Arena, track: str) -> dict[str, Any]:
    """Score against cost for one test, and which models nobody beats on both."""
    return _found(board.costs(track), "Test")


@router.get("/progress")
async def progress(board: Arena) -> dict[str, Any]:
    """The best published score of every benchmark over time, by the day the model came out."""
    return {"items": board.progress()}


@router.get("/speed")
async def speed(board: Arena, unit: Literal["tokens/s", "images/s"] = "tokens/s", hardware: Slug = "", precision: Slug = "", q: Q = "",
                page: Page = 1, per_page: Size = 50) -> dict[str, Any]:
    """Measured speed on one piece of hardware at a time."""
    return board.speed(unit=unit, hardware=hardware, precision=precision, q=q, page=page, per_page=per_page)
