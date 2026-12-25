"""Publishers, quality metrics, homepage highlights, stack recommendations and search events.

Every number here is counted from the catalogue itself; nothing is estimated or invented.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import and_, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.catalogue.identity import VERIFICATION_CHECKS, publisher_slug
from app.catalogue.service import card, facet_condition
from app.catalogue.taxonomy import BY_SLUG
from app.models.catalogue import (
    CatalogueResource,
    CatalogueSearchEvent,
    CatalogueSourceRecord,
    CatalogueSubmission,
    CatalogueVersion,
)

R = CatalogueResource
VISIBLE = R.hidden.is_(False)


def _now() -> datetime:
    return datetime.now(UTC)


# ---------------------------------------------------------------- publishers


async def _publisher_names(db: AsyncSession) -> dict[str, list[tuple[str, int]]]:
    rows = (
        await db.execute(
            select(R.publisher, func.count()).where(VISIBLE, R.publisher.is_not(None)).group_by(R.publisher)
        )
    ).all()
    out: dict[str, list[tuple[str, int]]] = {}
    for name, n in rows:
        key = publisher_slug(name)
        if key:
            out.setdefault(key, []).append((name, int(n)))
    return out


async def publishers(db: AsyncSession, limit: int = 500) -> list[dict[str, Any]]:
    grouped = await _publisher_names(db)
    items = [
        {"slug": key, "name": max(names, key=lambda x: x[1])[0], "count": sum(n for _, n in names)}
        for key, names in grouped.items()
    ]
    return sorted(items, key=lambda p: (-p["count"], p["name"].lower()))[:limit]


async def publisher(db: AsyncSession, slug: str) -> dict[str, Any] | None:
    names = (await _publisher_names(db)).get(slug)
    if not names:
        return None
    rows = (
        await db.execute(
            select(R).where(VISIBLE, R.publisher.in_([n for n, _ in names])).order_by(R.popularity.desc()).limit(200)
        )
    ).scalars().all()
    claimed = [r.slug for r in rows if ((r.verification or {}).get("publisher_checked") or {}).get("passed")]
    updated = max((r.updated_at for r in rows if r.updated_at), default=None)
    return {
        "slug": slug,
        "name": max(names, key=lambda x: x[1])[0],
        "count": len(rows),
        "verified_listings": claimed,
        "categories": sorted({c for r in rows for c in (r.categories or [])}),
        "last_updated": updated.isoformat() if updated else None,
        "items": [card(r) for r in rows],
    }


# ------------------------------------------------------------- highlights

HOME_SHELVES = (
    ("popular_models", "Popular models", "models", "popular"),
    ("popular_agents", "Popular agents", "agents", "popular"),
    ("new_mcp_servers", "New MCP servers", "mcp-servers", "newest"),
    ("developer_tools", "Featured developer tools", "coding-agents", "popular"),
)


async def highlights(db: AsyncSession, per_shelf: int = 6) -> dict[str, Any]:
    async def shelf(category: str | None, order) -> list[dict[str, Any]]:
        q = select(R).where(VISIBLE)
        if category:
            q = q.where(R.categories.contains([category]))
        return [card(r) for r in (await db.execute(q.order_by(*order).limit(per_shelf))).scalars().all()]

    shelves = [{"key": "recently_added", "title": "Recently added", "items": await shelf(None, [R.created_at.desc()])}]
    week = _now() - timedelta(days=7)
    clicked = (
        await db.execute(
            select(CatalogueSearchEvent.slug, func.count().label("n"))
            .where(CatalogueSearchEvent.kind == "click", CatalogueSearchEvent.created_at >= week)
            .group_by(CatalogueSearchEvent.slug)
            .order_by(func.count().desc())
            .limit(per_shelf)
        )
    ).all()
    if clicked:
        found = {
            r.slug: r
            for r in (await db.execute(select(R).where(VISIBLE, R.slug.in_([s for s, _ in clicked])))).scalars().all()
        }
        trending = [card(found[s]) for s, _ in clicked if s in found]
        if trending:
            shelves.append({"key": "trending", "title": "Trending this week",
                            "note": "Most opened from search in the last 7 days", "items": trending})
    for key, title, category, sort in HOME_SHELVES:
        order = [R.popularity.desc(), R.name] if sort == "popular" else [R.created_at.desc()]
        items = await shelf(category, order)
        if items:
            shelves.append({"key": key, "title": title, "category": category, "items": items})
    return {"shelves": shelves}


# ---------------------------------------------------------------- quality


def _pct(part: int, whole: int) -> float | None:
    return round(100 * part / whole, 1) if whole else None


async def quality(db: AsyncSession) -> dict[str, Any]:
    total = (await db.execute(select(func.count()).select_from(R).where(VISIBLE))).scalar() or 0
    month = _now() - timedelta(days=30)

    async def count(*conds) -> int:
        return (await db.execute(select(func.count()).select_from(R).where(VISIBLE, *conds))).scalar() or 0

    attributed = await count(or_(R.source_url.is_not(None), R.website_url.is_not(None), R.repo_url.is_not(None)))
    licensed = await count(R.license_class != "unknown")
    fresh = await count(R.last_checked_at >= month)
    core = [R.summary, R.publisher, R.license, R.version, R.docs_url]
    filled = sum([await count(c.is_not(None), c != "") for c in core])
    filled += await count(or_(R.website_url.is_not(None), R.repo_url.is_not(None)))
    multi_source = (
        await db.execute(
            select(func.count()).select_from(
                select(CatalogueSourceRecord.resource_id)
                .group_by(CatalogueSourceRecord.resource_id)
                .having(func.count(func.distinct(CatalogueSourceRecord.source)) > 1)
                .subquery()
            )
        )
    ).scalar() or 0
    same_name = (
        await db.execute(
            select(func.count()).select_from(
                select(func.lower(R.name)).where(VISIBLE).group_by(func.lower(R.name)).having(func.count() > 1).subquery()
            )
        )
    ).scalar() or 0

    checks = []
    for key, label in VERIFICATION_CHECKS:
        entry = R.verification[key]
        checked = await count(entry.is_not(None))
        passed = await count(entry["passed"].astext == "true")
        checks.append({"key": key, "label": label, "checked": checked, "passed": passed})
    links_checked = next(c for c in checks if c["key"] == "source_checked")

    searches = (
        await db.execute(
            select(func.count(), func.count().filter(CatalogueSearchEvent.total > 0)).where(
                CatalogueSearchEvent.kind == "search", CatalogueSearchEvent.created_at >= month
            )
        )
    ).one()
    clicks = (
        await db.execute(
            select(func.count()).where(CatalogueSearchEvent.kind == "click", CatalogueSearchEvent.created_at >= month)
        )
    ).scalar() or 0
    submissions = dict(
        (await db.execute(select(CatalogueSubmission.status, func.count()).group_by(CatalogueSubmission.status))).all()
    )
    versions_30d = (
        await db.execute(select(func.count()).where(CatalogueVersion.seen_at >= month))
    ).scalar() or 0
    by_source = dict(
        (await db.execute(select(R.source, func.count()).where(VISIBLE).group_by(R.source))).all()
    )
    return {
        "generated_at": _now().isoformat(),
        "resources": total,
        "by_source": by_source,
        "source_attribution_pct": _pct(attributed, total),
        "license_identified_pct": _pct(licensed, total),
        "metadata_completeness_pct": _pct(filled, total * (len(core) + 1)),
        "checked_last_30_days_pct": _pct(fresh, total),
        "links": {"checked": links_checked["checked"], "working": links_checked["passed"],
                  "working_pct": _pct(links_checked["passed"], links_checked["checked"])},
        "duplicates": {"merged_from_several_sources": multi_source, "names_listed_more_than_once": same_name},
        "verification": checks,
        "search_last_30_days": {
            "searches": searches[0],
            "success_pct": _pct(searches[1], searches[0]),
            "click_through_pct": _pct(clicks, searches[0]),
        },
        "submissions": {k: int(v) for k, v in submissions.items()},
        "version_updates_last_30_days": versions_30d,
    }


async def log_search(db: AsyncSession, q: str, category: str | None, total: int) -> None:
    db.add(CatalogueSearchEvent(kind="search", query=q[:200], category=category, total=total))
    await db.commit()


async def log_click(db: AsyncSession, slug: str, q: str | None) -> bool:
    if not (await db.execute(select(R.id).where(R.slug == slug, VISIBLE))).first():
        return False
    db.add(CatalogueSearchEvent(kind="click", slug=slug, query=(q or "")[:200] or None))
    await db.commit()
    return True


# ------------------------------------------------------------ stack builder


@dataclass(frozen=True)
class Layer:
    key: str
    label: str
    category: str
    why: str
    filters: tuple[tuple[str, str], ...] = ()


GOALS: dict[str, tuple[str, tuple[Layer, ...]]] = {
    "local-chat": ("Private AI chat on your own machine", (
        Layer("runtime", "Runtime", "local-inference", "Runs the model on your hardware."),
        Layer("model", "Model", "models", "An open model sized for local use.", (("tasks", "chat"),)),
        Layer("ui", "Interface", "ui", "A chat front end."),
    )),
    "rag": ("Answer questions from your documents (RAG)", (
        Layer("parse", "Document parsing", "tools", "Turns PDFs and office files into text.", (("functions", "pdf"),)),
        Layer("embed", "Embedding model", "models", "Turns text into vectors.", (("tasks", "embedding"),)),
        Layer("store", "Vector database", "vector-databases", "Stores and searches the vectors."),
        Layer("framework", "RAG framework", "rag", "Retrieval, prompting and answer assembly."),
        Layer("eval", "Evaluation", "evaluation", "Checks answers before users see them."),
    )),
    "coding": ("An AI coding setup", (
        Layer("agent", "Coding agent", "coding-agents", "Edits code and runs commands."),
        Layer("model", "Coding model", "models", "Open model for code, if you want to run one.", (("tasks", "coding"),)),
        Layer("tools", "Tools via MCP", "mcp-servers", "Gives the agent access to your repo, docs and services."),
    )),
    "agent-app": ("Build and ship an agent", (
        Layer("framework", "Agent framework", "frameworks", "Tool calling, memory and control flow."),
        Layer("tools", "Tools via MCP", "mcp-servers", "Capabilities the agent can call."),
        Layer("memory", "Memory", "memory", "What the agent remembers between sessions."),
        Layer("observe", "Observability", "observability", "Traces, costs and failures in production."),
        Layer("guard", "Guardrails", "security", "Testing and filtering for unsafe behaviour."),
    )),
    "voice": ("A voice agent", (
        Layer("stt", "Speech to text", "models", "Transcribes the caller.", (("tasks", "stt"),)),
        Layer("pipeline", "Voice pipeline", "voice", "Real-time audio, turn-taking and calls."),
        Layer("framework", "Agent framework", "frameworks", "Decides what to say and do."),
    )),
    "automation": ("Automate work without code", (
        Layer("builder", "Workflow builder", "low-code", "Visual flows with AI steps."),
        Layer("templates", "Templates", "workflows", "Ready-made flows to start from."),
        Layer("connect", "Integrations", "integrations", "Connects to the apps you already use."),
    )),
}


async def stack(
    db: AsyncSession, goal: str, *, open_source: bool = False, self_hosted: bool = False, per_layer: int = 3
) -> dict[str, Any] | None:
    spec = GOALS.get(goal)
    if spec is None:
        return None
    title, layers = spec
    out = []
    for layer in layers:
        conds = [VISIBLE, R.categories.contains([layer.category])]
        for key, value in layer.filters:
            conds.append(facet_condition(key, [value]))
        if open_source:
            conds.append(R.license_class.in_(["open-source", "open-weight"] if layer.category == "models"
                                              else ["open-source"]))
        cat = BY_SLUG[layer.category]
        if self_hosted:
            if cat.facet("deployment"):
                conds.append(or_(facet_condition("deployment", ["self-hosted"]), facet_condition("deployment", ["local"])))
            elif layer.category == "models":
                conds.append(facet_condition("availability", ["open-weight"]))
            else:
                conds.append(R.license_class != "proprietary")
        rows = (
            await db.execute(select(R).where(and_(*conds)).order_by(R.popularity.desc(), R.name).limit(per_layer))
        ).scalars().all()
        out.append({"key": layer.key, "label": layer.label, "category": layer.category, "why": layer.why,
                    "items": [card(r) for r in rows]})
    return {"goal": goal, "title": title, "open_source": open_source, "self_hosted": self_hosted, "layers": out}
