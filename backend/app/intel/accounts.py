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
import ssl
from datetime import UTC, datetime, timedelta
from email.message import EmailMessage
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.models.catalogue import CatalogueResource as R
from app.models.intel import Hackathon, ResearchPaper, ResourceRelease, Subscriber

FOLLOW_KINDS = ("resource", "topic", "author", "publisher", "organizer", "family", "hackathon", "category", "person")
# What a digest may contain. The first six concern what the account follows; the last two are
# ecosystem-wide summaries and are off unless chosen.
NOTIFY = {
    "releases": "Releases of followed resources and publishers",
    "new_resources": "New listings from followed publishers",
    "papers": "Papers on followed topics or by followed authors",
    "hackathons": "New hackathons from followed organisers",
    "deadlines": "Registration and submission deadlines of followed hackathons",
    "activity": "Followed projects newly marked archived or unmaintained",
    "announcements": "Posts on the official blogs of followed publishers",
    "trends": "Fastest-rising projects (GitHub stars, 7 days)",
    "discoveries": "How many resources were released or listed",
}
DEFAULT_NOTIFY = ["releases", "new_resources", "papers", "hackathons", "deadlines", "activity", "announcements"]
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
    secure = ssl.create_default_context()  # checks who the mail server is before the password goes out
    direct = s.smtp_port == 465  # encrypted from the first byte, where 587 starts in the clear and switches
    with (smtplib.SMTP_SSL(s.smtp_host, s.smtp_port, timeout=30, context=secure) if direct
          else smtplib.SMTP(s.smtp_host, s.smtp_port, timeout=30)) as smtp:
        if s.smtp_starttls and not direct:
            smtp.starttls(context=secure)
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
    await send_link(email, token)


async def send_link(email: str, token: str) -> None:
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


def clean_notify(raw: Any) -> list[str]:
    if not isinstance(raw, list):
        return list(DEFAULT_NOTIFY)
    return [k for k in NOTIFY if k in raw]


def view(row: Subscriber) -> dict[str, Any]:
    return {"email": row.email, "follows": clean_follows(row.follows), "frequency": row.frequency,
            "notify": clean_notify(row.notify), "notify_options": NOTIFY,
            "confirmed_at": row.confirmed_at.isoformat() if row.confirmed_at else None,
            "last_sent_at": row.last_sent_at.isoformat() if row.last_sent_at else None,
            "email_enabled": email_configured(), "push_key": _push_key()}


def _push_key() -> str | None:
    from app.intel import push

    return push.public_key() if push.configured() else None


async def update(db: AsyncSession, row: Subscriber, *, follows: Any = None, frequency: str | None = None,
                 notify: Any = None) -> dict:
    if notify is not None:
        row.notify = clean_notify(notify)
    if follows is not None:
        row.follows = clean_follows(follows)
    if frequency is not None:
        if frequency not in ("daily", "weekly", "off"):
            raise ValueError("frequency must be daily, weekly or off")
        row.frequency = frequency
    await db.commit()
    return view(row)


# ------------------------------------------------------------------ digest --
EMPTY_DIGEST = ("releases", "resources", "papers", "hackathons", "deadlines", "activity", "announcements", "trends",
                "discoveries")


