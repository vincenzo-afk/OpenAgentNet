"""Email accounts of the local preview: the same endpoints and answers as the full server, kept in one file.

With SMTP settings the sign-in link is emailed. Without them nothing can be sent, so the link is handed to the
person directly, but only to a browser on this very computer: whoever sits here owns the file anyway.
"""

from __future__ import annotations

import ipaddress
import json
import os
import secrets
from collections.abc import Callable
from datetime import datetime, timedelta
from pathlib import Path
from typing import Annotated, Any
from urllib.parse import urlsplit

from fastapi import APIRouter, Header, HTTPException, Query, Request, Response, status

from app.api.v1.intel import AccountIn, SignInIn
from app.intel import accounts
from app.local.store import Row, Store, now

TIMES = ("confirmed_at", "last_sent_at", "created_at")
MAX_ACCOUNTS = 1000
Token = Annotated[str | None, Header(alias="X-Account-Token")]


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

    def by_token(self, token: str | None) -> dict[str, Any]:
        wanted = accounts.hash_token(token) if token and len(token) <= 200 else None
        row = next((r for r in self.rows.values() if wanted and secrets.compare_digest(r["token_hash"], wanted)), None)
        if row is None:
            raise HTTPException(status.HTTP_401_UNAUTHORIZED, "sign-in link is invalid or was replaced by a newer one")
        if row["confirmed_at"] is None:
            row["confirmed_at"] = now().isoformat()
            self.save()
        return row


def view(row: dict[str, Any]) -> dict[str, Any]:
    return accounts.view(Row(row, **{k: datetime.fromisoformat(row[k]) for k in TIMES if row.get(k)}))


def on_this_computer(request: Request) -> bool:
    """The caller is here, and the page asking is a local one. A web page elsewhere that points its own name at this
    computer still sends that name as the host."""
    try:
        here = bool(request.client) and ipaddress.ip_address(request.client.host).is_loopback
    except ValueError:
        return False
    names = [urlsplit("//" + request.headers.get("host", "")).hostname]
    if origin := request.headers.get("origin"):
        names.append(urlsplit(origin).hostname)
    if request.headers.get("sec-fetch-site") == "cross-site":
        return False
    return here and all(n in ("localhost", "127.0.0.1", "::1") for n in names)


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

    @router.get("/account-options")
    async def options(request: Request) -> dict[str, bool]:
        return {"email": accounts.email_configured(), "direct": not accounts.email_configured() and on_this_computer(request)}

    @router.post("/submit/account-link", status_code=status.HTTP_202_ACCEPTED)
    async def link(body: SignInIn, request: Request) -> dict[str, str]:
        email = body.email.strip().lower()
        if not accounts.EMAIL_RE.match(email):
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "enter a valid email address")
        by_mail = accounts.email_configured()
        if not by_mail and not on_this_computer(request):
            raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "email is not configured on this server")
        token, row = secrets.token_urlsafe(32), file.rows.get(email)
        if row is None:
            if len(file.rows) >= MAX_ACCOUNTS:
                raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "this preview holds no more accounts")
            row = file.rows[email] = {"email": email, "follows": accounts.clean_follows(body.follows), "frequency": body.frequency or "weekly",
                                      "notify": None, "confirmed_at": None, "last_sent_at": None, "created_at": now().isoformat()}
        row["token_hash"] = accounts.hash_token(token)
        file.save()
        if not by_mail:
            return {"status": "ready", "token": token, "detail": "This preview has no mail server, so here is your link."}
        try:
            await accounts.send_link(email, token)
        except (OSError, accounts.EmailUnavailable) as exc:
            raise HTTPException(status.HTTP_502_BAD_GATEWAY, "the email could not be sent") from exc
        return {"status": "sent", "detail": "If the address is valid, a sign-in link is on its way."}

    @router.get("/account")
    async def get(x_account_token: Token = None) -> dict[str, Any]:
        return view(file.by_token(x_account_token))

    @router.put("/account")
    async def put(body: AccountIn, x_account_token: Token = None) -> dict[str, Any]:
        row = file.by_token(x_account_token)
        if body.notify is not None:
            row["notify"] = accounts.clean_notify(body.notify)
        if body.follows is not None:
            row["follows"] = accounts.clean_follows(body.follows)
        if body.frequency is not None:
            row["frequency"] = body.frequency
        file.save()
        return view(row)

    @router.delete("/account", status_code=status.HTTP_204_NO_CONTENT)
    async def delete(x_account_token: Token = None) -> Response:
        file.rows.pop(file.by_token(x_account_token)["email"])
        file.save()
        return Response(status_code=status.HTTP_204_NO_CONTENT)

    @router.get("/account/digest")
    async def preview(x_account_token: Token = None, days: Annotated[int, Query(ge=1, le=31)] = 7) -> dict[str, Any]:
        row = file.by_token(x_account_token)
        return digest(store(), row["follows"], accounts.clean_notify(row["notify"]), now() - timedelta(days=days))

    return router
