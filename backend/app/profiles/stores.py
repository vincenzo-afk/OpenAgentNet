"""Where profiles are kept: PostgreSQL for the full server, one file for the local preview.

Both speak in plain dicts. A profile has handle, name, bio, links, interests, chat_key, hidden, reports
and created_at; an entry has id, handle, kind, name, summary, url, repo, tags, agent_id and created_at.
"""

from __future__ import annotations

import json
import os
import uuid
from datetime import UTC, datetime
from difflib import SequenceMatcher
from pathlib import Path
from typing import Any

from sqlalchemy import and_, case, delete, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.agent import Agent
from app.models.profile import Profile, ProfileEntry
from app.profiles.rules import MAX_ENTRIES, MAX_REPORTS, NETWORK

Doc = dict[str, Any]
NEAR = 0.45  # how alike a name must be to show up for a misspelled one


class Refused(Exception):
    """A change that cannot be made, with the reason in words for the person."""


def _same(a: str | None, b: str | None) -> bool:
    return bool(a and b) and a.rstrip("/").lower() == b.rstrip("/").lower()


def _check_new(mine: list[Doc], entry: Doc, skip: str = "") -> None:
    if not skip and len(mine) >= MAX_ENTRIES:
        raise Refused(f"A profile can hold {MAX_ENTRIES} entries. Remove one first.")
    if any(e["id"] != skip and _same(e["url"], entry["url"]) for e in mine):
        raise Refused("You already published this address.")


