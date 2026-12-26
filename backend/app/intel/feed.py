"""New This Week feed and model release history.

A listing counts as *new* only when its source's own release/creation date
falls in the window. Listings InterAgent Protocol first saw in the window but that
were released earlier are shown separately as *newly listed*, with both dates.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import and_, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.catalogue.service import card as resource_card
from app.models.catalogue import CatalogueResource as R
from app.models.catalogue import CatalogueVersion

WINDOWS = {"today": 1, "week": 7, "month": 30}
VIEWS = ("released", "listed", "updated", "papers", "releases", "community")


def _now() -> datetime:
    return datetime.now(UTC)


def _item(r: R, kind: str, extra: dict[str, Any] | None = None) -> dict[str, Any]:
    out = resource_card(r)
    out.update({"feed_kind": kind, "source": r.source,
                "released_at": r.released_at.isoformat() if r.released_at else None,
                "discovered_at": r.created_at.isoformat() if r.created_at else None})
    if extra:
        out.update(extra)
    return out


async def feed(db: AsyncSession, *, window: str = "week", view: str = "released", category: str | None = None,
               source: str | None = None, publisher: str | None = None, license_class: str | None = None,
               pricing: str | None = None, q: str = "", sort: str = "newest", page: int = 1,
               per_page: int = 30) -> dict[str, Any]:
    days = WINDOWS.get(window, 7)
    since = _now() - timedelta(days=days)
    if view == "papers":
        from app.intel import papers

        out = await papers.search(db, q=q, since_days=days, page=page, per_page=per_page)
        return {**out, "view": view, "window": window, "since": since.isoformat()}
    if view == "releases":
        from app.intel import releases

        out = await releases.recent(db, days=days, category=category, publisher=publisher, page=page,
                                    per_page=per_page)
        return {**out, "view": view, "window": window, "since": since.isoformat()}

    conds = [R.hidden.is_(False)]
    for col, val in ((R.source, source), (R.license_class, license_class), (R.pricing, pricing)):
        if val:
            conds.append(col == val)
    if category:
        conds.append(R.categories.any(category))
    if publisher:
        conds.append(func.lower(R.publisher) == publisher.lower())
    if q.strip():
        conds.append(or_(R.name.ilike(f"%{q.strip()}%"), R.summary.ilike(f"%{q.strip()}%")))

    if view == "updated":
        sub = (select(CatalogueVersion.resource_id, func.max(CatalogueVersion.seen_at).label("seen"),
                      func.count().label("n"))
               .where(CatalogueVersion.seen_at >= since).group_by(CatalogueVersion.resource_id).subquery())
        # Only listings that already existed before the window: the version is an update, not a first sighting.
        base = (select(R, sub.c.seen).join(sub, sub.c.resource_id == R.id)
                .where(and_(*conds), R.created_at < since))
        total = (await db.execute(select(func.count()).select_from(base.subquery()))).scalar_one()
        rows = (await db.execute(base.order_by(sub.c.seen.desc()).offset((page - 1) * per_page)
                                 .limit(per_page))).all()
        items = [_item(r, "updated", {"version_seen_at": seen.isoformat(), "version": r.version}) for r, seen in rows]
    else:
        if view == "listed":
            conds += [R.created_at >= since, or_(R.released_at.is_(None), R.released_at < since)]
            order = R.created_at.desc()
        elif view == "community":
            conds += [R.created_at >= since, R.source == "community"]
            order = R.created_at.desc()
        else:
            conds += [R.released_at >= since]
            order = R.released_at.desc()
        if sort == "popular":
            order = R.popularity.desc()
        where = and_(*conds)
        total = (await db.execute(select(func.count()).select_from(R).where(where))).scalar_one()
        rows = (await db.execute(select(R).where(where).order_by(order).offset((page - 1) * per_page)
                                 .limit(per_page))).scalars().all()
        kind = {"listed": "newly-listed", "community": "community"}.get(view, "new-release")
        items = [_item(r, kind) for r in rows]
    return {"items": items, "total": total, "page": page, "per_page": per_page, "view": view, "window": window,
            "since": since.isoformat()}


async def counts(db: AsyncSession, window: str = "week") -> dict[str, int]:
    since = _now() - timedelta(days=WINDOWS.get(window, 7))
    released = (await db.execute(select(func.count()).select_from(R)
                                 .where(R.hidden.is_(False), R.released_at >= since))).scalar_one()
    listed = (await db.execute(select(func.count()).select_from(R).where(
        R.hidden.is_(False), R.created_at >= since, or_(R.released_at.is_(None), R.released_at < since)))).scalar_one()
    return {"released": int(released), "listed": int(listed)}


# --------------------------------------------------------------------------- #
# Model release history                                                        #
# --------------------------------------------------------------------------- #

RELATION_LABEL = {"finetune": "Fine-tune", "quantized": "Quantized", "adapter": "Adapter", "merge": "Merge"}


async def families(db: AsyncSession, q: str = "", limit: int = 60) -> list[dict[str, Any]]:
    base = R.attributes["base_model"].astext
    stmt = (select(base.label("base"), func.count().label("n"), func.min(R.released_at).label("first"),
                   func.max(R.released_at).label("last"))
            .where(R.hidden.is_(False), R.resource_type == "models", base.isnot(None)))
    if q.strip():
        stmt = stmt.where(base.ilike(f"%{q.strip()}%"))
    rows = (await db.execute(stmt.group_by(base).order_by(func.count().desc()).limit(limit))).all()
    return [{"base_model": r.base, "derivatives": int(r.n),
             "first_derivative_at": r.first.isoformat() if r.first else None,
             "latest_derivative_at": r.last.isoformat() if r.last else None} for r in rows]


async def family(db: AsyncSession, base_model: str) -> dict[str, Any] | None:
    root = (await db.execute(select(R).where(R.hidden.is_(False), R.attributes["hf_id"].astext.ilike(base_model))
                             )).scalars().first()
    kids = (await db.execute(
        select(R).where(R.hidden.is_(False), R.attributes["base_model"].astext.ilike(base_model))
        .order_by(R.released_at.asc().nulls_last()).limit(300))).scalars().all()
    if root is None and not kids:
        return None
    base_org = base_model.split("/")[0].lower()
    events: list[dict[str, Any]] = []
    if root is not None:
        events.append({"date": root.released_at.isoformat() if root.released_at else None, "kind": "first-listed",
                       "label": "Hugging Face repository created", "slug": root.slug, "name": root.name,
                       "official": True, "source": root.source})
        versions = (await db.execute(select(CatalogueVersion).where(CatalogueVersion.resource_id == root.id)
                                     .order_by(CatalogueVersion.seen_at))).scalars().all()
        events += [{"date": v.seen_at.isoformat(), "kind": "version-seen", "label": f"Version {v.version} seen",
                    "slug": root.slug, "name": root.name, "official": True, "source": v.source} for v in versions]
    for k in kids:
        rel = (k.attributes or {}).get("base_relation") or "derivative"
        events.append({"date": k.released_at.isoformat() if k.released_at else None, "kind": rel,
                       "label": RELATION_LABEL.get(rel, "Derivative"), "slug": k.slug, "name": k.name,
                       "publisher": k.publisher, "official": (k.publisher or "").lower() == base_org,
                       "source": k.source})
    events.sort(key=lambda e: e["date"] or "9999")
    return {
        "base_model": base_model,
        "root": resource_card(root) if root is not None else None,
        "events": events,
        "official_count": sum(1 for e in events if e.get("official")),
        "community_count": sum(1 for e in events if not e.get("official")),
        "completeness": ("Incomplete. This timeline only holds what the catalogue's sources reported: the Hugging "
                         "Face repository creation date, versions seen by InterAgent Protocol, and derivatives whose card "
                         "names this base model. Announcements, API availability and deprecations are not tracked "
                         "unless listed here."),
    }


# --------------------------------------------------------------------------- #
# Weekly / monthly ecosystem report                                            #
# --------------------------------------------------------------------------- #

async def report(db: AsyncSession, period: str = "week") -> dict[str, Any]:
    """A digest assembled only from counts and lists the other modules already measure."""
    from app.intel import papers, releases, trends
    from app.models.intel import ResearchPaper, ResourceRelease

    window = "month" if period == "month" else "week"
    days = WINDOWS[window]
    since = _now() - timedelta(days=days)
    by_type = (await db.execute(
        select(R.resource_type, func.count()).where(R.hidden.is_(False), R.released_at >= since)
        .group_by(R.resource_type).order_by(func.count().desc()))).all()
    paper_count = (await db.execute(select(func.count()).select_from(ResearchPaper)
                                    .where(ResearchPaper.published_at >= since))).scalar_one()
    release_count = (await db.execute(select(func.count()).select_from(ResourceRelease).where(
        func.coalesce(ResourceRelease.published_at, ResourceRelease.discovered_at) >= since,
        ResourceRelease.kind == "release"))).scalar_one()
    breaking = await releases.recent(db, days=days, flag="breaking", per_page=10)
    security = await releases.recent(db, days=days, flag="security", per_page=10)
    newest = await feed(db, window=window, view="released", sort="popular", per_page=10)
    top_papers = await papers.search(db, since_days=days, sort="citations", per_page=8)
    return {
        "period": window, "since": since.isoformat(), "until": _now().isoformat(),
        "released_by_type": [{"resource_type": t, "count": int(n)} for t, n in by_type],
        "papers": int(paper_count), "releases": int(release_count),
        "most_popular_new": newest["items"],
        "breaking_releases": breaking["items"], "security_releases": security["items"],
        "papers_most_cited": top_papers["items"],
        "research_topics": (await trends.research_topics(db, days))[:8],
        "release_activity": (await trends.release_activity(db, days))[:8],
        "rising_stars": (await trends.metric_movers(db, "github_stars", days, limit=8)),
    }
