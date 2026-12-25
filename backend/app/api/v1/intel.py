"""Public API for papers, the new-this-week feed, releases, trends, prompts, hackathons and model history."""

from __future__ import annotations

import hashlib
import os
import secrets
from datetime import datetime
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Response, status
from pydantic import BaseModel, Field, HttpUrl, field_validator
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.dependencies import get_db_session, require_scope
from app.catalogue.connectors import SourceUnavailable
from app.intel import conferences, feed, hackathons, papers, prompts, releases, trends
from app.models.intel import Hackathon, Prompt, ResearchPaper

router = APIRouter(prefix="/intel", tags=["intel"])
DB = Annotated[AsyncSession, Depends(get_db_session, scope="function")]
Moderator = Annotated[dict, Depends(require_scope("catalogue:moderate"))]
Page = Annotated[int, Query(ge=1, le=200)]


def _404(what: str) -> HTTPException:
    return HTTPException(status.HTTP_404_NOT_FOUND, f"{what} not found")


def _found(value: Any, what: str) -> Any:
    if value is None:
        raise _404(what)
    return value


# ---------------------------------------------------------------- research --
@router.get("/papers")
async def list_papers(
    db: DB, q: Annotated[str, Query(max_length=200)] = "", topic: str | None = None,
    author: Annotated[str | None, Query(max_length=100)] = None, has_code: bool | None = None,
    paper_type: Literal["preprint", "journal"] | None = None, since_days: Annotated[int | None, Query(ge=1, le=3650)] = None,
    min_citations: Annotated[int | None, Query(ge=0)] = None,
    institution: Annotated[str | None, Query(max_length=100)] = None,
    venue: Annotated[str | None, Query(max_length=100)] = None, new_code: bool = False,
    sort: Literal["newest", "citations", "relevance"] = "newest", page: Page = 1,
) -> dict[str, Any]:
    if topic and topic not in papers.TOPICS:
        raise HTTPException(400, "unknown topic")
    return await papers.search(db, q=q, topic=topic, author=author, has_code=has_code, paper_type=paper_type,
                               since_days=since_days, min_citations=min_citations, institution=institution,
                               venue=venue, new_code=new_code, sort=sort, page=page)


@router.get("/papers/live")
async def older_papers(db: DB, q: Annotated[str, Query(max_length=200)] = "", topic: str | None = None,
                       cursor: Annotated[str, Query(max_length=40)] = "") -> dict[str, Any]:
    """Papers submitted before ``cursor`` (a time), read from arXiv now and saved."""
    if topic and topic not in papers.TOPICS:
        raise HTTPException(400, "unknown topic")
    found, nxt = await _arxiv(q, topic, cursor)
    await papers.upsert_papers(db, found)
    rows = (await db.execute(select(ResearchPaper).where(ResearchPaper.arxiv_id.in_([p["arxiv_id"] for p in found]))
                             .order_by(ResearchPaper.published_at.desc()))).scalars().all()
    return {"items": [papers.card(p) for p in rows], "cursor": nxt, "sources": ["arXiv"], "retry_after": 0}


async def _arxiv(q: str, topic: str | None, cursor: str) -> tuple[list[dict[str, Any]], str | None]:
    try:
        return await papers.older(q, topic, cursor or None)
    except SourceUnavailable as exc:
        raise HTTPException(503, str(exc), headers={"Retry-After": "30"}) from exc


@router.get("/news/live")
async def community_news(q: Annotated[str, Query(max_length=200)] = "",
                         cursor: Annotated[str, Query(max_length=2000)] = "") -> dict[str, Any]:
    """AI stories from Hacker News and DEV, as far back as they go. Nothing is stored."""
    from app.catalogue import live

    try:
        return await live.news(q, cursor)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc


@router.get("/conferences")
async def list_conferences(view: Literal["open", "upcoming", "past"] = "open",
                           q: Annotated[str, Query(max_length=100)] = "",
                           page: Annotated[int, Query(ge=1, le=200)] = 1) -> dict[str, Any]:
    """AI conferences with submission deadlines, from two open lists."""
    try:
        return await conferences.listing(view, q, page)
    except SourceUnavailable as exc:
        raise HTTPException(503, "The conference list cannot be reached right now") from exc


