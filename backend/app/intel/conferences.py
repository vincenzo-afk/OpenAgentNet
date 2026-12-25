"""AI conference dates and submission deadlines.

They come from two open lists that volunteers keep in YAML files, both under the MIT licence:
``ccfddl/ccf-deadlines``, which is updated almost daily, and ``huggingface/ai-deadlines``, which adds topics
and a few more events. Each repository is read as one archive twice a day and held in memory; nothing is
stored. Dates are shown as the lists give them, and every entry links to the conference's own site.
"""

from __future__ import annotations

import asyncio
import io
import logging
import re
import tarfile
import time
from datetime import UTC, date, datetime, timedelta, timezone
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import httpx
import yaml

from app.catalogue.connectors import USER_AGENT, SourceUnavailable
from app.catalogue.identity import slugify

log = logging.getLogger(__name__)
ARCHIVES = {  # least current first: later lists win
    "ai-deadlines": ("https://codeload.github.com/huggingface/ai-deadlines/tar.gz/refs/heads/main",
                     r"/src/data/conferences/[^/]+\.ya?ml$"),
    "ccf-deadlines": ("https://codeload.github.com/ccfddl/ccf-deadlines/tar.gz/refs/heads/main",
                      r"/conference/(AI|CG)/[^/]+\.ya?ml$"),
}
SOURCES = [{"name": "ccf-deadlines", "url": "https://github.com/ccfddl/ccf-deadlines"},
           {"name": "ai-deadlines", "url": "https://github.com/huggingface/ai-deadlines"}]
AREAS = {"AI": "artificial intelligence", "CG": "graphics, vision and multimedia"}
MONTHS = {m: i for i, m in enumerate(("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"), 1)}
FRESH_SECONDS, RETRY_SECONDS = 12 * 3600, 600
MAX_ARCHIVE, MAX_FILE = 30_000_000, 300_000
DUE = {"abstract", "paper", "submission"}  # the deadlines authors must meet to take part
_held: dict[str, Any] = {"items": None, "next": 0.0}
_lock = asyncio.Lock()


def zone(name: Any) -> timezone | ZoneInfo | None:
    """``AoE`` ("anywhere on earth"), ``UTC-8``, ``GMT+02`` or a name such as ``Europe/Paris``."""
    text = {"PST": "UTC-8", "PDT": "UTC-7", "EST": "UTC-5", "EDT": "UTC-4"}.get(str(name or "").strip(), str(name or "").strip())
    if text.lower() in ("aoe", "anywhere on earth"):
        return timezone(timedelta(hours=-12))
    if m := re.fullmatch(r"(?:UTC|GMT)(?:([+-])(\d{1,2})(?::?(\d{2}))?)?", text, re.I):
        sign, hours, minutes = m.groups()
        offset = timedelta(hours=int(hours or 0), minutes=int(minutes or 0))
        return timezone(-offset if sign == "-" else offset) if offset < timedelta(hours=24) else None
    try:
        return ZoneInfo(text) if text else None
    except (ZoneInfoNotFoundError, ValueError):
        return None


def _day(value: Any) -> date | None:
    try:
        return value if type(value) is date else date.fromisoformat(str(value)[:10])
    except ValueError:
        return None


def span(text: Any, year: int) -> tuple[date | None, date | None]:
    """First and last day from wording such as ``August 2-4, 2027`` or ``Nov 29 - Dec 3, 2026``."""
    m = re.search(r"([A-Za-z]{3,9})\.?\s+(\d{1,2})(?!\d)(?:\s*(?:-|–|—|to)\s*(?:([A-Za-z]{3,9})\.?\s+)?(\d{1,2})(?!\d))?", str(text or ""))
    first = MONTHS.get(m.group(1)[:3].lower()) if m else None
    if not m or not first:
        return None, None
    last = MONTHS.get((m.group(3) or m.group(1))[:3].lower()) or first
    try:
        start = date(year, first, int(m.group(2)))
        end = date(year + (last < first), last, int(m.group(4))) if m.group(4) else start
    except ValueError:
        return None, None
    return start, end if end >= start else start


