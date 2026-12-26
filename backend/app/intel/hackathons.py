"""Hackathon and competition directory.

Events come from organisers and the community (held for moderation) and from
Kaggle's official API when an API key is configured, Unstop's public API,
HackerEarth's public events feed, Hack Club's list and Codabench's public API
(competitions that are still open). Pages are never scraped. Devpost is not read
because its terms forbid automated reading, and MLH because its site sits behind
bot protection. The
phase shown (upcoming / registration open / running / judging / ended) is
computed from the organiser's dates; when a date is missing the phase says so
rather than guessing.
"""

from __future__ import annotations

import asyncio
import os
import random
import re
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
from sqlalchemy import and_, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.catalogue.connectors import USER_AGENT, SourceUnavailable
from app.catalogue.identity import slugify
from app.models.intel import Hackathon as H

PHASES = ("upcoming", "registration-open", "running", "judging", "ended", "cancelled", "dates-unknown")


def _now() -> datetime:
    return datetime.now(UTC)


def phase(h: H, now: datetime | None = None) -> str:
    now = now or _now()
    if h.cancelled:
        return "cancelled"
    if h.ends_at and now > h.ends_at:
        return "ended"
    if h.submission_deadline and h.ends_at and h.submission_deadline < now <= h.ends_at:
        return "judging"
    if h.starts_at and now >= h.starts_at:
        return "running"
    if h.registration_deadline and now <= h.registration_deadline:
        return "registration-open"
    if h.starts_at and now < h.starts_at:
        return "upcoming"
    return "dates-unknown"


def _iso(d: datetime | None) -> str | None:
    return d.isoformat() if d else None


def card(h: H) -> dict[str, Any]:
    return {
        "slug": h.slug, "name": h.name, "organizer": h.organizer, "organizer_type": h.organizer_type,
        "format": h.format, "city": h.city, "country": h.country, "themes": h.themes, "prize": h.prize,
        "starts_at": _iso(h.starts_at), "ends_at": _iso(h.ends_at),
        "registration_deadline": _iso(h.registration_deadline), "submission_deadline": _iso(h.submission_deadline),
        "phase": phase(h), "url": h.url, "source": h.source,
    }


def detail(h: H) -> dict[str, Any]:
    return {**card(h), "description": h.description, "registration_url": h.registration_url,
            "technologies": h.technologies, "prize_usd": h.prize_usd, "eligibility": h.eligibility,
            "team_size": h.team_size, "students": h.students, "individuals": h.individuals,
            "beginner_friendly": h.beginner_friendly, "free": h.free, "details": h.details,
            "discovered_at": _iso(h.discovered_at), "updated_at": _iso(h.updated_at),
            "last_checked_at": _iso(h.last_checked_at), "changes": list(h.changes or [])[::-1]}