@router.get("/papers/{slug}")
async def get_paper(slug: str, db: DB) -> dict[str, Any]:
    return _found(await papers.get(db, slug), "paper")


# ------------------------------------------------------------------- feed --
@router.get("/new")
async def new_this_week(
    db: DB, window: Literal["today", "week", "month"] = "week",
    view: Literal["released", "listed", "updated", "papers", "releases", "community"] = "released",
    category: str | None = None, source: str | None = None, publisher: str | None = None,
    license_class: str | None = None, pricing: str | None = None, q: Annotated[str, Query(max_length=200)] = "",
    sort: Literal["newest", "popular"] = "newest", page: Page = 1,
) -> dict[str, Any]:
    out = await feed.feed(db, window=window, view=view, category=category, source=source, publisher=publisher,
                          license_class=license_class, pricing=pricing, q=q, sort=sort, page=page)
    out["counts"] = await feed.counts(db, window)
    return out


@router.get("/report")
async def ecosystem_report(db: DB, period: Literal["week", "month"] = "week") -> dict[str, Any]:
    return await feed.report(db, period)


# --------------------------------------------------------------- releases --
@router.get("/releases")
async def list_releases(
    db: DB, days: Annotated[int, Query(ge=1, le=365)] = 30, category: str | None = None,
    flag: Literal["breaking", "security", "deprecation", "migration"] | None = None,
    prereleases: bool = False, publisher: str | None = None,
    slugs: Annotated[str | None, Query(max_length=4000)] = None, latest: bool = False, page: Page = 1,
) -> dict[str, Any]:
    return await releases.recent(db, days=days, category=category, flag=flag, include_prereleases=prereleases,
                                 publisher=publisher, slugs=slugs.split(",") if slugs else None, latest=latest, page=page)


@router.get("/releases/compare")
async def compare_releases(a: str, b: str, db: DB) -> dict[str, Any]:
    try:
        out = await releases.compare(db, a, b)
    except ValueError:
        out = None
    if out is None:
        raise HTTPException(400, "pick two releases of the same resource")
    return out


@router.get("/releases/{release_id}")
async def get_release(release_id: str, db: DB) -> dict[str, Any]:
    try:
        out = await releases.get(db, release_id)
    except ValueError:
        out = None
    return _found(out, "release")


# ----------------------------------------------------------------- trends --
@router.get("/trends")
async def get_trends(db: DB, days: Annotated[int, Query(ge=1, le=90)] = 7,
                     category: str | None = None) -> dict[str, Any]:
    return await trends.overview(db, days=days, category=category)


@router.get("/trends/resource/{slug}")
async def resource_trend(slug: str, db: DB, days: Annotated[int, Query(ge=7, le=365)] = 180) -> dict[str, Any]:
    return {"slug": slug, "metrics": trends.METRICS, "series": await trends.history(db, slug, days)}


# ---------------------------------------------------------- model history --
@router.get("/model-history")
async def model_families(db: DB, q: Annotated[str, Query(max_length=100)] = "") -> dict[str, Any]:
    return {"items": await feed.families(db, q)}


@router.get("/model-history/family")
async def model_family(db: DB, base: Annotated[str, Query(min_length=3, max_length=200)]) -> dict[str, Any]:
    return _found(await feed.family(db, base), "model family")


# ---------------------------------------------------------------- prompts --
@router.get("/prompts")
async def list_prompts(
    db: DB, q: Annotated[str, Query(max_length=200)] = "", category: str | None = None,
    complexity: Literal["basic", "intermediate", "advanced"] | None = None, output_format: str | None = None,
    language: str | None = None, model: str | None = None, author: str | None = None, license: str | None = None,
    sort: Literal["updated", "newest", "relevance", "helpful"] = "updated",
    min_helpful: Annotated[int | None, Query(ge=1)] = None, page: Page = 1,
) -> dict[str, Any]:
    return await prompts.search(db, q=q, category=category, complexity=complexity, output_format=output_format,
                                language=language, model=model, author=author, license=license, sort=sort,
                                min_helpful=min_helpful, page=page)