class SqlStore:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    @staticmethod
    def _p(r: Profile) -> Doc:
        return {"handle": r.handle, "name": r.name, "bio": r.bio, "links": r.links, "interests": r.interests, "chat_key": r.chat_key,
                "hidden": r.hidden, "suspended": r.suspended, "reports": r.reports, "created_at": r.created_at.isoformat()}

    @staticmethod
    def _e(r: ProfileEntry) -> Doc:
        return {"id": str(r.id), "handle": r.handle, "kind": r.kind, "name": r.name, "summary": r.summary, "url": r.url, "repo": r.repo,
                "tags": r.tags, "agent_id": str(r.agent_id) if r.agent_id else None, "created_at": r.created_at.isoformat()}

    async def _row(self, handle: str, lock: bool = False) -> Profile | None:
        q = select(Profile).where(Profile.handle == handle)
        return (await self.db.execute(q.with_for_update() if lock else q)).scalar_one_or_none()

    async def create(self, doc: Doc, clerk_id: str) -> Doc:
        row = Profile(**doc, clerk_id=clerk_id)
        try:
            async with self.db.begin_nested():
                self.db.add(row)
        except IntegrityError as exc:
            raise Refused("You already have a profile." if await self.by_clerk(clerk_id) else "This name is taken.") from exc
        return self._p(row)

    async def get(self, handle: str) -> Doc | None:
        row = await self._row(handle)
        return self._p(row) if row else None

    async def by_clerk(self, clerk_id: str) -> Doc | None:
        row = (await self.db.execute(select(Profile).where(Profile.clerk_id == clerk_id))).scalar_one_or_none()
        return self._p(row) if row else None

    async def update(self, handle: str, changes: Doc) -> Doc:
        row = await self._row(handle, lock=True)
        if row is None:
            raise Refused("This profile no longer exists.")
        for k, v in changes.items():
            setattr(row, k, v)
        await self.db.flush()
        return self._p(row)

    async def remove(self, handle: str) -> None:
        await self.db.execute(delete(Profile).where(Profile.handle == handle))

    async def report(self, handle: str, reason: str) -> None:
        row = await self._row(handle, lock=True)
        if row is not None and len(row.reports) < MAX_REPORTS:
            row.reports = [*row.reports, reason]
            await self.db.flush()

    async def reported(self) -> list[Doc]:
        q = select(Profile).where(or_(Profile.hidden, func.jsonb_array_length(Profile.reports) > 0)).order_by(Profile.created_at.desc())
        return [self._p(r) for r in (await self.db.execute(q.limit(200))).scalars()]

    async def people(self, q: str, limit: int, offset: int) -> tuple[list[Doc], int]:
        conds, first, q = [Profile.hidden.is_(False)], [], " ".join(q.lower().split())
        if q:
            names = (func.lower(Profile.handle), func.lower(Profile.name))
            fits = and_(*(or_(*(c.contains(w, autoescape=True) for c in (*names, func.lower(Profile.bio)))) for w in q.split()))
            near = func.greatest(*(func.word_similarity(q, c) for c in names))
            conds.append(or_(fits, near >= NEAR) if len(q) > 2 else fits)
            first = [case((or_(*(c.startswith(q, autoescape=True) for c in names)), 0), (or_(*(c.contains(q, autoescape=True) for c in names)), 1), else_=2), near.desc()]
        n = (await self.db.execute(select(func.count()).select_from(Profile).where(*conds))).scalar_one()
        rows = (await self.db.execute(select(Profile).where(*conds).order_by(*first, Profile.created_at.desc(), Profile.handle)
                                      .limit(limit).offset(offset))).scalars().all()
        shown = [r.handle for r in rows]
        counts = dict((await self.db.execute(self._visible(select(ProfileEntry.handle, func.count()))
                                             .where(ProfileEntry.handle.in_(shown)).group_by(ProfileEntry.handle))).all())
        return [{**self._p(r), "entries": counts.get(r.handle, 0)} for r in rows], n

    @staticmethod
    def _visible(q):
        """Entries of shown profiles, without network agents that were suspended or removed."""
        return (q.join(Profile, Profile.handle == ProfileEntry.handle).outerjoin(Agent, Agent.id == ProfileEntry.agent_id)
                .where(Profile.hidden.is_(False), or_(ProfileEntry.agent_id.is_(None),
                                                      (Agent.deleted_at.is_(None)) & (Agent.status.in_(("active", "inactive"))))))

    async def entries(self, *, handles: list[str] | None = None, q: str = "", kind: str | None = None,
                      limit: int = 24, offset: int = 0) -> tuple[list[Doc], int]:
        conds = []
        if handles is not None:
            conds.append(ProfileEntry.handle.in_(handles))
        if kind:
            conds.append(ProfileEntry.kind == kind)
        for w in q.lower().split():
            conds.append(or_(*(func.lower(c).contains(w, autoescape=True) for c in (ProfileEntry.name, ProfileEntry.summary))))
        n = (await self.db.execute(self._visible(select(func.count()).select_from(ProfileEntry)).where(*conds))).scalar_one()
        rows = await self.db.execute(self._visible(select(ProfileEntry, Profile.name)).where(*conds)
                                     .order_by(ProfileEntry.created_at.desc(), ProfileEntry.id).limit(limit).offset(offset))
        return [{**self._e(e), "by": by} for e, by in rows], n

    async def entry(self, entry_id: str) -> Doc | None:
        row = (await self.db.execute(self._visible(select(ProfileEntry, Profile.name)).where(ProfileEntry.id == uuid.UUID(entry_id)))).first()
        return {**self._e(row[0]), "by": row[1]} if row else None

    async def own(self, handle: str) -> list[Doc]:
        q = select(ProfileEntry).where(ProfileEntry.handle == handle).order_by(ProfileEntry.created_at.desc(), ProfileEntry.id)
        return [self._e(r) for r in (await self.db.execute(q)).scalars()]

    async def add(self, handle: str, entry: Doc) -> Doc:
        await self._row(handle, lock=True)  # two at once must not both pass the limit
        _check_new(await self.own(handle), entry)
        row = ProfileEntry(handle=handle, **entry)
        self.db.add(row)
        await self.db.flush()
        return self._e(row)

    async def _entry(self, handle: str, entry_id: str) -> ProfileEntry:
        q = select(ProfileEntry).where(ProfileEntry.handle == handle, ProfileEntry.id == uuid.UUID(entry_id))
        row = (await self.db.execute(q)).scalar_one_or_none()
        if row is None:
            raise Refused("This entry no longer exists.")
        return row

    async def change(self, handle: str, entry_id: str, entry: Doc) -> Doc:
        row = await self._entry(handle, entry_id)
        if row.agent_id:
            raise Refused("A network agent is changed in the hub, not here.")
        _check_new(await self.own(handle), entry, skip=str(row.id))
        for k, v in entry.items():
            setattr(row, k, v)
        await self.db.flush()
        return self._e(row)

    async def drop(self, handle: str, entry_id: str) -> None:
        await self.db.delete(await self._entry(handle, entry_id))
        await self.db.flush()

    async def link_agent(self, handle: str, agent_id: uuid.UUID) -> Doc:
        """Put a network agent on a profile. The caller has shown they hold the agent's own token."""
        agent = await self.db.get(Agent, agent_id)
        if agent is None or agent.deleted_at is not None or agent.status not in ("active", "inactive"):
            raise Refused("This agent is not on the network.")
        await self._row(handle, lock=True)
        await self.db.execute(delete(ProfileEntry).where(ProfileEntry.agent_id == agent_id))  # it moves from an earlier profile
        mine = await self.own(handle)
        if len(mine) >= MAX_ENTRIES:
            raise Refused(f"A profile can hold {MAX_ENTRIES} entries. Remove one first.")
        row = ProfileEntry(handle=handle, kind=NETWORK, name=(agent.display_name or agent.name)[:100], summary=(agent.description or "")[:300],
                           tags=list(agent.tags or [])[:8], agent_id=agent_id)
        self.db.add(row)
        await self.db.flush()
        return self._e(row)