async def search(db: AsyncSession, *, view: str = "upcoming", q: str = "", country: str | None = None,
                 city: str | None = None, fmt: str | None = None, students: bool | None = None,
                 individuals: bool | None = None, beginner: bool | None = None, free: bool | None = None,
                 organizer: str | None = None, organizer_type: str | None = None, theme: str | None = None,
                 min_prize: int | None = None, page: int = 1, per_page: int = 24) -> dict[str, Any]:
    now = _now()
    conds = [H.status == "published"]
    if view == "upcoming":  # not ended, not cancelled
        conds += [H.cancelled.is_(False), or_(H.ends_at.is_(None), H.ends_at >= now)]
    elif view == "active":
        conds += [H.cancelled.is_(False), H.starts_at <= now, or_(H.ends_at.is_(None), H.ends_at >= now)]
    elif view == "closing-soon":
        conds += [H.cancelled.is_(False), H.registration_deadline >= now,
                  H.registration_deadline <= now + timedelta(days=7)]
    elif view == "new":
        conds += [H.discovered_at >= now - timedelta(days=14)]
    elif view == "past":
        conds += [or_(H.ends_at < now, H.cancelled.is_(True))]
    if q.strip():
        like = f"%{q.strip()}%"
        conds.append(or_(H.name.ilike(like), H.description.ilike(like), H.organizer.ilike(like),
                         func.array_to_string(H.themes, " ").ilike(like),
                         func.array_to_string(H.technologies, " ").ilike(like)))
    for col, val in ((H.country, country), (H.city, city), (H.organizer, organizer)):
        if val:
            conds.append(func.lower(col) == val.lower())
    if fmt:
        conds.append(H.format.in_(("offline", "in-person")) if fmt == "offline" else H.format == fmt)
    if organizer_type:
        conds.append(H.organizer_type == organizer_type)
    for col, val in ((H.students, students), (H.individuals, individuals), (H.beginner_friendly, beginner),
                     (H.free, free)):
        if val is not None:
            conds.append(col.is_(val))
    if theme:
        conds.append(H.themes.any(theme.lower()))
    if min_prize:
        conds.append(H.prize_usd >= min_prize)
    where = and_(*conds)
    total = (await db.execute(select(func.count()).select_from(H).where(where))).scalar_one()
    order = H.ends_at.desc() if view == "past" else func.coalesce(H.registration_deadline, H.starts_at, H.ends_at).asc()
    rows = (await db.execute(select(H).where(where).order_by(order.nulls_last()).offset((page - 1) * per_page)
                             .limit(per_page))).scalars().all()
    return {"items": [card(h) for h in rows], "total": total, "page": page, "per_page": per_page, "view": view}


async def get(db: AsyncSession, slug: str) -> dict[str, Any] | None:
    h = (await db.execute(select(H).where(H.slug == slug, H.status == "published"))).scalar_one_or_none()
    if h is None:
        return None
    out = detail(h)
    related = (await db.execute(
        select(H).where(H.status == "published", H.id != h.id, H.cancelled.is_(False),
                        or_(H.ends_at.is_(None), H.ends_at >= _now()),
                        or_(H.organizer == h.organizer, H.themes.overlap(h.themes or ["-"])))
        .limit(6))).scalars().all()
    out["related"] = [card(x) for x in related]
    return out


async def unique_slug(db: AsyncSession, name: str, year: int | None) -> str:
    base = slugify(f"{name} {year or ''}")[:70] or "event"
    slug, n = base, 2
    while (await db.execute(select(H.id).where(H.slug == slug))).first():
        slug, n = f"{base}-{n}", n + 1
    return slug


def ics(events: list[dict[str, Any]], site_url: str) -> str:
    """An iCalendar file with each event's dates and deadlines as separate all-day entries."""

    def esc(s: str) -> str:
        return s.replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\n", "\\n")

    stamp = _now().strftime("%Y%m%dT%H%M%SZ")
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//InterAgentProtocol//Hackathons//EN", "CALSCALE:GREGORIAN"]
    for e in events:
        entries = [("event", e.get("starts_at"), e.get("ends_at")),
                   ("registration closes", e.get("registration_deadline"), None),
                   ("submissions due", e.get("submission_deadline"), None)]
        for label, start, end in entries:
            if not start:
                continue
            s = datetime.fromisoformat(start)
            e_end = datetime.fromisoformat(end) if end else s
            lines += ["BEGIN:VEVENT", f"UID:{e['slug']}-{label.replace(' ', '-')}@interagentprotocol",
                      f"DTSTAMP:{stamp}", f"DTSTART;VALUE=DATE:{s:%Y%m%d}",
                      f"DTEND;VALUE=DATE:{(e_end + timedelta(days=1)):%Y%m%d}",
                      f"SUMMARY:{esc(e['name'] + ('' if label == 'event' else ' — ' + label))}",
                      f"URL:{site_url}/hackathons/{e['slug']}"]
            if label != "event":  # a reminder two days before each deadline
                lines += ["BEGIN:VALARM", "ACTION:DISPLAY", "TRIGGER:-P2D",
                          f"DESCRIPTION:{esc(e['name'] + ' — ' + label + ' in 2 days')}", "END:VALARM"]
            lines.append("END:VEVENT")
    lines.append("END:VCALENDAR")
    return "\r\n".join(lines) + "\r\n"