@router.get("/prompts/{slug}/compare")
async def compare_prompt_versions(slug: str, db: DB, a: Annotated[int, Query(ge=1)],
                                  b: Annotated[int, Query(ge=1)]) -> dict[str, Any]:
    p = await prompts.get(db, slug)
    if p is None:
        raise _404("prompt")
    by_v = {v["version"]: v for v in await prompts.versions(db, p)}
    if a not in by_v or b not in by_v:
        raise _404("version")
    old, new = by_v[min(a, b)], by_v[max(a, b)]
    return {"slug": slug, "title": p.title, "old": old, "new": new, "lines": prompts.diff(old["content"], new["content"])}


@router.get("/prompts/{slug}")
async def get_prompt(slug: str, db: DB) -> dict[str, Any]:
    p = await prompts.get(db, slug)
    if p is None:
        raise _404("prompt")
    return {**prompts.detail(p), "versions": await prompts.versions(db, p), "forks": await prompts.forks(db, p)}


class PromptIn(BaseModel):
    title: str = Field(min_length=4, max_length=120)
    description: str = Field(default="", max_length=500)
    content: str = Field(min_length=10, max_length=prompts.MAX_CONTENT)
    category: str
    tags: list[Annotated[str, Field(max_length=40)]] = Field(default_factory=list, max_length=12)
    output_format: Literal["text", "markdown", "json", "code", "image", "audio"] | None = None
    stated_models: list[Annotated[str, Field(max_length=60)]] = Field(default_factory=list, max_length=12)
    language: str = Field(default="en", pattern=r"^[a-z]{2}(-[A-Z]{2})?$")
    complexity: Literal["basic", "intermediate", "advanced"] = "basic"
    example_input: str | None = Field(default=None, max_length=4000)
    example_output: str | None = Field(default=None, max_length=4000)
    usage: str | None = Field(default=None, max_length=2000)
    limitations: str | None = Field(default=None, max_length=2000)
    license: Literal["CC0-1.0", "CC-BY-4.0", "MIT"] = "CC0-1.0"
    author: str = Field(min_length=2, max_length=80)
    source_url: HttpUrl | None = None
    forked_from: str | None = Field(default=None, max_length=120)

    @field_validator("category")
    @classmethod
    def _cat(cls, v: str) -> str:
        if v not in prompts.CATEGORIES:
            raise ValueError("unknown category")
        return v


@router.post("/submit/prompts", status_code=status.HTTP_202_ACCEPTED)
async def submit_prompt(body: PromptIn, db: DB) -> dict[str, Any]:
    data = body.model_dump()
    data["source_url"] = str(body.source_url) if body.source_url else None
    if body.forked_from and await prompts.get(db, body.forked_from) is None:
        raise HTTPException(400, "the prompt you forked was not found")
    p = await prompts.create(db, data, status="pending")
    token = secrets.token_urlsafe(32)
    p.edit_token_hash = hashlib.sha256(token.encode()).hexdigest()
    await db.commit()
    return {"slug": p.slug, "status": "pending", "edit_token": token,
            "message": "Thanks. A moderator will review the prompt before it appears in the library. "
                       "Keep the edit token: it is shown once and lets you revise this prompt."}


class PromptEditIn(BaseModel):
    content: str = Field(min_length=10, max_length=20000)
    note: str | None = Field(default=None, max_length=300)


@router.post("/submit/prompt-edits/{slug}", status_code=status.HTTP_202_ACCEPTED)
async def edit_own_prompt(slug: str, body: PromptEditIn, db: DB,
                          x_edit_token: str = Header(default="", max_length=200)) -> dict[str, Any]:
    """The author revises their own prompt with the token returned at submission.
    A published prompt goes back to the moderation queue."""
    p = await prompts.get(db, slug, include_pending=True)
    digest = hashlib.sha256(x_edit_token.encode()).hexdigest()
    if p is None or not p.edit_token_hash or not x_edit_token \
            or not secrets.compare_digest(digest, p.edit_token_hash):
        raise HTTPException(403, "edit token does not match this prompt")
    if p.status == "rejected":
        raise HTTPException(409, "rejected prompts cannot be edited")
    before = p.version
    await prompts.revise(db, p, body.content, body.note or "Edited by the author")
    if p.version != before:
        p.status = "pending"
    await db.commit()
    return {"slug": p.slug, "version": p.version, "status": p.status}


class ReportIn(BaseModel):
    reason: str = Field(min_length=3, max_length=500)