def _deadline(d: dict[str, Any]) -> dict[str, Any] | None:
    try:
        local = datetime.fromisoformat(str(d.get("date")))
    except ValueError:
        return None
    tz = zone(d.get("timezone"))
    at = local.replace(tzinfo=tz).astimezone(UTC) if tz and local.tzinfo is None else None
    kind = str(d.get("type") or "").lower()
    return {"kind": kind, "label": str(d.get("label") or kind.replace("_", " ").capitalize())[:120],
            "date": local.date().isoformat(), "time": local.strftime("%H:%M"), "timezone": str(d.get("timezone") or ""),
            "at": at.isoformat() if at else None}


def from_ccf(group: dict[str, Any]) -> list[dict[str, Any]]:
    """One ``ccf-deadlines`` file holds every year of a conference; bring each into the shape ``parse`` reads."""
    out = []
    for c in group.get("confs") or []:
        year = c.get("year") if isinstance(c, dict) else None
        if not isinstance(year, int):
            continue
        rounds = [t for t in c.get("timeline") or [] if isinstance(t, dict)]
        deadlines = []
        for n, t in enumerate(rounds, 1):
            # A comment on the only round is an aside; with several rounds it says which one this is.
            which = f" ({str(t.get('comment') or f'round {n}').strip()})" if len(rounds) > 1 else ""
            for key, kind, label in (("abstract_deadline", "abstract", "Abstract"), ("deadline", "paper", "Paper submission"),
                                     ("rebuttal_deadline", "rebuttal", "Rebuttal"), ("decision_deadline", "decision", "Decision")):
                if t.get(key):
                    deadlines.append({"type": kind, "label": label + which, "date": t[key], "timezone": c.get("timezone")})
        start, end = span(c.get("date"), year)
        out.append({"title": group.get("title"), "year": year, "id": f"{group.get('title')}-{year}", "link": c.get("link"),
                    "full_name": group.get("description"), "deadlines": deadlines, "date": c.get("date"), "city": c.get("place"),
                    "start": start, "end": end, "tags": [AREAS[group["sub"]]] if group.get("sub") in AREAS else [],
                    "note": rounds[0].get("comment") if len(rounds) == 1 else None})
    return out


def parse(entry: dict[str, Any]) -> dict[str, Any] | None:
    title, year, link = entry.get("title"), entry.get("year"), str(entry.get("link") or "")
    if not title or not isinstance(year, int):
        return None
    listed = entry.get("deadlines") if isinstance(entry.get("deadlines"), list) else []
    if not listed and entry.get("deadline"):  # the older form of the file
        listed = [{"type": "submission", "label": "Submission", "date": entry["deadline"], "timezone": entry.get("timezone")}]
    deadlines = sorted((x for d in listed if isinstance(d, dict) and (x := _deadline(d))), key=lambda x: (x["date"], x["time"]))
    start, end = _day(entry.get("start")), _day(entry.get("end"))
    if start is None:
        start, end = span(entry.get("date"), year)
    plain = re.sub(r"^(IEEE/ACM|ACM/IEEE|IEEE|ACM)\s+", "", str(title))  # the lists differ in naming the society
    note = " ".join(re.sub(r"<[^>]+>", "", str(entry.get("note") or "")).split())
    return {
        "slug": slugify(f"{plain}-{year}"), "name": f"{title} {year}", "year": year,
        "full_name": str(entry.get("full_name") or "")[:300], "url": link if link.startswith(("https://", "http://")) else None,
        "city": entry.get("city"), "country": entry.get("country"), "venue": entry.get("venue"),
        "dates": entry.get("date"), "starts_on": start.isoformat() if start else None,
        "ends_on": (end or start).isoformat() if end or start else None, "deadlines": deadlines,
        "topics": [str(t).replace("-", " ") for t in entry.get("tags") or []][:12], "note": note[:400],
    }