class KaggleCompetitions:
    """Kaggle's official API (needs KAGGLE_USERNAME and KAGGLE_KEY)."""

    name = "kaggle"
    API = "https://www.kaggle.com/api/v1/competitions/list"

    def __init__(self, client: httpx.AsyncClient | None = None):
        user, key = os.environ.get("KAGGLE_USERNAME"), os.environ.get("KAGGLE_KEY")
        if not (user and key):
            raise SourceUnavailable("kaggle: set KAGGLE_USERNAME and KAGGLE_KEY (from kaggle.com/settings)")
        self.client = client or httpx.AsyncClient(timeout=30, auth=(user, key), headers={"User-Agent": USER_AGENT})

    async def fetch(self, pages: int = 3) -> list[dict[str, Any]]:
        out = []
        for page in range(1, pages + 1):
            try:
                resp = await self.client.get(self.API, params={"page": page, "sortBy": "latestDeadline"})
            except httpx.HTTPError as exc:
                raise SourceUnavailable(f"kaggle: {exc.__class__.__name__}") from exc
            if resp.status_code >= 400:
                raise SourceUnavailable(f"kaggle: HTTP {resp.status_code}")
            items = resp.json()
            if not isinstance(items, list) or not items:
                break
            out += [m for m in (self.map(i) for i in items) if m]
        return out

    @staticmethod
    def map(item: dict[str, Any]) -> dict[str, Any] | None:
        ref = item.get("ref") or ""
        if not ref or not item.get("title"):
            return None
        url = item.get("url") or f"https://www.kaggle.com/competitions/{ref.rstrip('/').split('/')[-1]}"

        def dt(v: Any) -> datetime | None:
            try:
                return datetime.fromisoformat(str(v).replace("Z", "+00:00")) if v else None
            except ValueError:
                return None

        reward = item.get("reward")
        tags = [t.get("name", "").lower() for t in item.get("tags") or [] if isinstance(t, dict)]
        return {
            "name": item["title"], "organizer": item.get("organizationName") or "Kaggle",
            "organizer_type": "company", "description": item.get("description") or "", "url": url,
            "registration_url": url, "format": "online", "starts_at": dt(item.get("enabledDate")),
            "ends_at": dt(item.get("deadline")), "submission_deadline": dt(item.get("deadline")),
            "registration_deadline": dt(item.get("newEntrantDeadline")), "themes": [t for t in tags if t][:10],
            "prize": str(reward) if reward else None, "individuals": True,
            "free": True, "source": "kaggle", "source_id": ref, "status": "published",
            "details": {"category": item.get("category")},
        }


def _parse_iso(v: Any) -> datetime | None:
    try:
        d = datetime.fromisoformat(str(v).replace("Z", "+00:00")) if v else None
    except ValueError:
        return None
    return d.astimezone(UTC) if d and d.tzinfo else None