@router.post("/submit/prompt-votes/{slug}", status_code=status.HTTP_202_ACCEPTED)
async def vote_prompt(slug: str, db: DB) -> dict[str, Any]:
    """Anonymous "this was helpful" vote. The website allows one per browser; the API is rate-limited per IP."""
    p = await prompts.get(db, slug)
    if p is None:
        raise _404("prompt")
    p.helpful = (p.helpful or 0) + 1
    await db.commit()
    return {"slug": slug, "helpful": p.helpful}


@router.post("/submit/prompt-reports/{slug}", status_code=status.HTTP_202_ACCEPTED)
async def report_prompt(slug: str, body: ReportIn, db: DB) -> dict[str, str]:
    p = await prompts.get(db, slug)
    if p is None:
        raise _404("prompt")
    p.reports += 1
    await db.commit()
    return {"status": "reported"}


# ------------------------------------------------------------- hackathons --
@router.get("/hackathons")
async def list_hackathons(
    db: DB, view: Literal["upcoming", "active", "closing-soon", "new", "past", "all"] = "upcoming",
    q: Annotated[str, Query(max_length=200)] = "", country: str | None = None, city: str | None = None,
    format: Literal["online", "offline", "hybrid"] | None = None, students: bool | None = None,
    individuals: bool | None = None, beginner: bool | None = None, free: bool | None = None,
    organizer: str | None = None, organizer_type: str | None = None, theme: str | None = None,
    min_prize: Annotated[int | None, Query(ge=0)] = None, page: Page = 1,
) -> dict[str, Any]:
    return await hackathons.search(db, view=view, q=q, country=country, city=city, fmt=format, students=students,
                                   individuals=individuals, beginner=beginner, free=free, organizer=organizer,
                                   organizer_type=organizer_type, theme=theme, min_prize=min_prize, page=page)


@router.get("/hackathons.ics")
async def hackathons_calendar(db: DB, slug: str | None = None) -> Response:
    if slug:
        one = await hackathons.get(db, slug)
        events = [one] if one else []
    else:
        events = (await hackathons.search(db, view="upcoming", per_page=200))["items"]
    site = os.environ.get("PUBLIC_SITE_URL", "http://localhost:3000").rstrip("/")
    return Response(hackathons.ics(events, site), media_type="text/calendar; charset=utf-8",
                    headers={"Content-Disposition": 'attachment; filename="hackathons.ics"'})


@router.get("/hackathons/{slug}")
async def get_hackathon(slug: str, db: DB) -> dict[str, Any]:
    return _found(await hackathons.get(db, slug), "event")


class HackathonIn(BaseModel):
    name: str = Field(min_length=3, max_length=160)
    organizer: str = Field(min_length=2, max_length=120)
    organizer_type: Literal["company", "university", "government", "community"] | None = None
    description: str = Field(default="", max_length=5000)
    url: HttpUrl
    registration_url: HttpUrl | None = None
    format: Literal["online", "offline", "hybrid"] = "online"
    city: str | None = Field(default=None, max_length=80)
    country: str | None = Field(default=None, max_length=80)
    starts_at: datetime | None = None
    ends_at: datetime | None = None
    registration_deadline: datetime | None = None
    submission_deadline: datetime | None = None
    themes: list[Annotated[str, Field(max_length=40)]] = Field(default_factory=list, max_length=10)
    technologies: list[Annotated[str, Field(max_length=40)]] = Field(default_factory=list, max_length=15)
    prize: str | None = Field(default=None, max_length=300)
    prize_usd: int | None = Field(default=None, ge=0)
    eligibility: str | None = Field(default=None, max_length=1000)
    team_size: str | None = Field(default=None, max_length=60)
    students: bool | None = None
    individuals: bool | None = None
    beginner_friendly: bool | None = None
    free: bool | None = None
    note: str | None = Field(default=None, max_length=500)


