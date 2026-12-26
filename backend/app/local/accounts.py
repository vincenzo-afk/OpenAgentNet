"""What people follow, for the local preview: the same endpoints and answers as the full server, kept in one file under
Clerk's id of the person."""

from __future__ import annotations

import json
import os
from collections.abc import Callable
from datetime import datetime, timedelta
from pathlib import Path
from typing import Annotated, Any

from fastapi import APIRouter, Query, Response, status

from app.api.v1.intel import AccountIn
from app.core.clerk import InPerson, SignedIn
from app.intel import accounts
from app.local.store import Row, Store, now

TIMES = ("last_sent_at", "created_at")


class AccountFile:
    def __init__(self, path: Path) -> None:
        self.path = path
        self._rows: dict[str, dict[str, Any]] | None = None

    @property
    def rows(self) -> dict[str, dict[str, Any]]:
        if self._rows is None:
            self._rows = json.loads(self.path.read_text(encoding="utf-8")) if self.path.exists() else {}
        return self._rows

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        with os.fdopen(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w", encoding="utf-8") as f:
            json.dump(self.rows, f, ensure_ascii=False, indent=1)
        os.replace(tmp, self.path)

    def of(self, clerk_id: str) -> dict[str, Any]:
        """What this person chose, or the defaults. Those are only kept once something is changed."""
        return self.rows.get(clerk_id) or {"follows": {}, "frequency": "weekly", "notify": None, "last_sent_at": None, "created_at": now().isoformat()}


def view(row: dict[str, Any]) -> dict[str, Any]:
    return accounts.view(Row(row, **{k: datetime.fromisoformat(row[k]) for k in TIMES if row.get(k)}))


def digest(store: Store, follows: dict[str, list[str]], notify: list[str], since: datetime, limit: int = 20) -> dict[str, list]:
    """What changed for these follows, from the lists this preview keeps."""
    f, want = accounts.clean_follows(follows), set(notify)
    out: dict[str, list] = {k: [] for k in accounts.EMPTY_DIGEST}
    names = {p.lower() for p in f.get("publisher", [])}
    organisers, events = {o.lower() for o in f.get("organizer", [])}, set(f.get("hackathon", []))
    slugs, at = set(f.get("resource", [])), now()

    def newest(rows: Any, key: str) -> list[Row]:
        return sorted(rows, key=lambda r: r[key] or since, reverse=True)[:limit]

    if "releases" in want and (slugs or names):
        ours = {s for s in slugs if s in store.resources} | {
            r.slug for r in (store.resources.values() if names else ()) if (r.publisher or "").lower() in names}
        out["releases"] = [{"resource": r.slug, "name": store.resources[r.slug].name, "tag": r.tag, "url": r.url,
                            "published_at": r.published_at.isoformat() if r.published_at else None}
                           for r in newest((r for r in store.releases.values() if r.slug in ours and (r.published_at or since) > since), "published_at")]
    if "new_resources" in want and names:
        out["resources"] = [{"slug": r.slug, "name": r.name, "publisher": r.publisher} for r in newest(
            (r for r in store.resources.values() if (r.publisher or "").lower() in names and r.created_at >= since), "created_at")]
    if "papers" in want and (f.get("topic") or f.get("author")):
        topics, authors = set(f.get("topic", [])), set(f.get("author", []))
        out["papers"] = [{"slug": p.slug, "title": p.title, "url": p.url} for p in newest(
            (p for p in store.papers.values() if (topics & set(p.topics or ()) or authors & set(p.authors or ()))
             and (p.published_at or since) > since), "published_at")]
    if "activity" in want:
        out["activity"] = [{"slug": s, "name": r.name, "status": r.maintenance_status} for s in f.get("resource", [])
                           if (r := store.resources.get(s)) and r.maintenance_status in ("archived", "unmaintained")
                           and r.updated_at and r.updated_at >= since][:limit]
    if "announcements" in want and names:
        out["announcements"] = [{"publisher": a.publisher, "title": a.title, "url": a.url} for a in newest(
            (a for a in store.news.values() if (a.publisher or "").lower() in names and (a.published_at or since) > since), "published_at")]
    shown = [h for h in store.events.values() if h.status == "published" and not h.cancelled]
    if "hackathons" in want and organisers:
        out["hackathons"] = [{"slug": h.slug, "name": h.name, "organizer": h.organizer,
                              "deadline": h.submission_deadline.isoformat() if h.submission_deadline else None}
                             for h in shown if (h.organizer or "").lower() in organisers and h.discovered_at and h.discovered_at >= since][:limit]
    if "deadlines" in want:
        for h in shown:
            if h.slug in events or (h.organizer or "").lower() in organisers:
                out["deadlines"] += [{"slug": h.slug, "name": h.name, "kind": kind, "at": when.isoformat()} for kind, when in (
                    ("registration", h.registration_deadline), ("submission", h.submission_deadline)) if when and at <= when <= at + timedelta(days=8)]
        out["deadlines"].sort(key=lambda d: d["at"])
    return out


def make_router(file: AccountFile, store: Callable[[], Store]) -> APIRouter:
    router = APIRouter(prefix="/v1/intel")

    @router.get("/account")
    async def get(caller: SignedIn) -> dict[str, Any]:
        return view(file.of(caller.id))

    @router.put("/account")
    async def put(body: AccountIn, caller: SignedIn) -> dict[str, Any]:
        row = file.rows[caller.id] = file.of(caller.id)
        if body.notify is not None:
            row["notify"] = accounts.clean_notify(body.notify)
        if body.follows is not None:
            row["follows"] = accounts.clean_follows(body.follows)
        if body.frequency is not None:
            row["frequency"] = body.frequency
        file.save()
        return view(row)

    @router.delete("/account", status_code=status.HTTP_204_NO_CONTENT)
    async def delete(caller: InPerson) -> Response:
        if file.rows.pop(caller.id, None):
            file.save()
        return Response(status_code=status.HTTP_204_NO_CONTENT)

    @router.get("/account/digest")
    async def preview(caller: SignedIn, days: Annotated[int, Query(ge=1, le=31)] = 7) -> dict[str, Any]:
        row = file.of(caller.id)
        return digest(store(), row["follows"], accounts.clean_notify(row["notify"]), now() - timedelta(days=days))

    return router
