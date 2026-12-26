"""Emails about questions that wait for an answer, and about incidents.

They go to the address the person confirmed at Clerk, which is asked for at that moment and not kept. A mail says how many
there are and where to look, never which agent or why: mail travels and is kept in places this server knows nothing about.
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import clerk
from app.core.config import get_settings
from app.intel import accounts
from app.models.profile import Profile
from app.models.security import Approval, Incident, SecurityAlert
from app.security import workspaces

log = logging.getLogger(__name__)
QUIET = timedelta(minutes=15)  # between two alerts; what happens meanwhile comes with the next one


def _now() -> datetime:
    return datetime.now(UTC)


def _aware(at: datetime) -> datetime:
    return at if at.tzinfo else at.replace(tzinfo=UTC)


async def deciding(db: AsyncSession, handle: str) -> Any:
    """Questions this person may answer."""
    spaces = [w.id for w, r in await workspaces.mine(db, handle) if "decide" in workspaces.MAY[r]]
    return or_(Approval.handle == handle, Approval.workspace_id.in_(spaces))


async def concerning(db: AsyncSession, handle: str) -> Any:
    """Incidents this person may read."""
    spaces = [w.id for w, r in await workspaces.mine(db, handle) if "audit" in workspaces.MAY[r]]
    return or_(Incident.handle == handle, Incident.workspace_id.in_(spaces))


def view(row: SecurityAlert | None) -> dict[str, Any]:
    return {"available": accounts.email_configured(), "on": row is not None, "approvals": row.approvals if row else True, "incidents": row.incidents if row else True}


async def choose(db: AsyncSession, handle: str, approvals: bool, incidents: bool) -> SecurityAlert:
    if not accounts.email_configured():
        raise accounts.EmailUnavailable("This server cannot send email")
    row = await db.get(SecurityAlert, handle, with_for_update=True)
    if row is None:
        row = SecurityAlert(handle=handle, sent_at=_now())
        db.add(row)
    row.approvals, row.incidents = approvals, incidents
    await db.flush()
    return row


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
        handles = list((await db.execute(select(SecurityAlert.handle))).scalars())
    for handle in handles:
        async with factory() as db:
            row = (await db.execute(select(SecurityAlert).where(SecurityAlert.handle == handle).with_for_update(skip_locked=True))).scalar_one_or_none()
            at = _now()
            if row is None or at - _aware(row.sent_at) < QUIET:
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
                to = await clerk.email_of((await db.execute(select(Profile.clerk_id).where(Profile.handle == handle))).scalar_one())
                if to is None:  # no confirmed address: nothing to send to, and the next round looks again
                    continue
                await accounts.send_email(to, *_words(questions, incidents))
            except clerk.Gone:
                await db.delete(row)
                await db.commit()
                continue
            except Exception as exc:  # the next round tries again; the address stays out of the log
                log.warning("An alert could not be sent: %s", exc.__class__.__name__)
                continue
            row.sent_at = at
            await db.commit()
