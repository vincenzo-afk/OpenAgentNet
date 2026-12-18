"""Email-only accounts: follows kept on the server and digest emails.

There are no passwords. Signing up (or signing in again) emails a link that
carries a random token; only its SHA-256 is stored, and each new link replaces
the old token. The answer to a sign-up never says whether the address already
had an account. Without SMTP settings, sign-up is refused rather than pretending
an email was sent.
"""

from __future__ import annotations

import asyncio
import hashlib
import re
import secrets
import smtplib
from datetime import UTC, datetime, timedelta
from email.message import EmailMessage
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.models.catalogue import CatalogueResource as R
from app.models.intel import Hackathon, ResearchPaper, ResourceRelease, Subscriber

FOLLOW_KINDS = ("resource", "topic", "author", "publisher", "organizer", "family")
MAX_PER_KIND = 200
EMAIL_RE = re.compile(r"^[^@\s]{1,64}@[^@\s]{1,255}\.[^@\s]{2,}$")
PERIOD = {"daily": timedelta(days=1), "weekly": timedelta(days=7)}


class EmailUnavailable(RuntimeError):
    pass


def _now() -> datetime:
    return datetime.now(UTC)


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def clean_follows(raw: Any) -> dict[str, list[str]]:
    out: dict[str, list[str]] = {}
    if not isinstance(raw, dict):
        return out
    for kind in FOLLOW_KINDS:
        vals = raw.get(kind) or []
        if isinstance(vals, list):
            seen = list(dict.fromkeys(str(v).strip()[:200] for v in vals if str(v).strip()))
            if seen:
                out[kind] = seen[:MAX_PER_KIND]
    return out


def email_configured() -> bool:
    s = get_settings()
    return bool(s.smtp_host and s.smtp_from)


def _send_sync(to: str, subject: str, body: str) -> None:
    s = get_settings()
    msg = EmailMessage()
    msg["From"], msg["To"], msg["Subject"] = s.smtp_from, to, subject
    msg.set_content(body)
    with smtplib.SMTP(s.smtp_host, s.smtp_port, timeout=30) as smtp:
        if s.smtp_starttls:
            smtp.starttls()
        if s.smtp_user:
            smtp.login(s.smtp_user, s.smtp_password)
        smtp.send_message(msg)


async def send_email(to: str, subject: str, body: str) -> None:
    if not email_configured():
        raise EmailUnavailable("email is not configured on this server (SMTP_HOST, SMTP_FROM)")
    await asyncio.to_thread(_send_sync, to, subject, body)


def account_link(token: str) -> str:
    return f"{get_settings().site_url.rstrip('/')}/account#token={token}"


async def request_link(db: AsyncSession, email: str, follows: Any = None, frequency: str | None = None) -> None:
    """Create the account if needed and email a fresh sign-in link."""
    email = email.strip().lower()
    if not EMAIL_RE.match(email):
        raise ValueError("enter a valid email address")
    if not email_configured():
        raise EmailUnavailable("email is not configured on this server")
    token = secrets.token_urlsafe(32)
    row = (await db.execute(select(Subscriber).where(Subscriber.email == email))).scalar_one_or_none()
    if row is None:
        row = Subscriber(email=email, token_hash=hash_token(token), follows=clean_follows(follows),
                         frequency=frequency if frequency in ("daily", "weekly", "off") else "weekly")
        db.add(row)
    else:
        row.token_hash = hash_token(token)  # follows of an existing account are only changed once signed in
    await db.commit()
    await send_email(email, "Your OpenAgentNet sign-in link", (
        "Open this link to confirm your email and manage what you follow:\n\n"
        f"{account_link(token)}\n\n"
        "The link keeps working until you ask for a new one. If you did not ask for it, ignore this email;\n"
        "no digest is sent to an address that has not opened its link.\n"))


async def by_token(db: AsyncSession, token: str) -> Subscriber | None:
    if not token or len(token) > 200:
        return None
    row = (await db.execute(select(Subscriber).where(Subscriber.token_hash == hash_token(token)))).scalar_one_or_none()
    if row is not None and row.confirmed_at is None:
        row.confirmed_at = _now()
        await db.commit()
    return row


def view(row: Subscriber) -> dict[str, Any]:
    return {"email": row.email, "follows": clean_follows(row.follows), "frequency": row.frequency,
            "confirmed_at": row.confirmed_at.isoformat() if row.confirmed_at else None,
            "last_sent_at": row.last_sent_at.isoformat() if row.last_sent_at else None,
            "email_enabled": email_configured()}


async def update(db: AsyncSession, row: Subscriber, *, follows: Any = None, frequency: str | None = None) -> dict:
    if follows is not None:
        row.follows = clean_follows(follows)
    if frequency is not None:
        if frequency not in ("daily", "weekly", "off"):
            raise ValueError("frequency must be daily, weekly or off")
        row.frequency = frequency
    await db.commit()
    return view(row)


