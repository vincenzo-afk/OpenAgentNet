"""Trend detection from measured changes, never lifetime totals.

Every signal is reported on its own (popularity growth, release activity,
research interest, platform engagement) together with the window it was
measured over. A resource needs a baseline snapshot at least as old as the
window, so a listing first seen yesterday cannot "trend" on its lifetime stars.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import and_, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.catalogue import CatalogueResource as R
from app.models.catalogue import CatalogueSearchEvent
from app.models.intel import MetricSnapshot as S
from app.models.intel import ResearchPaper, ResourceRelease

METRICS = {
    "github_stars": "GitHub stars",
    "github_forks": "GitHub forks",
    "hf_downloads": "Hugging Face downloads (last 30 days, as reported)",
    "hf_likes": "Hugging Face likes",
    "npm_downloads": "npm downloads (last month, as reported)",
}
# Minimum absolute change before a percentage means anything.
MIN_DELTA = {"github_stars": 25, "github_forks": 10, "hf_downloads": 1000, "hf_likes": 10, "npm_downloads": 1000}


def _now() -> datetime:
    return datetime.now(UTC)


async def snapshot(db: AsyncSession, resource_id: Any, metric: str, value: Any) -> None:
    """Record today's value of a metric (one row per metric per day; later calls the same day overwrite)."""
    if metric not in METRICS or value is None or resource_id is None:
        return
    try:
        number = int(value)
    except (TypeError, ValueError):
        return
    now = _now()
    stmt = insert(S).values(resource_id=resource_id, metric=metric, value=number, day=now.date().isoformat(),
                            taken_at=now)
    await db.execute(stmt.on_conflict_do_update(constraint="uq_metric_snapshot_day",
                                                set_={"value": number, "taken_at": now}))


async def metric_movers(db: AsyncSession, metric: str, days: int, *, category: str | None = None,
                        limit: int = 20, declining: bool = False) -> list[dict[str, Any]]:
    """Largest relative change of one metric over ``days``, against a baseline at least that old."""
    now = _now()
    start = now - timedelta(days=days)
    latest = (
        select(S.resource_id, S.value.label("now_value"), S.taken_at.label("now_at"))
        .where(S.metric == metric, S.taken_at >= now - timedelta(days=3))
        .distinct(S.resource_id).order_by(S.resource_id, S.taken_at.desc())
    ).subquery()
    base = (
        select(S.resource_id, S.value.label("then_value"), S.taken_at.label("then_at"))
        .where(S.metric == metric, S.taken_at <= start, S.taken_at >= start - timedelta(days=days))
        .distinct(S.resource_id).order_by(S.resource_id, S.taken_at.desc())
    ).subquery()
    delta = latest.c.now_value - base.c.then_value
    growth = delta * 1.0 / func.greatest(base.c.then_value, 1)
    conds = [R.hidden.is_(False)]
    conds.append(delta <= -MIN_DELTA[metric] if declining else delta >= MIN_DELTA[metric])
    if category:
        conds.append(R.categories.any(category))
    q = (
        select(R.slug, R.name, R.resource_type, R.publisher, latest.c.now_value, latest.c.now_at,
               base.c.then_value, base.c.then_at, delta.label("delta"), growth.label("growth"))
        .join(latest, latest.c.resource_id == R.id).join(base, base.c.resource_id == R.id)
        .where(and_(*conds)).order_by(growth.asc() if declining else growth.desc()).limit(limit)
    )
    return [
        {"slug": r.slug, "name": r.name, "resource_type": r.resource_type, "publisher": r.publisher,
         "from": int(r.then_value), "to": int(r.now_value), "change": int(r.delta),
         "change_pct": round(float(r.growth) * 100, 1),
         "measured_from": r.then_at.isoformat(), "measured_to": r.now_at.isoformat()}
        for r in (await db.execute(q)).all()
    ]