class UnstopHackathons:
    """Unstop's public opportunity API (robots.txt allows /api/public/*): open hackathons only."""

    name = "unstop"
    API = "https://unstop.com/api/public/opportunity/search-result"

    def __init__(self, client: httpx.AsyncClient | None = None):
        self.client = client or httpx.AsyncClient(timeout=30, headers={"User-Agent": USER_AGENT})

    async def fetch(self, pages: int = 10) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        for page in range(1, pages + 1):
            try:
                resp = await self.client.get(self.API, params={"opportunity": "hackathons", "oppstatus": "open",
                                                               "per_page": 30, "page": page})
            except httpx.HTTPError as exc:
                raise SourceUnavailable(f"unstop: {exc.__class__.__name__}") from exc
            if resp.status_code >= 400:
                raise SourceUnavailable(f"unstop: HTTP {resp.status_code}")
            data = (resp.json() or {}).get("data") or {}
            items = data.get("data") or []
            out += [m for m in (self.map(i) for i in items) if m]
            if not items or page >= int(data.get("last_page") or 0):
                break
        return out

    @staticmethod
    def map(item: dict[str, Any]) -> dict[str, Any] | None:
        if not item.get("id") or not item.get("title") or not item.get("seo_url"):
            return None
        if item.get("visibility") not in (None, "public", 1, "1", True):
            return None
        req = item.get("regnRequirements") if isinstance(item.get("regnRequirements"), dict) else {}
        org = item.get("organisation") if isinstance(item.get("organisation"), dict) else {}
        cash = [p for p in item.get("prizes") or [] if isinstance(p, dict) and p.get("cash")]
        prize = None
        if cash:
            total = sum(int(p["cash"]) for p in cash if str(p["cash"]).isdigit())
            prize = f"{cash[0].get('currencyCode') or ''} {total:,} in cash prizes".strip() if total else None
        eligible = [f.get("name") for f in item.get("filters") or [] if isinstance(f, dict) and f.get("type") == "eligible"]
        size = (f"{req.get('min_team_size')}-{req.get('max_team_size')}"
                if req.get("min_team_size") and req.get("max_team_size") else None)
        region = str(item.get("region") or "").lower()
        skills = [str(x.get("skill") or x.get("name") or "").lower() for x in item.get("required_skills") or []
                  if isinstance(x, dict)]
        return {
            "name": item["title"], "organizer": org.get("name") or "Unstop", "organizer_type": None,
            "description": "", "url": item["seo_url"], "registration_url": item["seo_url"],
            "format": "online" if region == "online" else "offline",
            "starts_at": None, "ends_at": _parse_iso(item.get("end_date")),
            "submission_deadline": _parse_iso(item.get("end_date")), "registration_deadline": _parse_iso(req.get("end_regn_dt")),
            "themes": [t for t in skills if t][:10], "prize": prize, "team_size": size,
            "eligibility": ", ".join(e for e in eligible if e) or None,
            "students": True if eligible and all("graduate" in e.lower() or "student" in e.lower() for e in eligible if e) else None,
            "individuals": (req.get("min_team_size") in (1, "1")) if req.get("min_team_size") else None,
            "free": not item.get("isPaid"), "source": "unstop", "source_id": str(item["id"]), "status": "published",
            "details": {"registrations": item.get("registerCount"),
                        "registration_opens": req.get("start_regn_dt")},
        }


class HackerEarthHackathons:
    """HackerEarth's public events JSON (the feed behind its browser extension). Hackathons only."""

    name = "hackerearth"
    API = "https://www.hackerearth.com/chrome-extension/events/"

    def __init__(self, client: httpx.AsyncClient | None = None):
        self.client = client or httpx.AsyncClient(timeout=30, headers={"User-Agent": USER_AGENT})

    async def fetch(self) -> list[dict[str, Any]]:
        try:
            resp = await self.client.get(self.API)
        except httpx.HTTPError as exc:
            raise SourceUnavailable(f"hackerearth: {exc.__class__.__name__}") from exc
        if resp.status_code >= 400:
            raise SourceUnavailable(f"hackerearth: HTTP {resp.status_code}")
        return [m for m in (self.map(i) for i in (resp.json() or {}).get("response") or []) if m]

    @staticmethod
    def map(item: dict[str, Any]) -> dict[str, Any] | None:
        url = item.get("url") or ""
        if not item.get("title") or "/challenges/hackathon/" not in url:
            return None
        desc = re.sub(r"\s+", " ", (item.get("description") or "").replace("\u00a0", " ")).strip()
        return {
            "name": item["title"], "organizer": "HackerEarth", "organizer_type": "company",
            "description": desc.removesuffix("..").strip()[:500], "url": url, "registration_url": url,
            "format": "online", "starts_at": _parse_iso(str(item.get("start_utc_tz") or "").replace(" ", "T")),
            "ends_at": _parse_iso(str(item.get("end_utc_tz") or "").replace(" ", "T")),
            "submission_deadline": _parse_iso(str(item.get("end_utc_tz") or "").replace(" ", "T")),
            "registration_deadline": None, "themes": [], "prize": None,
            "students": True if item.get("college") else None, "free": True,
            "source": "hackerearth", "source_id": url.rstrip("/").split("/")[-1], "status": "published",
            "details": {},
        }