@router.post("/submit/hackathons", status_code=status.HTTP_202_ACCEPTED)
async def submit_hackathon(body: HackathonIn, db: DB) -> dict[str, Any]:
    if not str(body.url).startswith("https://"):
        raise HTTPException(400, "the event page must use https")
    if body.starts_at and body.ends_at and body.ends_at < body.starts_at:
        raise HTTPException(400, "the event ends before it starts")
    data = body.model_dump(exclude={"note"})
    data["url"] = str(body.url)
    data["registration_url"] = str(body.registration_url) if body.registration_url else None
    data["themes"] = [t.lower() for t in body.themes]
    year = body.starts_at.year if body.starts_at else None
    h = Hackathon(slug=await hackathons.unique_slug(db, body.name, year), status="pending", source="community",
                  details={"submitter_note": body.note} if body.note else {}, **data)
    db.add(h)
    await db.commit()
    return {"slug": h.slug, "status": "pending",
            "message": "Thanks. A moderator will check the event against its official page before publishing it."}


# ------------------------------------------------------------- moderation --
@router.get("/moderation/queue")
async def moderation_queue(db: DB, _: Moderator) -> dict[str, Any]:
    ps = (await db.execute(select(Prompt).where((Prompt.status == "pending") | (Prompt.reports > 0))
                           .order_by(Prompt.created_at).limit(100))).scalars().all()
    hs = (await db.execute(select(Hackathon).where(Hackathon.status == "pending")
                           .order_by(Hackathon.discovered_at).limit(100))).scalars().all()
    return {"prompts": [{**prompts.detail(p), "reports": p.reports} for p in ps],
            "hackathons": [{**hackathons.detail(h), "status": h.status} for h in hs]}


class DecisionIn(BaseModel):
    decision: Literal["publish", "reject", "clear-reports", "cancel"]


@router.post("/moderation/prompts/{slug}")
async def moderate_prompt(slug: str, body: DecisionIn, db: DB, _: Moderator) -> dict[str, str]:
    p = await prompts.get(db, slug, include_pending=True)
    if p is None:
        raise _404("prompt")
    if body.decision == "publish":
        p.status = "published"
    elif body.decision == "reject":
        p.status = "rejected"
    elif body.decision == "clear-reports":
        p.reports = 0
    await db.commit()
    return {"slug": slug, "status": p.status}


class ReviseIn(BaseModel):
    content: str = Field(min_length=10, max_length=prompts.MAX_CONTENT)
    note: str | None = Field(default=None, max_length=300)


@router.post("/moderation/prompts/{slug}/revise")
async def revise_prompt(slug: str, body: ReviseIn, db: DB, _: Moderator) -> dict[str, Any]:
    p = await prompts.get(db, slug, include_pending=True)
    if p is None:
        raise _404("prompt")
    await prompts.revise(db, p, body.content, body.note)
    await db.commit()
    return {"slug": slug, "version": p.version}


@router.post("/moderation/hackathons/{slug}")
async def moderate_hackathon(slug: str, body: DecisionIn, db: DB, _: Moderator) -> dict[str, str]:
    h = (await db.execute(select(Hackathon).where(Hackathon.slug == slug))).scalar_one_or_none()
    if h is None:
        raise _404("event")
    if body.decision == "publish":
        h.status = "published"
    elif body.decision == "reject":
        h.status = "rejected"
    elif body.decision == "cancel":
        h.cancelled = True
    h.updated_at = datetime.now(h.discovered_at.tzinfo)
    await db.commit()
    return {"slug": slug, "status": h.status}


# ---------------------------------------------------------------- accounts --
class SignInIn(BaseModel):
    email: str = Field(max_length=320)
    follows: dict[str, list[str]] | None = None
    frequency: Literal["daily", "weekly", "off"] | None = None


class AccountIn(BaseModel):
    follows: dict[str, list[str]] | None = None
    frequency: Literal["daily", "weekly", "off"] | None = None
    notify: list[str] | None = None


async def _account(db: AsyncSession, token: str | None):
    from app.intel import accounts

    row = await accounts.by_token(db, token or "")
    if row is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "sign-in link is invalid or was replaced by a newer one")
    return row


@router.post("/submit/account-link", status_code=status.HTTP_202_ACCEPTED)
async def account_link(body: SignInIn, db: DB) -> dict[str, str]:
    """Email a sign-in link. The answer is the same whether or not the address had an account."""
    from app.intel import accounts

    try:
        await accounts.request_link(db, body.email, body.follows, body.frequency)
    except ValueError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, str(exc)) from exc
    except accounts.EmailUnavailable as exc:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, str(exc)) from exc
    except OSError as exc:  # SMTP connection or send failure
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, "the email could not be sent") from exc
    return {"status": "sent", "detail": "If the address is valid, a sign-in link is on its way."}


