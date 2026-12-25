"""Where a memory came from decides how far it is believed. Reading it, however often, never changes that."""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.memory import MemoryObject, MemoryPermission
from app.models.security import MemoryVersion
from app.models.team import Team, TeamMember
from app.security import engine, events
from app.security.rules import Decision, Facts, Verdict, alive, deny, inside

OWN = frozenset({"agent"})  # its own notes; everything else came from somewhere else
ORIGINS = ("agent", "message", "web", "document", "tool", "import")
# trust: "own" its own words · "unverified" from outside · "pending" waits for the owner · "verified" a person checked it · "rejected"
READABLE = frozenset({"own", "unverified", "verified"})


def _apart(a: Facts, b: Facts) -> bool:
    return not inside(a, b) and any(x.workspace_id and x.policy.memory.cross_workspace_access == "deny" for x in (a, b))


async def write(db: AsyncSession, writer: uuid.UUID, origin: str, data: Any, ephemeral: bool, before: MemoryObject | None = None) -> tuple[Facts, str]:
    """The trust the new content gets. An agent cannot say "verified": only a person can."""
    if origin not in ORIGINS:
        raise ValueError(f"origin must be one of {', '.join(ORIGINS)}")
    a = await engine.check_acting(db, writer, "memory.write")
    scan, found = await engine.inspect(data)
    foreign = before is not None and before.owner_agent_id != writer
    trust = "own" if origin in OWN and not foreign else "unverified"
    # Text that reads like orders is held back even when the agent says it wrote it itself: that is how poisoning works.
    if a.handle and not ephemeral and a.policy.memory.persistent_external_memory_requires_approval and (trust == "unverified" or scan.suspicious):
        trust = "pending"
    elif scan.suspicious:
        trust = "unverified"
    if trust != "own" or found.secrets:
        await events.record(operation="memory.write", subject=before.key if before else "", actor=a.id, handle=a.handle, workspace_id=a.workspace_id, target=before.owner_agent_id if before else a.id,
                            target_handle=a.handle, decision=Decision.RESTRICT if trust == "pending" else Decision.ALLOW, code=f"memory-{trust}",
                            reason={"pending": "Kept aside until the owner has looked at it.", "unverified": "Kept, marked as not checked."}.get(trust, "Contains what looks like a secret."),
                            risk="medium", policy_version=a.policy_version, detail={**engine._detail(scan, found), "origin": origin})
    return a, trust


async def may_share(db: AsyncSession, owner: Facts, grantee: uuid.UUID) -> None:
    b = (await engine.facts(db, (grantee,))).get(grantee)
    v = alive(b)
    if b is not None and v.ok and _apart(owner, b):
        v = deny("not-yours", "Memory is not shared outside the workspace.", "high")
    await engine.settle(db, [v], owner, b, "memory.share", "", "")


async def can(db: AsyncSession, reader_id: uuid.UUID, m: MemoryObject, write: bool = False) -> bool:
    """Asked on every access, so leaving a team or a workspace counts at once."""
    known = await engine.facts(db, (reader_id, m.owner_agent_id))
    reader, owner = known.get(reader_id), known.get(m.owner_agent_id)
    if reader is None or owner is None or not alive(reader).ok:
        return False
    if reader_id == m.owner_agent_id:
        return True
    team = (select(TeamMember.team_id).join(Team, Team.id == TeamMember.team_id).where(TeamMember.agent_id == reader_id, Team.status == "active"))
    held = set((await db.execute(select(MemoryPermission.permission).where(
        MemoryPermission.memory_id == m.id, (MemoryPermission.grantee_agent_id == reader_id) | MemoryPermission.team_id.in_(team)))).scalars())
    allowed = bool(held) and not _apart(reader, owner) and m.trust in READABLE
    if write:  # someone from outside never changes a memory, whatever was granted
        allowed = allowed and "read_write" in held and inside(reader, owner)
    if not allowed:
        v: Verdict = deny("not-yours", "This memory belongs to another agent.")
        await events.record_refusal(operation="memory.write" if write else "memory.read", actor=reader.id, handle=reader.handle, workspace_id=reader.workspace_id,
                                    target=owner.id, target_handle=owner.handle, decision=v.decision, code=v.code, reason=v.reason, risk=v.risk, policy_version=reader.policy_version)
        from app.security import response

        await response.watch(reader, v.code)
    return allowed


async def keep(db: AsyncSession, m: MemoryObject) -> None:
    """Put the present content aside before it changes."""
    if await db.get(MemoryVersion, (m.id, m.version)) is None:
        db.add(MemoryVersion(memory_id=m.id, version=m.version, data=m.data, origin=m.origin, trust=m.trust, source_agent_id=m.source_agent_id))
        await db.flush()


async def judge(db: AsyncSession, m: MemoryObject, handle: str, good: bool) -> None:
    m.trust, m.verified_by = ("verified", handle) if good else ("rejected", None)
    await db.flush()
    await _changed(m, handle, "memory.verify" if good else "memory.reject", "A person checked this." if good else "A person turned this down.")


async def back(db: AsyncSession, m: MemoryObject, handle: str, version: int) -> None:
    old = await db.get(MemoryVersion, (m.id, version))
    if old is None:
        raise LookupError("There is no such version")
    await keep(db, m)
    m.data, m.origin, m.trust, m.source_agent_id, m.verified_by, m.embedding = old.data, old.origin, old.trust, old.source_agent_id, None, None
    m.version += 1
    await db.flush()
    await _changed(m, handle, "memory.rollback", f"Back to version {version}.")


async def _changed(m: MemoryObject, handle: str, operation: str, reason: str) -> None:
    await events.record(operation=operation, subject=m.key, actor=handle, actor_type="person", handle=handle, target=m.id, target_handle=handle,
                        decision=Decision.ALLOW, code="changed", reason=reason, risk="medium")


async def gone(db: AsyncSession, m: MemoryObject) -> None:
    """A deletion leaves a trace: that it happened, not what it said."""
    a = await engine.check_acting(db, m.owner_agent_id, "memory.delete")
    await events.record(operation="memory.delete", subject=m.key, actor=a.id, handle=a.handle, workspace_id=a.workspace_id, target=m.id, target_handle=a.handle,
                        decision=Decision.ALLOW, code="changed", reason=f"Deleted at version {m.version}.", policy_version=a.policy_version)