class FileStore:
    """Profiles of the local preview, in one JSON file next to the gathered catalogue."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self._data: dict[str, Any] | None = None

    @property
    def data(self) -> dict[str, Any]:
        if self._data is None:
            self._data = json.loads(self.path.read_text(encoding="utf-8")) if self.path.exists() else {"profiles": {}, "entries": []}
        return self._data

    def _save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.data, ensure_ascii=False, indent=1), encoding="utf-8")
        os.replace(tmp, self.path)

    @staticmethod
    def _p(p: Doc) -> Doc:
        return {"chat_key": None, **{k: v for k, v in p.items() if k not in ("clerk_id", "key_hash")}}

    async def create(self, doc: Doc, clerk_id: str) -> Doc:
        if doc["handle"] in self.data["profiles"]:
            raise Refused("This name is taken.")
        if await self.by_clerk(clerk_id):
            raise Refused("You already have a profile.")
        p = {"bio": "", "links": [], "interests": [], **doc, "hidden": False, "reports": [], "clerk_id": clerk_id,
             "created_at": datetime.now(UTC).isoformat()}
        self.data["profiles"][doc["handle"]] = p
        self._save()
        return self._p(p)

    async def get(self, handle: str) -> Doc | None:
        p = self.data["profiles"].get(handle)
        return self._p(p) if p else None

    async def by_clerk(self, clerk_id: str) -> Doc | None:
        return next((self._p(p) for p in self.data["profiles"].values() if p.get("clerk_id") == clerk_id), None)

    async def update(self, handle: str, changes: Doc) -> Doc:
        self.data["profiles"][handle].update(changes)
        self._save()
        return self._p(self.data["profiles"][handle])

    async def remove(self, handle: str) -> None:
        self.data["profiles"].pop(handle, None)
        self.data["entries"] = [e for e in self.data["entries"] if e["handle"] != handle]
        self._save()

    async def report(self, handle: str, reason: str) -> None:
        reports = self.data["profiles"][handle]["reports"]
        if len(reports) < MAX_REPORTS:
            reports.append(reason)
            self._save()

    async def reported(self) -> list[Doc]:
        return [self._p(p) for p in self.data["profiles"].values() if p["hidden"] or p["reports"]]

    async def people(self, q: str, limit: int, offset: int) -> tuple[list[Doc], int]:
        q = " ".join(q.lower().split())

        def near(p: Doc) -> float:
            """How alike the start of a name and the typed letters are."""
            return max(SequenceMatcher(None, q, w[:len(q)]).ratio() for k in ("handle", "name") for w in (p[k].lower(), *p[k].lower().split()))

        found = [p for p in self.data["profiles"].values() if not p["hidden"]
                 and (all(any(w in p[k].lower() for k in ("handle", "name", "bio")) for w in q.split()) or (len(q) > 2 and near(p) >= 0.7))]
        found.sort(key=lambda p: p["created_at"], reverse=True)
        if q:
            found.sort(key=lambda p: (min(0 if p[k].lower().startswith(q) else 1 if q in p[k].lower() else 2 for k in ("handle", "name")), -near(p)))
        return [{**self._p(p), "entries": sum(e["handle"] == p["handle"] for e in self.data["entries"])}
                for p in found[offset:offset + limit]], len(found)

    async def entries(self, *, handles: list[str] | None = None, q: str = "", kind: str | None = None,
                      limit: int = 24, offset: int = 0) -> tuple[list[Doc], int]:
        people, words = self.data["profiles"], q.lower().split()
        found = [e for e in self.data["entries"]
                 if not people[e["handle"]]["hidden"] and (handles is None or e["handle"] in handles) and (not kind or e["kind"] == kind)
                 and all(w in e["name"].lower() or w in e["summary"].lower() for w in words)]
        found.sort(key=lambda e: e["created_at"], reverse=True)
        return [{**e, "by": people[e["handle"]]["name"]} for e in found[offset:offset + limit]], len(found)

    async def entry(self, entry_id: str) -> Doc | None:
        e = next((e for e in self.data["entries"] if e["id"] == entry_id), None)
        who = self.data["profiles"][e["handle"]] if e else None
        return {**e, "by": who["name"]} if who and not who["hidden"] else None

    async def own(self, handle: str) -> list[Doc]:
        return sorted(({**e} for e in self.data["entries"] if e["handle"] == handle), key=lambda e: e["created_at"], reverse=True)

    async def add(self, handle: str, entry: Doc) -> Doc:
        _check_new(await self.own(handle), entry)
        e = {"id": str(uuid.uuid4()), "handle": handle, **entry, "agent_id": None, "created_at": datetime.now(UTC).isoformat()}
        self.data["entries"].append(e)
        self._save()
        return e

    def _entry(self, handle: str, entry_id: str) -> Doc:
        e = next((e for e in self.data["entries"] if e["id"] == entry_id and e["handle"] == handle), None)
        if e is None:
            raise Refused("This entry no longer exists.")
        return e

    async def change(self, handle: str, entry_id: str, entry: Doc) -> Doc:
        e = self._entry(handle, entry_id)
        _check_new(await self.own(handle), entry, skip=entry_id)
        e.update(entry)
        self._save()
        return e

    async def drop(self, handle: str, entry_id: str) -> None:
        self.data["entries"].remove(self._entry(handle, entry_id))
        self._save()
