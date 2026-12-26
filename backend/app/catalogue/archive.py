"""A read-only archive of listings beside the database: millions of short entries in one SQLite file.

A free database holds half a gigabyte. The archive carries what does not fit there: skills, MCP servers, apps, models
and datasets from openly licensed collections, and the rest of what we gathered ourselves. ``scripts/build_archive.py``
makes it (every week, on GitHub), ``python -m app.catalogue.archive`` fetches it. Lists show the entries of the
database first and go on with these. Without the file everything works as before.

Beside it lies a small file with what was found since: ``scripts/gather_fresh.py`` adds to it every half hour, and a
running server fetches it again by itself (``keep_fresh``). Its rows lie newest first, so what the large file has taken
over in the meantime is simply the end of each kind and is not read.

Rows lie in the order they are shown in, kind by kind, so a page is read by its row numbers and nothing is sorted.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import sqlite3
import tempfile
import threading
import time
import zlib
from collections.abc import Iterable, Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from app.catalogue.identity import fold, slugify, without_keys
from app.catalogue.taxonomy import BY_SLUG

log = logging.getLogger(__name__)
RELEASE = "https://github.com/vincenzo-afk/InterAgent-Protocol/releases/download/archive/archive.db.gz"
FRESH = "https://github.com/vincenzo-afk/InterAgent-Protocol/releases/download/fresh/fresh.db.gz"
CHECK_SECONDS = 600  # how often a running server asks for a newer one
HUGGING_FACE = "https://huggingface.co/"

# How an entry of each collection is linked. OWN rows carry their addresses themselves.
OWN = "own"
TREE = "https://github.com/{0}/{1}/tree/HEAD/{2}"
SOURCES = (OWN, "gitskills", "skills-2m", "mcptoplist", "huggingface-spaces", "huggingface", "huggingface-datasets", "plugins-atlas", "ecosystems",
           "github-index", "hostedmcp", "allagents", "tooldirectory",
           "arxiv", "paperswithcode", "pluginindex", "mcp-health", "presentofai", "united-compute", "agentstack", "curated",
           "pi-plugins", "aitoolbuzz", "ossinsight", "openalex", "aclanthology", "intelloro", "fastgpu",
           "pypi-packages", "openreview", "skills-sh", "tanod")  # only add at the end: files hold the place in this list
# Collections with a page for every entry; the entry carries its site, repository, licence and price.
PAGES = {"github-index": "https://github.com/{}", "hostedmcp": "https://hostedmcp.org/{}", "allagents": "https://allagents.app/agent/{}",
         "tooldirectory": "https://tooldirectory.ai/tools/{}", "arxiv": "https://arxiv.org/abs/{}", "pluginindex": "https://aipluginindex.com/{}",
         "paperswithcode": "https://huggingface.co/datasets/pwc-archive/papers-with-abstracts", "united-compute": "https://huggingface.co/datasets/united-compute/gpu-prices",
         "mcp-health": "https://registry.modelcontextprotocol.io/?q={}", "presentofai": "https://presentofai.com/{}",
         "agentstack": "https://github.com/{}", "curated": "https://github.com/{}", "ossinsight": "https://github.com/{}", "pi-plugins": "https://pi.dev/packages/{}",
         "aitoolbuzz": "https://aitoolbuzz.com/{}",
         "openalex": "https://doi.org/{}", "aclanthology": "https://aclanthology.org/{}/", "intelloro": "https://intelloro.com/{}", "fastgpu": "https://fastgpu.co/dataset",
         "pypi-packages": "https://pypi.org/project/{}/", "openreview": "https://openreview.net/forum?id={}", "skills-sh": "https://skills.sh/{}",
         "tanod": "https://registry.modelcontextprotocol.io/?q={}"}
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


def tidy(text: object, most: int = 160) -> str:
    line = re.sub(r"\s+", " ", re.sub(r"<[^>]{1,80}>|[\x00-\x1f]", " ", without_keys(str(text or "")))).strip(" |>-\"'")
    return line if len(line) <= most else line[:most].rsplit(" ", 1)[0].rstrip(",;:.") + "…"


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
def write(target: Path, rows: Iterable[tuple[str, str, int, str, str, str | None, str, tuple[str | None, ...]]], about: dict[str, Any],
          times: Iterable[str] | None = None) -> dict[str, int]:
    """``rows``: kind, source, count, name, ref, publisher, summary, more. Sorted by kind, own entries first, best first.

    With ``times``, one for every row, it becomes a fresh file: sorted by kind and then newest first."""
    target.unlink(missing_ok=True)
    db = sqlite3.connect(target)
    db.executescript("""
        PRAGMA page_size=8192; PRAGMA journal_mode=OFF; PRAGMA synchronous=OFF;
        CREATE TABLE about (name TEXT PRIMARY KEY, value TEXT);
        CREATE TABLE span (kind INTEGER, own INTEGER, first INTEGER, last INTEGER);
        CREATE TABLE added (kind INTEGER, at TEXT, last INTEGER, n INTEGER);
        CREATE TABLE entry (id INTEGER PRIMARY KEY, code INTEGER, source INTEGER, count INTEGER, doc BLOB);
        CREATE VIRTUAL TABLE words USING fts5(t, content='', columnsize=0, detail=none, tokenize='porter unicode61 remove_diacritics 2');
    """)
    n, seen, spans, batch, counts = 0, set(), {}, [], {}
    clock, added = iter(times) if times is not None else None, {}

    def flush() -> None:
        db.executemany("INSERT INTO entry VALUES (?,?,?,?,?)", [b[:5] for b in batch])
        db.executemany("INSERT INTO words(rowid, t) VALUES (?,?)", [(b[0], b[5]) for b in batch])
        batch.clear()

    for kind, source, count, name, ref, publisher, summary, more in rows:
        code, at = key_of(source, ref), next(clock) if clock else ""
        if code in seen:
            continue
        seen.add(code)
        n += 1
        own = source == OWN and clock is None
        spans.setdefault((KINDS.index(kind), int(own)), [n, n])[1] = n
        counts[kind] = counts.get(kind, 0) + 1
        if clock:
            added[KINDS.index(kind), at] = (n, added.get((KINDS.index(kind), at), (0, 0))[1] + 1)
        batch.append((n, code, SOURCES.index(source), count, pack(name, ref, publisher, summary, *more), fold(f"{name} {publisher or ''} {summary}").replace("_", " ")))
        if len(batch) >= 5000:
            flush()
    flush()
    db.executemany("INSERT INTO span VALUES (?,?,?,?)", [(k, own, a, b) for (k, own), (a, b) in spans.items()])
    db.executemany("INSERT INTO added VALUES (?,?,?,?)", [(k, at, last, m) for (k, at), (last, m) in added.items()])
    db.executemany("INSERT INTO about VALUES (?,?)", [(k, json.dumps(v)) for k, v in {**about, "counts": counts}.items()])
    db.execute("CREATE UNIQUE INDEX by_code ON entry(code)")
    db.execute("INSERT INTO words(words) VALUES ('optimize')")
    db.commit()
    db.close()
    return counts


# -------------------------------------------------------------------- reading --
def path() -> Path:
    return Path(os.environ.get("IAP_ARCHIVE") or Path(__file__).resolve().parents[2] / ".local-data" / "archive.db")


def _match(text: str) -> str | None:
    words = re.findall(r"\w+", fold(text.lower()).replace("_", " "))[:8]
    return " AND ".join(f'"{w}"' for w in words) if words else None


class File:
    """One file that is read and never changed. ``since``: leave out what another file has taken over by then."""

    def __init__(self, where: Path, *, own: bool = True, since: str | None = None):
        self.where, self._local, self._sizes = where, threading.local(), {}
        self.about = {k: json.loads(v) for k, v in self.db.execute("SELECT name, value FROM about")}
        self.spans: dict[str, list[tuple[int, int]]] = {}
        self.all_spans: list[tuple[int, int, str]] = []
        self.times: list[tuple[str, int]] = []
        ends: dict[int, int] = {}
        if since is not None:
            for kind, at, last, n in self.db.execute("SELECT kind, at, last, n FROM added WHERE at > ?", (since,)):
                ends[kind] = max(ends.get(kind, 0), last)
                self.times.append((at, n))
        for kind, is_own, first, last in self.db.execute("SELECT kind, own, first, last FROM span ORDER BY own DESC"):
            self.all_spans.append((first, last, KINDS[kind]))
            last = last if since is None else ends.get(kind, 0)
            if last >= first and (own or not is_own):
                self.spans.setdefault(KINDS[kind], []).append((first, last))
        self.counts = {kind: sum(b - a + 1 for a, b in parts) for kind, parts in self.spans.items()}

    @property
    def db(self) -> sqlite3.Connection:
        if not hasattr(self._local, "db"):  # a connection belongs to one thread
            self._local.db = sqlite3.connect(f"{self.where.resolve().as_uri()}?mode=ro&immutable=1", uri=True)
        return self._local.db

    def _found(self, match: str, first: int, last: int) -> int:
        key = (match, first, last)
        if key not in self._sizes:
            if len(self._sizes) > 2000:
                self._sizes.clear()
            self._sizes[key] = self.db.execute("SELECT count(*) FROM words WHERE words MATCH ? AND rowid BETWEEN ? AND ?", key).fetchone()[0]
        return self._sizes[key]

    def page(self, category: str | None, match: str | None, offset: int, limit: int) -> tuple[int, list[dict[str, Any]]]:
        parts = self.spans.get(category, []) if category else [p for k in self.spans for p in self.spans[k]]
        total, rows = 0, []
        for first, last in parts:
            size = self._found(match, first, last) if match else last - first + 1
            start, room = max(0, offset - total), limit - len(rows)
            if room > 0 and start < size:
                if match:
                    rows += self.db.execute(
                        "SELECT id, code, source, count, doc FROM entry WHERE id IN (SELECT rowid FROM words WHERE words MATCH ? AND rowid BETWEEN ? AND ? "
                        "ORDER BY rowid LIMIT ? OFFSET ?) ORDER BY id", (match, first, last, room, start)).fetchall()
                else:
                    rows += self.db.execute("SELECT id, code, source, count, doc FROM entry WHERE id BETWEEN ? AND ? ORDER BY id",
                                            (first + start, min(last, first + start + room - 1))).fetchall()
            total += size
        return total, [self._record(x) for x in rows]

    def mixed(self, offset: int, limit: int) -> list[dict[str, Any]]:
        """Entries of every kind in turn, so that the largest does not fill the whole page."""
        out: list[dict[str, Any]] = []
        turn = 0
        while self.spans and turn * len(self.spans) < offset + limit:
            out += [(kind, parts[0][0] + turn) for kind, parts in self.spans.items() if parts[0][0] + turn <= parts[0][1]]
            turn += 1
        return [self._record(self.db.execute("SELECT id, code, source, count, doc FROM entry WHERE id = ?", (i,)).fetchone())
                for _, i in out[offset: offset + limit]]

    def get(self, code: int) -> dict[str, Any] | None:
        row = self.db.execute("SELECT id, code, source, count, doc FROM entry WHERE code = ?", (code,)).fetchone()
        return self._record(row) if row else None

    def _record(self, row: tuple[int, int, int, int, bytes]) -> dict[str, Any]:
        return _record(row, next((k for a, b, k in self.all_spans if a <= row[0] <= b), "tools"))


class _Open:
    """The files in use. A fresh one replaces the last while others may still be reading that."""

    main: File | None = None
    fresh: File | None = None
    own = True  # the local API holds our own entries in memory already
    running = False  # only a server looks for newer files; commands and tests do not
    checked = 0.0
    etag = ""
    lock = threading.Lock()


def reset() -> None:
    _Open.main = _Open.fresh = None
    _Open.own, _Open.checked, _Open.etag = True, 0.0, ""


def leave_out_own() -> None:
    _Open.own, _Open.main = False, None


def _main() -> File | None:
    if _Open.main is None and path().exists():
        _Open.main = File(path(), own=_Open.own)
    return _Open.main


def _fresh() -> File | None:
    beside = path().with_name("fresh.db")
    if _Open.fresh is None and beside.exists():
        _use(beside)
    return _Open.fresh


def _use(where: Path) -> None:
    main = _main()
    _Open.fresh = File(where, since=str(main.about.get("folded") or "") if main else "")


def _files() -> list[File]:
    return [f for f in (_fresh(), _main()) if f]


def counts() -> dict[str, int]:
    out: dict[str, int] = {}
    for f in _files():
        for kind, n in f.counts.items():
            out[kind] = out.get(kind, 0) + n
    return out


def news() -> dict[str, Any] | None:
    """When the sources were last read, and how much was new within a day."""
    if (f := _fresh()) is None:
        return None
    day = (datetime.now(UTC) - timedelta(days=1)).isoformat(timespec="seconds")
    return {"updated_at": f.about.get("built"), "today": sum(n for at, n in f.times if at > day)}


def page(category: str | None, text: str, offset: int, limit: int) -> tuple[int, list[dict[str, Any]]]:
    """How many entries there are, and those from ``offset`` on. What was found lately comes first."""
    match = _match(text)
    if (text.strip() and not match) or not (match or category):
        return 0, []
    total, rows = 0, []
    for f in _files():
        size, some = f.page(category, match, max(0, offset - total), limit - len(rows))
        total += size
        rows += some
    return total, rows


def get(slug: str) -> dict[str, Any] | None:
    code = slug.rpartition("--")[2]
    if "--" not in slug or not re.fullmatch(r"[0-9a-f]{12}", code):
        return None
    return next((rec for f in _files() if (rec := f.get(int(code, 16)))), None)


def _record(row: tuple[int, int, int, int, bytes], kind: str) -> dict[str, Any]:
    """The entry the way every source hands its records in."""
    _, code, source, count, doc = row
    name, ref, publisher, summary, *more = unpack(doc)
    source = SOURCES[source]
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
    elif source == "ecosystems":  # "github/owner/name" is a repository, "pypi/name" a package
        site, repo, licence = (x or None for x in (*more, "", "", "")[:3])
        rec |= {"website_url": site, "repo_url": repo, "license": licence, "pricing": "free" if licence else "unknown",
                "source_url": site or repo, "attributes": {"github_stars": count} if count and ref.startswith("github/") else {}}
        return rec
    elif source in PAGES:
        site, repo, licence, price = (x or None for x in (*more, *[""] * 4)[:4])
        rec |= {"website_url": site or (None if source == "arxiv" else repo) or PAGES[source].format(ref), "repo_url": repo, "license": licence, "source_url": PAGES[source].format(ref),
                "pricing": price or ("free" if licence else "unknown"), "attributes": {"github_stars": count} if count and repo and source not in ("arxiv", "pi-plugins", "pypi-packages") else {}}
        return rec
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

    if narrowed:
        return result
    if sort == "newest" and (fresh := _fresh()):  # some of what came in lately on every page, before the database's own
        size = result["per_page"] // 2
        at, match = (result["page"] - 1) * size, _match(text)
        if category or match:
            new, records = fresh.page(category, match, at, size)
        else:
            new, records = sum(fresh.counts.values()), fresh.mixed(at, size)
        if new:
            result["with_filters"] = result["total"]
            result["items"] = [service.card(e) for e in entries(records)] + result["items"]
            result["total"] += new
            result["pages"] = max(result["pages"], (new + size - 1) // size)
        return result
    if sort not in ("relevance", "popular") or not (category or text.strip()):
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
    keep_fresh()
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
def _download(url: str, target: Path, etag: str = "") -> str | None:
    """Put the unpacked file in place. Returns its tag, or None when it is still the one we have."""
    import gzip
    import shutil
    import urllib.error
    import urllib.request

    target.parent.mkdir(parents=True, exist_ok=True)
    part = target.with_suffix(f".{os.getpid()}.part")
    request = urllib.request.Request(url, headers={"User-Agent": "InterAgentProtocol-catalogue", **({"If-None-Match": etag} if etag else {})})  # noqa: S310 - our own https address
    try:
        with urllib.request.urlopen(request, timeout=60) as answer, gzip.open(answer) as packed, part.open("wb") as out:  # noqa: S310  # nosec B310
            tag = answer.headers.get("ETag") or ""
            shutil.copyfileobj(packed, out, 1 << 20)
    except urllib.error.HTTPError as exc:
        if exc.code == 304:
            return None
        raise
    check = sqlite3.connect(part)
    whole = check.execute("SELECT count(*) FROM about").fetchone()[0]
    check.close()
    if not whole:
        raise RuntimeError("the file is empty")
    part.replace(target)
    return tag


def fetch() -> int:
    """Download the newest archive, and what was found since, for a host that keeps them with the program."""
    _download(RELEASE, path())
    try:
        _download(FRESH, path().with_name("fresh.db"))
    except (OSError, EOFError, RuntimeError, sqlite3.Error) as exc:  # the servers ask for it by themselves too
        log.warning("fresh: %s", exc)
    return path().stat().st_size


def _refresh() -> None:
    folder = Path(tempfile.gettempdir()) / "iap"
    try:
        if (tag := _download(FRESH, target := folder / f"fresh-{os.getpid()}-{time.time_ns()}.db", _Open.etag)) is not None:
            old = _Open.fresh
            _use(target)
            _Open.etag = tag
            if old and old.where.parent == folder:
                time.sleep(20)  # somebody may be about to open it
                old.where.unlink(missing_ok=True)
    except (OSError, EOFError, RuntimeError, sqlite3.Error) as exc:  # it is asked for again later; the last one stays in use
        log.info("fresh: %s", exc)


def serve() -> None:
    _Open.running = True


def keep_fresh() -> None:
    """Called with every list that is asked for: now and then it looks for a newer file, without making anyone wait."""
    if not _Open.running:
        return
    with _Open.lock:
        if _main() is None or time.monotonic() - _Open.checked < CHECK_SECONDS and _Open.checked:
            return
        _Open.checked = time.monotonic()
    threading.Thread(target=_refresh, daemon=True, name="fresh").start()


if __name__ == "__main__":
    print(f"archive: {fetch() // 10**6} MB, {sum(counts().values()):,} listings")  # noqa: T201