class HackClubHackathons:
    """Hack Club's public list of student hackathons (``hackathons.hackclub.com/api``)."""

    API = "https://hackathons.hackclub.com/api/events/upcoming/"

    def __init__(self, client: httpx.AsyncClient | None = None):
        self.client = client or httpx.AsyncClient(timeout=30, headers={"User-Agent": USER_AGENT})

    async def fetch(self) -> list[dict[str, Any]]:
        try:
            resp = await self.client.get(self.API)
            resp.raise_for_status()
            data = resp.json()
        except (httpx.HTTPError, ValueError) as exc:
            raise SourceUnavailable(f"Hack Club: {exc.__class__.__name__}") from exc
        if not isinstance(data, list):
            raise SourceUnavailable("Hack Club: unexpected response shape")
        return [m for m in (self.map(i) for i in data if isinstance(i, dict)) if m]

    @staticmethod
    def map(item: dict[str, Any]) -> dict[str, Any] | None:
        url = item.get("website") or ""
        if not item.get("id") or not item.get("name") or not url.startswith("https://"):
            return None
        online = bool(item.get("virtual"))
        return {
            "name": str(item["name"])[:200], "organizer": "Listed by Hack Club", "organizer_type": "community",
            "description": "", "url": url, "registration_url": url,
            "format": "online" if online else "hybrid" if item.get("hybrid") else "offline",
            "city": None if online else item.get("city"), "country": None if online else item.get("country"),
            "starts_at": _parse_iso(item.get("start")), "ends_at": _parse_iso(item.get("end")),
            "submission_deadline": None, "registration_deadline": None, "themes": [], "prize": None,
            "students": True, "source": "hackclub", "source_id": str(item["id"]), "status": "published",
            "details": {},
        }