async def digest(db: AsyncSession, follows: dict[str, list[str]], since: datetime, limit: int = 20,
                 notify: list[str] | None = None, ahead: timedelta = timedelta(days=8)) -> dict[str, list]:
    """What changed since `since` for these follows. Only recorded facts; nothing is generated."""
    f = clean_follows(follows)
    want = set(clean_notify(notify) if notify is not None else DEFAULT_NOTIFY)
    out: dict[str, list] = {k: [] for k in EMPTY_DIGEST}
    now = _now()
    if "deadlines" in want and (f.get("hackathon") or f.get("organizer")):
        conds = []
        if f.get("hackathon"):
            conds.append(Hackathon.slug.in_(f["hackathon"]))
        if f.get("organizer"):
            conds.append(func.lower(Hackathon.organizer).in_([o.lower() for o in f["organizer"]]))
        rows = (await db.execute(select(Hackathon).where(
            or_(*conds), Hackathon.status == "published", Hackathon.cancelled.is_(False),
            or_(Hackathon.registration_deadline.between(now, now + ahead),
                Hackathon.submission_deadline.between(now, now + ahead))).limit(limit))).scalars()
        for h in rows:
            for kind, when in (("registration", h.registration_deadline), ("submission", h.submission_deadline)):
                if when and now <= when <= now + ahead:
                    out["deadlines"].append({"slug": h.slug, "name": h.name, "kind": kind,
                                             "at": when.isoformat()})
        out["deadlines"].sort(key=lambda d: d["at"])
    if "activity" in want and f.get("resource"):
        rows = (await db.execute(select(R.slug, R.name, R.maintenance_status).where(
            R.slug.in_(f["resource"]), R.maintenance_status.in_(["archived", "unmaintained"]),
            R.updated_at >= since))).all()
        out["activity"] = [{"slug": s_, "name": n, "status": st} for s_, n, st in rows]
    if "announcements" in want and f.get("publisher"):
        from app.intel import announcements

        out["announcements"] = await announcements.since(db, f["publisher"], since, limit)
    if "trends" in want:
        from app.intel import trends

        try:
            movers = await trends.metric_movers(db, "github_stars", 7, limit=5)
        except Exception:  # noqa: BLE001 - needs snapshots (Postgres); an empty section is fine
            movers = []
        out["trends"] = [{"slug": m["slug"], "name": m["name"], "delta": m.get("delta")} for m in movers]
    if "discoveries" in want:
        from app.intel import feed

        c = await feed.counts(db, "day" if now - since <= timedelta(days=1, hours=1) else "week")
        out["discoveries"] = [c] if any(c.values()) else []
    when = func.coalesce(ResourceRelease.published_at, ResourceRelease.discovered_at)
    pubs = [p.lower() for p in f.get("publisher", [])]
    if "releases" in want and (f.get("resource") or pubs):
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
    if "new_resources" in want and pubs:
        rows = (await db.execute(select(R.slug, R.name, R.publisher).where(
            func.lower(R.publisher).in_(pubs), R.hidden.is_(False), R.created_at >= since).limit(limit))).all()
        out["resources"] = [{"slug": s, "name": n, "publisher": p} for s, n, p in rows]
    if "papers" in want and (f.get("topic") or f.get("author")):
        conds = []
        if f.get("topic"):
            conds.append(ResearchPaper.topics.overlap(f["topic"]))
        if f.get("author"):
            conds.append(ResearchPaper.authors.overlap(f["author"]))
        rows = (await db.execute(select(ResearchPaper).where(or_(*conds), ResearchPaper.discovered_at >= since)
                                 .order_by(ResearchPaper.published_at.desc().nullslast()).limit(limit))).scalars()
        out["papers"] = [{"slug": p.slug, "title": p.title, "url": p.url} for p in rows]
    if "hackathons" in want and f.get("organizer"):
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
    if d.get("releases"):
        lines += ["Releases", *[f"- {r['name']} {r['tag']}  {r['url'] or site + '/r/' + r['resource']}"
                                for r in d["releases"]], ""]
    if d.get("resources"):
        lines += ["New from publishers you follow", *[f"- {r['name']} ({r['publisher']})  {site}/r/{r['slug']}"
                                                       for r in d["resources"]], ""]
    if d.get("papers"):
        lines += ["Papers", *[f"- {p['title']}  {site}/research/{p['slug']}" for p in d["papers"]], ""]
    if d.get("hackathons"):
        lines += ["Hackathons", *[f"- {h['name']} ({h['organizer']}"
                                  + (f", submissions close {h['deadline'][:10]}" if h["deadline"] else "")
                                  + f")  {site}/hackathons/{h['slug']}" for h in d["hackathons"]], ""]
    if d.get("deadlines"):
        lines += ["Deadlines coming up", *[f"- {x['name']}: {x['kind']} closes {x['at'][:16].replace('T', ' ')} UTC"
                                           f"  {site}/hackathons/{x['slug']}" for x in d["deadlines"]], ""]
    if d.get("activity"):
        lines += ["Activity", *[f"- {x['name']} is now marked {x['status']}  {site}/r/{x['slug']}"
                                for x in d["activity"]], ""]
    if d.get("announcements"):
        lines += ["From publishers' blogs", *[f"- {a['publisher']}: {a['title']}  {a['url']}" for a in d["announcements"]],
                  ""]
    if d.get("trends"):
        lines += ["Rising this week (GitHub stars gained)",
                  *[f"- {x['name']} (+{int(x['delta'] or 0):,})  {site}/r/{x['slug']}" for x in d["trends"]], ""]
    if d.get("discoveries"):
        c = d["discoveries"][0]
        lines += [f"Across the catalogue: {c.get('released', 0)} released and {c.get('listed', 0)} newly listed.  "
                  f"{site}/new", ""]
    if not lines:
        return None
    return "\n".join(["What changed in what you follow:", "", *lines,
                      f"Change what you follow or stop these emails (sign in by email): {account_url}"])


async def send_digests(db: AsyncSession, limit: int = 500) -> dict[str, int]:
    """Send due digests. Run from cron: `python -m app.catalogue send-digests`."""
    from app.intel import push

    if not email_configured() and not push.configured():
        raise EmailUnavailable("neither email (SMTP_*) nor browser push (VAPID_*) is configured on this server")
    now = _now()
    pushed = 0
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
        ahead = timedelta(days=2) if row.frequency == "daily" else timedelta(days=8)
        body = render(await digest(db, row.follows or {}, since, notify=clean_notify(row.notify), ahead=ahead),
                      f"{site}/account")
        if body is None:
            row.last_sent_at = now
            empty += 1
            continue
        if email_configured():
            await send_email(row.email, "OpenAgentNet: what changed", body)
        n = sum(1 for ln in body.splitlines() if ln.startswith("- "))
        pushed += (await push.notify(db, row, "OpenAgentNet", f"{n} update{'s' if n != 1 else ''} in what you follow",
                                     f"{site}/account"))["sent"]
        row.last_sent_at = now
        sent += 1
        await db.commit()
    await db.commit()
    return {"sent": sent, "nothing_new": empty, "not_due": skipped, "browser_notifications": pushed}