# ------------------------------------------------------------------ digest --
async def digest(db: AsyncSession, follows: dict[str, list[str]], since: datetime, limit: int = 20) -> dict[str, list]:
    """What changed since `since` for these follows. Only recorded facts; nothing is generated."""
    f = clean_follows(follows)
    out: dict[str, list] = {"releases": [], "resources": [], "papers": [], "hackathons": []}
    when = func.coalesce(ResourceRelease.published_at, ResourceRelease.discovered_at)
    pubs = [p.lower() for p in f.get("publisher", [])]
    if f.get("resource") or pubs:
        conds = []
        if f.get("resource"):
            conds.append(R.slug.in_(f["resource"]))
        if pubs:
            conds.append(func.lower(R.publisher).in_(pubs))
        rows = (await db.execute(
            select(ResourceRelease, R.slug, R.name).join(R, R.id == ResourceRelease.resource_id)
            .where(or_(*conds), ResourceRelease.discovered_at >= since).order_by(when.desc()).limit(limit))).all()
        out["releases"] = [{"resource": slug, "name": name, "tag": rel.tag, "url": rel.url,
                            "published_at": rel.published_at.isoformat() if rel.published_at else None}
                           for rel, slug, name in rows]
    if pubs:
        rows = (await db.execute(select(R.slug, R.name, R.publisher).where(
            func.lower(R.publisher).in_(pubs), R.hidden.is_(False), R.created_at >= since).limit(limit))).all()
        out["resources"] = [{"slug": s, "name": n, "publisher": p} for s, n, p in rows]
    if f.get("topic") or f.get("author"):
        conds = []
        if f.get("topic"):
            conds.append(ResearchPaper.topics.overlap(f["topic"]))
        if f.get("author"):
            conds.append(ResearchPaper.authors.overlap(f["author"]))
        rows = (await db.execute(select(ResearchPaper).where(or_(*conds), ResearchPaper.discovered_at >= since)
                                 .order_by(ResearchPaper.published_at.desc().nullslast()).limit(limit))).scalars()
        out["papers"] = [{"slug": p.slug, "title": p.title, "url": p.url} for p in rows]
    if f.get("organizer"):
        rows = (await db.execute(select(Hackathon).where(
            func.lower(Hackathon.organizer).in_([o.lower() for o in f["organizer"]]),
            Hackathon.status == "published", Hackathon.discovered_at >= since).limit(limit))).scalars()
        out["hackathons"] = [{"slug": h.slug, "name": h.name, "organizer": h.organizer,
                              "deadline": h.submission_deadline.isoformat() if h.submission_deadline else None}
                             for h in rows]
    return out


def render(d: dict[str, list], account_url: str) -> str | None:
    site = get_settings().site_url.rstrip("/")
    lines: list[str] = []
    if d["releases"]:
        lines += ["Releases", *[f"- {r['name']} {r['tag']}  {r['url'] or site + '/r/' + r['resource']}"
                                for r in d["releases"]], ""]
    if d["resources"]:
        lines += ["New from publishers you follow", *[f"- {r['name']} ({r['publisher']})  {site}/r/{r['slug']}"
                                                       for r in d["resources"]], ""]
    if d["papers"]:
        lines += ["Papers", *[f"- {p['title']}  {site}/research/{p['slug']}" for p in d["papers"]], ""]
    if d["hackathons"]:
        lines += ["Hackathons", *[f"- {h['name']} ({h['organizer']}"
                                  + (f", submissions close {h['deadline'][:10]}" if h["deadline"] else "")
                                  + f")  {site}/hackathons/{h['slug']}" for h in d["hackathons"]], ""]
    if not lines:
        return None
    return "\n".join(["What changed in what you follow:", "", *lines,
                      f"Change what you follow or stop these emails (sign in by email): {account_url}"])


async def send_digests(db: AsyncSession, limit: int = 500) -> dict[str, int]:
    """Send due digests. Run from cron: `python -m app.catalogue send-digests`."""
    if not email_configured():
        raise EmailUnavailable("email is not configured on this server")
    now = _now()
    rows = (await db.execute(select(Subscriber).where(
        Subscriber.confirmed_at.is_not(None), Subscriber.frequency != "off").limit(limit))).scalars().all()
    sent = empty = skipped = 0
    for row in rows:
        period = PERIOD[row.frequency]
        if row.last_sent_at and now - row.last_sent_at < period - timedelta(hours=1):
            skipped += 1
            continue
        since = row.last_sent_at or (now - period)
        site = get_settings().site_url.rstrip("/")
        body = render(await digest(db, row.follows or {}, since), f"{site}/account")
        if body is None:
            row.last_sent_at = now
            empty += 1
            continue
        await send_email(row.email, "OpenAgentNet: what changed", body)
        row.last_sent_at = now
        sent += 1
        await db.commit()
    await db.commit()
    return {"sent": sent, "nothing_new": empty, "not_due": skipped}