def read_archive(data: bytes, wanted: str) -> list[dict[str, Any]]:
    items: dict[str, dict[str, Any]] = {}
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as tar:  # read in memory, never unpacked to disk
        for member in tar:
            if not member.isfile() or member.size > MAX_FILE or not re.search(wanted, member.name):
                continue
            handle = tar.extractfile(member)
            try:
                entries = yaml.safe_load(handle.read()) if handle else None
            except yaml.YAMLError as exc:
                log.warning("conferences: %s: %s", member.name, exc.__class__.__name__)
                continue
            groups = [e for e in entries if isinstance(e, dict)] if isinstance(entries, list) else []
            for entry in [y for g in groups for y in (from_ccf(g) if "confs" in g else [g])]:
                if item := parse(entry):
                    items[item["slug"]] = item
    return list(items.values())


async def _read(client: httpx.AsyncClient, name: str) -> list[dict[str, Any]]:
    url, wanted = ARCHIVES[name]
    try:
        resp = await client.get(url)
        resp.raise_for_status()
        if len(resp.content) > MAX_ARCHIVE:
            raise ValueError("archive too large")
        return await asyncio.to_thread(read_archive, resp.content, wanted)
    except (httpx.HTTPError, tarfile.TarError, OSError, ValueError) as exc:
        log.warning("conferences: %s: %s", name, exc.__class__.__name__)
        return []


async def load(client: httpx.AsyncClient | None = None) -> list[dict[str, Any]]:
    async with _lock:
        if time.monotonic() < _held["next"] and _held["items"] is not None:
            return _held["items"]
        own = client is None
        client = client or httpx.AsyncClient(timeout=30, headers={"User-Agent": USER_AGENT})
        try:
            lists = await asyncio.gather(*(_read(client, name) for name in ARCHIVES))
        finally:
            if own:
                await client.aclose()
        merged: dict[str, dict[str, Any]] = {}
        for c in (x for rows in lists for x in rows):
            old = merged.get(c["slug"])
            merged[c["slug"]] = c if old is None else {
                **c, "topics": list(dict.fromkeys([*c["topics"], *old["topics"]]))[:12],
                "deadlines": c["deadlines"] or old["deadlines"], "starts_on": c["starts_on"] or old["starts_on"],
                "ends_on": c["ends_on"] or old["ends_on"]}
        if not merged and _held["items"] is None:
            raise SourceUnavailable("the conference lists cannot be reached")
        complete = all(lists)
        if complete or _held["items"] is None:
            _held["items"] = list(merged.values())
        _held["next"] = time.monotonic() + (FRESH_SECONDS if complete else RETRY_SECONDS)
        return _held["items"]


def _open(d: dict[str, Any], now: datetime) -> bool:
    """Without a known time zone the day itself still counts as open."""
    return d["at"] > now.isoformat() if d["at"] else d["date"] >= now.date().isoformat()


def select(items: list[dict[str, Any]], view: str, q: str = "", now: datetime | None = None) -> list[dict[str, Any]]:
    now = now or datetime.now(UTC)
    today, words, out = now.date().isoformat(), q.lower().split(), []
    for c in items:
        text = " ".join(str(c[k] or "") for k in ("name", "full_name", "city", "country", "topics")).lower()
        if not all(w in text for w in words):
            continue
        due = next((d for d in c["deadlines"] if d["kind"] in DUE and _open(d, now)), None)
        over = c["ends_on"] < today if c["ends_on"] else c["year"] < now.year
        if (view == "open" and (not due or over)) or (view == "upcoming" and over) or (
                view == "past" and not over):
            continue
        out.append({**c, "next_deadline": due})
    if view == "open":
        return sorted(out, key=lambda c: (c["next_deadline"]["at"] or c["next_deadline"]["date"], c["name"]))
    return sorted(out, key=lambda c: (c["starts_on"] or f"{c['year']}-12-31", c["name"]), reverse=view == "past")


async def listing(view: str, q: str, page: int, per_page: int = 40) -> dict[str, Any]:
    rows = select(await load(), view, q)
    return {"items": rows[(page - 1) * per_page:page * per_page], "total": len(rows), "page": page, "per_page": per_page,
            "view": view, "sources": SOURCES}
