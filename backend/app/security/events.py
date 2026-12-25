"""The security record: rows are only ever added, and each one's hash covers the one before it.

A refusal undoes the request's own changes, so events are saved on their own connection. When an event cannot
be saved, a refusal still stands (and is logged), and a change to permissions, policy or state does not happen.
"""

from __future__ import annotations

import hashlib
import json
import logging
import uuid
from contextvars import ContextVar
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import delete, func, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_session_factory
from app.models.security import SecurityChain, SecurityEvent
from app.security.dlp import redact

logger = logging.getLogger(__name__)
request_id: ContextVar[str | None] = ContextVar("security_request_id", default=None)
HASHED = ("id", "chain", "seq", "at", "actor_type", "actor", "handle", "workspace_id", "target", "target_handle", "operation", "subject",
          "decision", "risk", "code", "reason", "policy_version", "request_id", "task_id", "delegation_id", "detail", "prev_hash")


def session() -> Any:
    """A session of its own. Tests replace this."""
    return get_session_factory()()


def digest(row: Any) -> str:
    values = {k: getattr(row, k) for k in HASHED}
    at = values["at"]
    values["at"] = (at if at.tzinfo else at.replace(tzinfo=UTC)).astimezone(UTC).isoformat()
    values["id"] = str(values["id"])
    return hashlib.sha256(json.dumps(values, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()).hexdigest()


async def _head(db: AsyncSession, chain: str) -> SecurityChain:
    q = select(SecurityChain).where(SecurityChain.chain == chain).with_for_update()
    head = (await db.execute(q)).scalar_one_or_none()
    if head is None:
        try:
            async with db.begin_nested():
                db.add(SecurityChain(chain=chain, seq=0, hash="", first_seq=1, first_prev=""))
        except IntegrityError:  # someone else began this chain just now
            pass
        head = (await db.execute(q)).scalar_one()
    return head


async def add(db: AsyncSession, *, operation: str, decision: str, code: str, reason: str, actor: Any, actor_type: str = "agent",
              risk: str = "low", workspace_id: Any = None, subject: str = "", detail: dict[str, Any] | None = None, policy_version: str = "",
              **more: Any) -> SecurityEvent:
    chain = str(workspace_id) if workspace_id else "platform"
    head = await _head(db, chain)
    row = SecurityEvent(
        id=uuid.uuid4(), chain=chain, seq=head.seq + 1, at=datetime.now(UTC), actor=str(actor), actor_type=actor_type,
        workspace_id=str(workspace_id) if workspace_id else None, operation=operation, subject=redact(subject)[:200], decision=str(decision),
        risk=risk, code=code, reason=redact(reason)[:500], policy_version=policy_version, request_id=request_id.get(), detail=detail or {},
        prev_hash=head.hash, **{k: str(more[k]) if more.get(k) is not None else None for k in ("handle", "target", "target_handle", "task_id", "delegation_id")})
    row.hash = digest(row)
    db.add(row)
    head.seq, head.hash = row.seq, row.hash
    await db.flush()
    return row


async def record(**event: Any) -> str:
    """Save one event now, whatever becomes of the request it belongs to."""
    async with session() as db:
        row = await add(db, **event)
        await db.commit()
        return str(row.id)


async def record_refusal(**event: Any) -> None:
    try:
        await record(**event)
    except Exception:
        logger.exception("A refusal could not be recorded: %s %s", event.get("operation"), event.get("code"))


async def verify(db: AsyncSession, chain: str) -> dict[str, Any]:
    """Read a chain from its start and say whether anything was changed, added or taken out."""
    head = (await db.execute(select(SecurityChain).where(SecurityChain.chain == chain))).scalar_one_or_none()
    if head is None:
        return {"intact": True, "checked": 0}
    seq, prev, checked = head.first_seq - 1, head.first_prev, 0
    while True:
        rows = (await db.execute(select(SecurityEvent).where(SecurityEvent.chain == chain, SecurityEvent.seq > seq)
                                 .order_by(SecurityEvent.seq).limit(500))).scalars().all()
        for row in rows:
            if row.seq != seq + 1 or row.prev_hash != prev or digest(row) != row.hash:
                return {"intact": False, "checked": checked, "broken_at": seq + 1}
            seq, prev, checked = row.seq, row.hash, checked + 1
        if len(rows) < 500:
            break
    ok = seq == head.seq and prev == head.hash
    return {"intact": ok, "checked": checked, **({} if ok else {"broken_at": seq + 1})}


async def forget(db: AsyncSession, days: int) -> int:
    """Remove events older than `days`. The chain remembers where it now begins, so the rest can still be checked."""
    before = datetime.now(UTC) - timedelta(days=days)
    removed = 0
    if db.get_bind().dialect.name == "postgresql":  # the table refuses changes otherwise (migration 035); ends with the transaction
        await db.execute(text("SET LOCAL oan.retention = 'on'"))
    for head in (await db.execute(select(SecurityChain).with_for_update())).scalars().all():
        last = (await db.execute(select(func.max(SecurityEvent.seq)).where(SecurityEvent.chain == head.chain, SecurityEvent.at < before))).scalar()
        if not last:
            continue
        head.first_prev = (await db.execute(select(SecurityEvent.hash).where(SecurityEvent.chain == head.chain, SecurityEvent.seq == last))).scalar_one()
        head.first_seq = last + 1
        removed += (await db.execute(delete(SecurityEvent).where(SecurityEvent.chain == head.chain, SecurityEvent.seq <= last))).rowcount
    await db.flush()
    return removed
