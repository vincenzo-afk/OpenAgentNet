"""A read-only archive of listings beside the database: millions of short entries in one SQLite file.

A free database holds half a gigabyte. The archive carries what does not fit there: skills, MCP servers, apps, models
and datasets from openly licensed collections, and the rest of what we gathered ourselves. ``scripts/build_archive.py``
makes it (every week, on GitHub), ``python -m app.catalogue.archive`` fetches it. Lists show the entries of the
database first and go on with these. Without the file everything works as before.

Rows lie in the order they are shown in, kind by kind, so a page is read by its row numbers and nothing is sorted.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import sqlite3
import threading
import zlib
from collections.abc import Iterable, Iterator
from functools import lru_cache
from pathlib import Path
from typing import Any

from app.catalogue.identity import fold, slugify
from app.catalogue.taxonomy import BY_SLUG

RELEASE = "https://github.com/vincenzo-afk/OpenAgentNet/releases/download/archive/archive.db.gz"
HUGGING_FACE = "https://huggingface.co/"

# How an entry of each collection is linked. OWN rows carry their addresses themselves.
OWN = "own"
TREE = "https://github.com/{0}/{1}/tree/HEAD/{2}"
SOURCES = (OWN, "gitskills", "skills-2m", "mcptoplist", "huggingface-spaces", "huggingface", "huggingface-datasets", "plugins-atlas")
KINDS = tuple(sorted(BY_SLUG))
SEP = "\x1f"
# Shared beginnings and endings: short texts hardly shrink without a common vocabulary.
VOCABULARY = (
    " This skill should be used when the user asks to Use this skill when working with Use when the user wants to create, review, build, manage, "
    "generate, analyze, write, test, debug, deploy, optimize, implement and configure code, documents, APIs, databases, tests, workflows, projects. "
    "Guide for best practices for Provides comprehensive guidance on Expert in Automate Triggers on Trigger when Helps with Claude Code agent agents skill "
    "development, documentation, integration, security, performance, architecture, frontend, backend, React, TypeScript, Python, GitHub, "
    "An app on Hugging Face. text-generation image-text-to-text automatic-speech-recognition text-to-image transformers diffusers safetensors gguf "
    "dataset for model MCP server https://github.com/ SKILL.md .claude/skills/ .agents/skills/ plugins/ skills/"
).encode()


def pack(*parts: str | None) -> bytes:
    c = zlib.compressobj(9, zlib.DEFLATED, -15, zdict=VOCABULARY)
    return c.compress(SEP.join(p or "" for p in parts).encode()) + c.flush()


def unpack(blob: bytes) -> list[str]:
    d = zlib.decompressobj(-15, zdict=VOCABULARY)
    return (d.decompress(blob) + d.flush()).decode("utf-8", "replace").split(SEP)


def key_of(source: str, ref: str) -> int:
    """Stays the same from one build to the next, so links to an entry keep working."""
    return int.from_bytes(hashlib.sha256(f"{source}:{ref}".encode()).digest()[:6], "big")


def _slug(name: str, key: int) -> str:
    return f"{slugify(name)[:60].strip('-') or 'entry'}--{key:012x}"


# ----------------------------------------------------------------- making one --
def write(target: Path, rows: Iterable[tuple[str, str, int, str, str, str | None, str, tuple[str | None, ...]]], about: dict[str, Any]) -> dict[str, int]:
    """``rows``: kind, source, count, name, ref, publisher, summary, more. Sorted by kind, own entries first, best first."""
    target.unlink(missing_ok=True)
    db = sqlite3.connect(target)
    db.executescript("""
        PRAGMA page_size=8192; PRAGMA journal_mode=OFF; PRAGMA synchronous=OFF;
        CREATE TABLE about (name TEXT PRIMARY KEY, value TEXT);
        CREATE TABLE span (kind INTEGER, own INTEGER, first INTEGER, last INTEGER);
        CREATE TABLE entry (id INTEGER PRIMARY KEY, code INTEGER, source INTEGER, count INTEGER, doc BLOB);
        CREATE VIRTUAL TABLE words USING fts5(t, content='', columnsize=0, detail=none, tokenize='porter unicode61 remove_diacritics 2');
    """)
    n, seen, spans, batch, counts = 0, set(), {}, [], {}

    def flush() -> None:
        db.executemany("INSERT INTO entry VALUES (?,?,?,?,?)", [b[:5] for b in batch])
        db.executemany("INSERT INTO words(rowid, t) VALUES (?,?)", [(b[0], b[5]) for b in batch])
        batch.clear()

    for kind, source, count, name, ref, publisher, summary, more in rows:
        code = key_of(source, ref)
        if code in seen:
            continue
        seen.add(code)
        n += 1
        own = source == OWN
        spans.setdefault((KINDS.index(kind), int(own)), [n, n])[1] = n
        counts[kind] = counts.get(kind, 0) + 1
        batch.append((n, code, SOURCES.index(source), count, pack(name, ref, publisher, summary, *more), fold(f"{name} {publisher or ''} {summary}").replace("_", " ")))
        if len(batch) >= 5000:
            flush()
    flush()
    db.executemany("INSERT INTO span VALUES (?,?,?,?)", [(k, own, a, b) for (k, own), (a, b) in spans.items()])
    db.executemany("INSERT INTO about VALUES (?,?)", [(k, json.dumps(v)) for k, v in {**about, "counts": counts}.items()])
    db.execute("CREATE UNIQUE INDEX by_code ON entry(code)")
    db.execute("INSERT INTO words(words) VALUES ('optimize')")
    db.commit()
    db.close()
    return counts


# -------------------------------------------------------------------- reading --
def path() -> Path:
    return Path(os.environ.get("OAN_ARCHIVE") or Path(__file__).resolve().parents[2] / ".local-data" / "archive.db")


_local = threading.local()
_without_own = False  # the local API holds our own entries in memory already


def leave_out_own() -> None:
    global _without_own
    _without_own = True
    spans.cache_clear()
    counts.cache_clear()


def _db() -> sqlite3.Connection | None:
    if not path().exists():
        return None
    if getattr(_local, "path", None) != path():
        _local.db, _local.path = sqlite3.connect(f"{path().as_uri()}?mode=ro&immutable=1", uri=True), path()
    return _local.db


@lru_cache
def spans() -> dict[str, list[tuple[int, int]]]:
    out: dict[str, list[tuple[int, int]]] = {}
    if db := _db():
        for kind, own, first, last in db.execute("SELECT kind, own, first, last FROM span ORDER BY own DESC"):
            if not (own and _without_own):
                out.setdefault(KINDS[kind], []).append((first, last))
    return out


@lru_cache
def counts() -> dict[str, int]:
    return {kind: sum(b - a + 1 for a, b in parts) for kind, parts in spans().items()}


def _match(text: str) -> str | None:
    words = re.findall(r"\w+", fold(text.lower()).replace("_", " "))[:8]
    return " AND ".join(f'"{w}"' for w in words) if words else None


@lru_cache(maxsize=2000)
def _found(match: str, first: int, last: int) -> int:
    return _db().execute("SELECT count(*) FROM words WHERE words MATCH ? AND rowid BETWEEN ? AND ?", (match, first, last)).fetchone()[0]


def page(category: str | None, text: str, offset: int, limit: int) -> tuple[int, list[dict[str, Any]]]:
    """How many entries there are, and those from ``offset`` on."""
    match = _match(text)
    if _db() is None or (text.strip() and not match) or not (match or category):
        return 0, []
    parts = spans().get(category, []) if category else [p for k in spans() for p in spans()[k]]
    total, rows = 0, []
    for first, last in parts:
        size = _found(match, first, last) if match else last - first + 1
        start, room = max(0, offset - total), limit - len(rows)
        if room > 0 and start < size:
            if match:
                rows += _db().execute(
                    "SELECT id, code, source, count, doc FROM entry WHERE id IN (SELECT rowid FROM words WHERE words MATCH ? AND rowid BETWEEN ? AND ? "
                    "ORDER BY rowid LIMIT ? OFFSET ?) ORDER BY id", (match, first, last, room, start)).fetchall()
            else:
                rows += _db().execute("SELECT id, code, source, count, doc FROM entry WHERE id BETWEEN ? AND ? ORDER BY id",
                                      (first + start, min(last, first + start + room - 1))).fetchall()
        total += size
    return total, [_record(r) for r in rows]


def get(slug: str) -> dict[str, Any] | None:
    code = slug.rpartition("--")[2]
    if "--" not in slug or not re.fullmatch(r"[0-9a-f]{12}", code) or (db := _db()) is None:
        return None
    row = db.execute("SELECT id, code, source, count, doc FROM entry WHERE code = ?", (int(code, 16),)).fetchone()
    return _record(row) if row else None


def _kind(row_id: int) -> str:
    return next((k for k, parts in _all_spans().items() if any(a <= row_id <= b for a, b in parts)), "tools")


@lru_cache
def _all_spans() -> dict[str, list[tuple[int, int]]]:
    out: dict[str, list[tuple[int, int]]] = {}
    for kind, first, last in _db().execute("SELECT kind, first, last FROM span"):
        out.setdefault(KINDS[kind], []).append((first, last))
    return out


def _record(row: tuple[int, int, int, int, bytes]) -> dict[str, Any]:
    """The entry the way every source hands its records in."""
    row_id, code, source, count, doc = row
    name, ref, publisher, summary, *more = unpack(doc)
    source, kind = SOURCES[source], _kind(row_id)
    rec: dict[str, Any] = {"slug": _slug(name, code), "name": name, "resource_type": kind, "categories": [kind], "summary": summary,
                           "publisher": publisher or None, "source": source, "source_id": ref, "popularity": count, "information_status": "extracted"}
    if source == OWN:
        site, repo, rec["source"], rec["source_id"], rec["license"], rec["pricing"] = (x or None for x in (*more, *[""] * 6)[:6])
        rec |= {"website_url": site, "repo_url": repo, "pricing": rec["pricing"] or "unknown"}
    elif source in ("gitskills", "skills-2m"):
        owner, repo, folder = (*ref.split("/", 2), "")[:3]
        rec |= {"website_url": TREE.format(owner, repo, folder).rstrip("/"), "repo_url": f"https://github.com/{owner}/{repo}", "pricing": "free",
                "attributes": {"github_stars": count} if count else {}}
    elif source == "mcptoplist":
        rec |= {"attributes": {"github_stars": count} if count else {}}
        if more and more[0]:
            rec |= {"repo_url": f"https://github.com/{more[0]}", "website_url": f"https://github.com/{more[0]}"}
        else:
            rec["website_url"] = f"https://registry.modelcontextprotocol.io/?q={ref}"
    elif source == "plugins-atlas":  # "owner/marketplace#plugin", and the plugin's own repository when it is another one
        shelf = f"https://github.com/{ref.partition('#')[0]}"
        link = f"https://github.com/{more[0]}" if more and more[0] else shelf
        rec |= {"website_url": link, "repo_url": link, "source_url": shelf, "pricing": "free", "attributes": {"github_stars": count} if count else {}}
        return rec
    else:
        folder = {"huggingface-spaces": "spaces/", "huggingface-datasets": "datasets/"}.get(source, "")
        rec |= {"website_url": f"{HUGGING_FACE}{folder}{ref}", "pricing": "free" if source != "huggingface" else "unknown", "license": (more or [""])[0] or None}
    rec["source_url"] = rec["website_url"] or rec.get("repo_url")
    return rec


class Entry(dict):
    """A record that is read like a row of the database; what it does not have is None."""

    def __getattr__(self, name: str) -> Any:
        return self.get(name)


def entries(records: Iterable[dict[str, Any]]) -> Iterator[Entry]:
    from app.catalogue import service

    for rec in records:
        try:
            yield Entry(service.prepare(rec))
        except ValueError:  # an address nobody can open
            continue


def extend(result: dict[str, Any], category: str | None, text: str, *, sort: str, narrowed: bool) -> dict[str, Any]:
    """Let a page of the database's list go on with the archive. Filters and dates are only known in the database."""
    from app.catalogue import service

    if narrowed or sort not in ("relevance", "popular") or not (category or text.strip()):
        return result
    size, page_no, have = result["per_page"], result["page"], result["total"]
    more, records = page(category, text, max(0, (page_no - 1) * size - have), size - len(result["items"]) if page_no * size > have else 0)
    if more:
        result["items"] += [service.card(e) for e in entries(records)]
        result["with_filters"] = have  # what filters and their counts are about
        result["total"] = have + more
        result["pages"] = (result["total"] + size - 1) // size
    return result