async def release_activity(db: AsyncSession, days: int, *, category: str | None = None,
                           limit: int = 20) -> list[dict[str, Any]]:
    """Releases in the window compared with the previous window of the same length."""
    now = _now()
    cur = func.count().filter(ResourceRelease.published_at >= now - timedelta(days=days))
    prev = func.count().filter(and_(ResourceRelease.published_at < now - timedelta(days=days),
                                    ResourceRelease.published_at >= now - timedelta(days=2 * days)))
    conds = [R.hidden.is_(False), ResourceRelease.kind == "release",
             ResourceRelease.published_at >= now - timedelta(days=2 * days)]
    if category:
        conds.append(R.categories.any(category))
    q = (select(R.slug, R.name, R.resource_type, cur.label("cur"), prev.label("prev"))
         .join(ResourceRelease, ResourceRelease.resource_id == R.id).where(and_(*conds))
         .group_by(R.slug, R.name, R.resource_type).having(cur > 0)
         .order_by((cur - prev).desc(), cur.desc()).limit(limit))
    return [{"slug": r.slug, "name": r.name, "resource_type": r.resource_type, "releases": int(r.cur),
             "previous_window": int(r.prev)} for r in (await db.execute(q)).all()]


async def research_topics(db: AsyncSession, days: int) -> list[dict[str, Any]]:
    """Papers per topic in the window versus the previous window (by publication date)."""
    from app.intel.papers import TOPICS

    now = _now()
    topic = func.unnest(ResearchPaper.topics).label("topic")
    sub = select(topic, ResearchPaper.published_at).where(
        ResearchPaper.published_at >= now - timedelta(days=2 * days)).subquery()
    cur = func.count().filter(sub.c.published_at >= now - timedelta(days=days))
    prev = func.count().filter(sub.c.published_at < now - timedelta(days=days))
    rows = (await db.execute(select(sub.c.topic, cur.label("cur"), prev.label("prev")).group_by(sub.c.topic))).all()
    out = [{"topic": r.topic, "name": TOPICS.get(r.topic, (r.topic,))[0], "papers": int(r.cur),
            "previous_window": int(r.prev),
            "change_pct": round((r.cur - r.prev) * 100.0 / r.prev, 1) if r.prev else None} for r in rows]
    return sorted(out, key=lambda x: (x["papers"] - x["previous_window"]), reverse=True)


async def engagement(db: AsyncSession, days: int, limit: int = 15) -> list[dict[str, Any]]:
    """Listings opened from InterAgent Protocol search results (anonymous click events)."""
    now = _now()
    cur = func.count().filter(CatalogueSearchEvent.created_at >= now - timedelta(days=days))
    prev = func.count().filter(CatalogueSearchEvent.created_at < now - timedelta(days=days))
    q = (select(CatalogueSearchEvent.slug, R.name, R.resource_type, cur.label("cur"), prev.label("prev"))
         .join(R, R.slug == CatalogueSearchEvent.slug)
         .where(CatalogueSearchEvent.kind == "click", CatalogueSearchEvent.created_at >= now - timedelta(days=2 * days))
         .group_by(CatalogueSearchEvent.slug, R.name, R.resource_type).having(cur > 0)
         .order_by(cur.desc()).limit(limit))
    return [{"slug": r.slug, "name": r.name, "resource_type": r.resource_type, "clicks": int(r.cur),
             "previous_window": int(r.prev)} for r in (await db.execute(q)).all()]


async def losing_activity(db: AsyncSession, limit: int = 20) -> list[dict[str, Any]]:
    """Listings whose own source now reports them archived, or with no push in over a year."""
    q = (select(R.slug, R.name, R.resource_type, R.maintenance_status, R.last_checked_at)
         .where(R.hidden.is_(False), R.maintenance_status.in_(["archived", "unmaintained"]))
         .order_by(R.popularity.desc()).limit(limit))
    return [{"slug": r.slug, "name": r.name, "resource_type": r.resource_type, "status": r.maintenance_status,
             "checked_at": r.last_checked_at.isoformat() if r.last_checked_at else None}
            for r in (await db.execute(q)).all()]


async def emerging_families(db: AsyncSession, days: int, limit: int = 10) -> list[dict[str, Any]]:
    """Base models with the most new derivative models (fine-tunes, quantizations) first seen in the window."""
    base_model = R.attributes["base_model"].astext
    q = (select(base_model.label("base"), func.count().label("n"))
         .where(R.hidden.is_(False), base_model.isnot(None), R.released_at >= _now() - timedelta(days=days))
         .group_by(base_model).order_by(func.count().desc()).limit(limit))
    return [{"base_model": r.base, "new_derivatives": int(r.n)} for r in (await db.execute(q)).all()]