@router.get("/account-options")
async def account_options() -> dict[str, bool]:
    """Whether a sign-in link can be sent, so the site does not offer a form that cannot work."""
    from app.intel import accounts

    return {"email": accounts.email_configured(), "direct": False}


@router.get("/account")
async def get_account(db: DB, x_account_token: Annotated[str | None, Header()] = None) -> dict[str, Any]:
    from app.intel import accounts

    return accounts.view(await _account(db, x_account_token))


@router.put("/account")
async def put_account(body: AccountIn, db: DB,
                      x_account_token: Annotated[str | None, Header()] = None) -> dict[str, Any]:
    from app.intel import accounts

    row = await _account(db, x_account_token)
    try:
        return await accounts.update(db, row, follows=body.follows, frequency=body.frequency, notify=body.notify)
    except ValueError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, str(exc)) from exc


@router.delete("/account", status_code=status.HTTP_204_NO_CONTENT)
async def delete_account(db: DB, x_account_token: Annotated[str | None, Header()] = None) -> Response:
    row = await _account(db, x_account_token)
    await db.delete(row)
    await db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/account/digest")
async def preview_digest(db: DB, x_account_token: Annotated[str | None, Header()] = None,
                         days: Annotated[int, Query(ge=1, le=31)] = 7) -> dict[str, Any]:
    """What the next email would contain for the last `days` days."""
    from datetime import UTC, timedelta

    from app.intel import accounts

    row = await _account(db, x_account_token)
    return await accounts.digest(db, row.follows or {}, datetime.now(UTC) - timedelta(days=days),
                                 notify=accounts.clean_notify(row.notify))


class PushIn(BaseModel):
    subscription: dict[str, Any]


@router.post("/account/push", status_code=status.HTTP_201_CREATED)
async def add_push(body: PushIn, db: DB, x_account_token: Annotated[str | None, Header()] = None) -> dict[str, Any]:
    """Register this browser for notifications (the browser's PushSubscription JSON)."""
    from app.intel import push

    row = await _account(db, x_account_token)
    if not push.configured():
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "browser notifications are not set up on this server")
    sub = push.valid_subscription(body.subscription)
    if sub is None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "not a valid push subscription")
    await push.register(db, row, sub)
    return {"devices": await push.count(db, row)}


class PushOut(BaseModel):
    endpoint: str = Field(max_length=2000)


@router.post("/account/push/remove")
async def remove_push(body: PushOut, db: DB, x_account_token: Annotated[str | None, Header()] = None) -> dict[str, Any]:
    from app.intel import push

    row = await _account(db, x_account_token)
    await push.unregister(db, row, body.endpoint)
    return {"devices": await push.count(db, row)}


# ----------------------------------------------------------------- pricing --
@router.get("/prices")
async def list_prices(db: DB, q: Annotated[str, Query(max_length=100)] = "",
                      sort: Literal["name", "input", "output", "context"] = "name") -> dict[str, Any]:
    from app.intel import pricing

    return await pricing.current(db, q=q, sort=sort)


@router.get("/prices/changes")
async def price_changes(db: DB, limit: Annotated[int, Query(ge=1, le=200)] = 50) -> dict[str, Any]:
    from app.intel import pricing

    return {"items": await pricing.recent_changes(db, limit)}


@router.get("/prices/model/{model_id:path}")
async def price_history(model_id: str, db: DB) -> dict[str, Any]:
    from app.intel import pricing

    rows = await pricing.history(db, model_id)
    if not rows:
        raise _404("model")
    return {"model_id": model_id, "history": rows}


@router.get("/prices/hf/{hf_id:path}")
async def prices_for_hf(hf_id: str, db: DB) -> dict[str, Any]:
    from app.intel import pricing

    return {"hf_id": hf_id, "models": await pricing.for_hf_id(db, hf_id)}


# ----------------------------------------------------------- announcements --
@router.get("/announcements")
async def list_announcements(db: DB, publisher: str | None = None,
                             kind: Literal["official", "press"] | None = None, q: Annotated[str, Query(max_length=200)] = "",
                             page: Page = 1) -> dict[str, Any]:
    from app.intel import announcements

    return await announcements.recent(db, publisher=publisher, kind=kind, q=q, page=page)