def go_on(result: dict[str, Any], subcategory: str | None, sort: str) -> dict[str, Any]:
    """``extend`` for the answer of a search, as it was understood."""
    asked = result["query"]
    narrowed = bool(subcategory or any(asked["filters"].values()) or asked["ranges"])
    return extend(result, asked["category"], asked["text"] or "", sort=sort, narrowed=narrowed)


def detail(slug: str) -> dict[str, Any] | None:
    from app.catalogue import service

    found = next(entries([rec] if (rec := get(slug)) else []), None)
    if found is None:
        return None
    _, alike = page(found["resource_type"], found["name"].replace("-", " "), 0, 7)
    said = Entry(source=found["source"], source_id=found["source_id"], source_url=found["source_url"], fields={})
    return {**service.detail(found, [], [said]), "id": found["slug"], "versions": [], "releases": [], "works_with": [],
            "alternatives": [service.card(e) for e in entries(alike) if e["slug"] != slug][:6]}


# ------------------------------------------------------------------- fetching --
def fetch(url: str = RELEASE) -> int:
    """Download the newest archive and put it in place. Returns its size."""
    import gzip
    import shutil
    import urllib.request

    target = path()
    target.parent.mkdir(parents=True, exist_ok=True)
    part = target.with_suffix(".part")
    request = urllib.request.Request(url, headers={"User-Agent": "OpenAgentNet-catalogue"})  # noqa: S310 - our own https address
    with urllib.request.urlopen(request, timeout=120) as answer, gzip.open(answer) as packed, part.open("wb") as out:  # noqa: S310  # nosec B310
        shutil.copyfileobj(packed, out, 1 << 20)
    check = sqlite3.connect(part)
    kinds = check.execute("SELECT count(*) FROM span").fetchone()[0]
    check.close()
    if not kinds:
        raise RuntimeError("the archive is empty")
    part.replace(target)
    return target.stat().st_size


if __name__ == "__main__":
    print(f"archive: {fetch() // 10**6} MB, {sum(counts().values()):,} listings")  # noqa: T201