async def hub_trending(db: AsyncSession, *, category: str | None = None, limit: int = 20) -> list[dict[str, Any]]:
    """Models and datasets by Hugging Face's own trending score, only where it was read in the last two days."""
    score = R.attributes["trending_score"].as_integer()
    conds = [R.hidden.is_(False), R.attributes["trending_on"].astext >= (_now() - timedelta(days=2)).date().isoformat()]
    if category:
        conds.append(R.categories.any(category))
    rows = (await db.execute(select(R).where(and_(*conds)).order_by(score.desc()).limit(limit))).scalars().all()
    return [hub_row(r) for r in rows]


def hub_row(r: R) -> dict[str, Any]:
    a = r.attributes or {}
    return {"slug": r.slug, "name": r.name, "resource_type": r.resource_type, "publisher": r.publisher,
            "score": a.get("trending_score"), "read_on": a.get("trending_on"), "likes": a.get("likes"),
            "released_at": r.released_at.isoformat() if r.released_at else None}


def breakout_row(r: R, now: datetime) -> dict[str, Any]:
    stars = int((r.attributes or {}).get("github_stars") or 0)
    age = max(1, (now - r.released_at).days)
    return {"slug": r.slug, "name": r.name, "resource_type": r.resource_type, "publisher": r.publisher,
            "summary": r.summary, "stars": stars, "age_days": age, "stars_per_day": round(stars / age, 1),
            "created_at": r.released_at.isoformat()}


async def breakout_repositories(db: AsyncSession, *, days: int = 30, category: str | None = None,
                                limit: int = 20) -> list[dict[str, Any]]:
    """Repositories created in the window, by stars gained per day since creation (they started from zero)."""
    now = _now()
    conds = [R.hidden.is_(False), R.source == "github", R.released_at >= now - timedelta(days=days)]
    if category:
        conds.append(R.categories.any(category))
    rows = (await db.execute(select(R).where(and_(*conds)).limit(1000))).scalars().all()
    return sorted((breakout_row(r, now) for r in rows), key=lambda x: -x["stars_per_day"])[:limit]


async def overview(db: AsyncSession, *, days: int = 7, category: str | None = None) -> dict[str, Any]:
    coverage = (await db.execute(
        select(S.metric, func.count(func.distinct(S.resource_id)), func.min(S.taken_at)).group_by(S.metric)
    )).all()
    movers = {m: await metric_movers(db, m, days, category=category, limit=10) for m in METRICS}
    falling = {m: await metric_movers(db, m, days, category=category, limit=5, declining=True)
               for m in ("hf_downloads", "npm_downloads")}
    return {
        "window_days": days,
        "generated_at": _now().isoformat(),
        "metrics": METRICS,
        "coverage": [{"metric": m, "resources": int(n), "since": first.isoformat() if first else None}
                     for m, n, first in coverage],
        "rising": {k: v for k, v in movers.items() if v},
        "falling": {k: v for k, v in falling.items() if v},
        "hub_trending": await hub_trending(db, category=category),
        "breakout_repositories": await breakout_repositories(db, category=category),
        "release_activity": await release_activity(db, days, category=category),
        "research_topics": await research_topics(db, max(days, 7)),
        "platform_engagement": await engagement(db, days),
        "losing_activity": await losing_activity(db),
        "emerging_model_families": await emerging_families(db, max(days, 30)),
    }


async def history(db: AsyncSession, slug: str, days: int = 180) -> dict[str, list[dict[str, Any]]]:
    rows = (await db.execute(
        select(S.metric, S.day, S.value).join(R, R.id == S.resource_id)
        .where(R.slug == slug, S.taken_at >= _now() - timedelta(days=days)).order_by(S.day)
    )).all()
    out: dict[str, list[dict[str, Any]]] = {}
    for metric, day, value in rows:
        out.setdefault(metric, []).append({"day": day, "value": int(value)})
    return out