class CodabenchCompetitions:
    """Machine learning competitions that are still open, from Codabench's public API. Class exercises are left out."""

    API = "https://www.codabench.org/api/competitions/"
    NEWEST_DAYS, PAGES = 270, 16  # how old a competition may be, and how many pages that is

    def __init__(self, client: httpx.AsyncClient | None = None):
        self.client = client or httpx.AsyncClient(timeout=60, headers={"User-Agent": USER_AGENT})

    async def _ask(self, path: str, **params: Any) -> dict[str, Any]:
        try:
            resp = await self.client.get(self.API + path, params=params)
            resp.raise_for_status()
            data = resp.json()
        except (httpx.HTTPError, ValueError) as exc:
            raise SourceUnavailable(f"Codabench: {exc.__class__.__name__}") from exc
        if not isinstance(data, dict):
            raise SourceUnavailable("Codabench: unexpected response shape")
        return data

    async def fetch(self) -> list[dict[str, Any]]:
        """The newest page and one older page at random. Each answer takes ten seconds or more, so the whole list
        is read over many rounds."""
        since = _now() - timedelta(days=self.NEWEST_DAYS)
        rows: list[dict[str, Any]] = []
        for page in (1, random.randint(2, self.PAGES)):  # nosec B311 - which page to read is no secret
            try:
                data = await self._ask("public/", page=page)
            except SourceUnavailable:
                if page == 1:
                    raise
                break  # there are fewer pages than that
            rows += [x for x in data.get("results") or [] if isinstance(x, dict)]
        wanted = {x["id"] for x in rows if self.serious(x) and (_parse_iso(x.get("created_when")) or since) >= since}
        few = asyncio.Semaphore(3)

        async def one(cid: int) -> dict[str, Any] | None:
            async with few:
                try:
                    return self.map(await self._ask(f"{cid}/"))
                except SourceUnavailable:  # one that was taken down does not stop the others
                    return None

        return [e for e in await asyncio.gather(*(one(c) for c in sorted(wanted))) if e]

    @staticmethod
    def serious(x: dict[str, Any]) -> bool:
        from app.catalogue.live_wide import _COURSEWORK, _VENUE

        title = str(x.get("title") or "")
        text = f"{title} {x.get('description') or ''}"
        if not x.get("id") or not title or x.get("competition_type") != "competition" or int(x.get("participants_count") or 0) < 10:
            return False
        return bool(_VENUE.search(text)) or not (_COURSEWORK.search(title) or re.search(r"\b(homework|assignment|coursework|class project|for the course)\b", text, re.I))

    @staticmethod
    def map(x: dict[str, Any]) -> dict[str, Any] | None:
        phases = [p for p in x.get("phases") or [] if isinstance(p, dict)]
        starts, ends = ([d for p in phases if (d := _parse_iso(p.get(k)))] for k in ("start", "end"))
        end = max(ends) if ends and len(ends) == len(phases) else None  # a phase without an end stays open for good
        if not x.get("id") or not x.get("published") or end is None or end < _now():
            return None
        url = f"https://www.codabench.org/competitions/{x['id']}/"
        return {
            "name": re.sub(r"\s+", " ", str(x["title"])).strip()[:200], "organizer": x.get("owner_display_name") or x.get("created_by") or "Codabench",
            "organizer_type": "community", "description": re.sub(r"\s+", " ", str(x.get("description") or "")).strip()[:500],
            "url": url, "registration_url": url, "format": "online", "starts_at": min(starts) if starts else None, "ends_at": end,
            "submission_deadline": end, "registration_deadline": None,
            "themes": ["machine learning", *(t["name"].lower() for t in x.get("tags") or [] if isinstance(t, dict) and t.get("name") and t["name"] != "Other")][:10],
            "prize": str(x.get("reward") or "").strip()[:200] or None, "individuals": True, "free": True,
            "source": "codabench", "source_id": str(x["id"]), "status": "published",
            "details": {"registrations": x.get("participants_count")},
        }


TRACKED = ("starts_at", "ends_at", "registration_deadline", "submission_deadline", "prize", "prize_usd",
           "format", "city", "country", "cancelled")
MAX_CHANGES = 50


def _plain(v: Any) -> Any:
    return v.isoformat() if isinstance(v, datetime) else v


def track_changes(row: Any, new: dict[str, Any]) -> list[dict[str, Any]]:
    """Changes to dates, prizes, location and cancellation between a stored event and a fresh copy."""
    at = _now().isoformat()
    out = []
    for f in TRACKED:
        if f not in new:
            continue
        old, cur = _plain(getattr(row, f, None)), _plain(new[f])
        if f == "format" and old == "in-person":
            old = "offline"  # the word sources used before; the filter and the submission form say "offline"
        if old != cur and not (old is None and cur is None):
            out.append({"at": at, "field": f, "old": old, "new": cur})
    return out


async def store(db: AsyncSession, events: list[dict[str, Any]]) -> dict[str, int]:
    created = updated = 0
    for e in events:
        row = (await db.execute(select(H).where(H.source == e["source"], H.source_id == e["source_id"]))
               ).scalar_one_or_none()
        if row is None:
            year = e["starts_at"].year if e.get("starts_at") else None
            db.add(H(slug=await unique_slug(db, e["name"], year), **e, last_checked_at=_now()))
            created += 1
        else:
            log = track_changes(row, e)
            for k, v in e.items():
                if k != "status":
                    setattr(row, k, v)
            if log:
                row.changes = (list(row.changes or []) + log)[-MAX_CHANGES:]
            row.updated_at = row.last_checked_at = _now()
            updated += 1
    await db.commit()
    return {"created": created, "updated": updated}
