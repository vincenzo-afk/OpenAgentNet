"""Emails about questions that wait for an answer, and about incidents.

The address is the person's own choice, is used for nothing else and is shown to nobody. A mail says how many there are
and where to look, never which agent or why: mail travels and is kept in places this server knows nothing about.
"""

from __future__ import annotations

import hashlib
import hmac
import logging
import secrets
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.intel import accounts
from app.models.security import Approval, Incident, SecurityAlert
from app.security import workspaces

log = logging.getLogger(__name__)
CODE_HOURS = 24
ASK_AGAIN = timedelta(minutes=5)  # between two codes: nobody can fill a stranger's mailbox with them
QUIET = timedelta(minutes=15)  # between two alerts; what happens meanwhile comes with the next one


class TooSoon(ValueError):
    pass


def _now() -> datetime:
    return datetime.now(UTC)


def _aware(at: datetime) -> datetime:
    return at if at.tzinfo else at.replace(tzinfo=UTC)


def _digest(code: str) -> str:
    return hashlib.sha256(code.encode()).hexdigest()


async def deciding(db: AsyncSession, handle: str) -> Any:
    """Questions this person may answer."""
    spaces = [w.id for w, r in await workspaces.mine(db, handle) if "decide" in workspaces.MAY[r]]
    return or_(Approval.handle == handle, Approval.workspace_id.in_(spaces))


async def concerning(db: AsyncSession, handle: str) -> Any:
    """Incidents this person may read."""
    spaces = [w.id for w, r in await workspaces.mine(db, handle) if "audit" in workspaces.MAY[r]]
    return or_(Incident.handle == handle, Incident.workspace_id.in_(spaces))


def view(row: SecurityAlert | None) -> dict[str, Any]:
    return {"available": accounts.email_configured(), "email": row.email if row else None, "confirmed": bool(row and row.confirmed_at),
            "approvals": row.approvals if row else True, "incidents": row.incidents if row else True}


async def choose(db: AsyncSession, handle: str, email: str, approvals: bool, incidents: bool) -> SecurityAlert:
    """Keep the choice. A new address gets a code first, and no alert before that code was typed in."""
    email = email.strip().lower()
    if not accounts.EMAIL_RE.match(email):
        raise ValueError("Enter a valid email address")
    row = await db.get(SecurityAlert, handle, with_for_update=True)
    if row is None:
        row = SecurityAlert(handle=handle, email="", sent_at=_now())
        db.add(row)
    row.approvals, row.incidents = approvals, incidents
    if row.email != email or row.confirmed_at is None:
        if not accounts.email_configured():
            raise accounts.EmailUnavailable("This server cannot send email")
        if row.asked_at and _now() - _aware(row.asked_at) < ASK_AGAIN:
            raise TooSoon("A code was sent a moment ago. Wait five minutes before asking for another")
        code = secrets.token_hex(4)
        row.email, row.confirmed_at, row.code_hash, row.asked_at, row.tries = email, None, _digest(code), _now(), 0
        await accounts.send_email(email, "Your OpenAgentNet code", (
            f"Your code is {code}\n\nType it in under Security, Alerts, to get an email when one of your agents needs an answer from you.\n"
            "It works for a day. If you did not ask for it, ignore this email: nothing more will come.\n"))
    await db.flush()
    return row


async def confirm(db: AsyncSession, handle: str, code: str) -> bool:
    row = await db.get(SecurityAlert, handle, with_for_update=True)
    if row is None or not row.code_hash or row.tries >= 5 or _now() - _aware(row.asked_at) > timedelta(hours=CODE_HOURS):
        return False
    if not hmac.compare_digest(row.code_hash, _digest(code.strip().lower())):
        row.tries += 1
        await db.flush()
        return False
    row.confirmed_at = row.sent_at = _now()
    row.code_hash = None
    await db.flush()
    return True


def _words(questions: int, incidents: int) -> tuple[str, str]:
    site = get_settings().site_url.rstrip("/")
    lines, title = [], []
    if questions:
        title.append(f"{questions} {'question waits' if questions == 1 else 'questions wait'} for your answer")
        lines.append(f"{title[-1]}:\n{site}/security/permissions")
    if incidents:
        title.append(f"{incidents} new {'incident' if incidents == 1 else 'incidents'}")
        lines.append(f"{title[-1]}:\n{site}/security/incidents")
    return " and ".join(title), "\n\n".join(lines) + f"\n\nYou chose to get these emails. Change that at {site}/security/overview\n"


async def send_due(factory: Any) -> None:
    """One email per person for everything since the last one."""
    if not accounts.email_configured():
        return
    async with factory() as db:
        handles = list((await db.execute(select(SecurityAlert.handle).where(SecurityAlert.confirmed_at.is_not(None)))).scalars())
    for handle in handles:
        async with factory() as db:
            row = (await db.execute(select(SecurityAlert).where(SecurityAlert.handle == handle).with_for_update(skip_locked=True))).scalar_one_or_none()
            at = _now()
            if row is None or row.confirmed_at is None or at - _aware(row.sent_at) < QUIET:
                continue
            since, questions, incidents = row.sent_at, 0, 0
            if row.approvals:
                questions = (await db.execute(select(func.count()).select_from(Approval).where(
                    await deciding(db, handle), Approval.status == "pending", Approval.created_at > since, Approval.expires_at > at))).scalar_one()
            if row.incidents:
                incidents = (await db.execute(select(func.count()).select_from(Incident).where(
                    await concerning(db, handle), Incident.created_at > since))).scalar_one()
            if not questions and not incidents:
                continue
            try:
                await accounts.send_email(row.email, *_words(questions, incidents))
            except Exception as exc:  # the next round tries again; the address stays out of the log
                log.warning("An alert could not be sent: %s", exc.__class__.__name__)
                continue
            row.sent_at = at
            await db.commit()
