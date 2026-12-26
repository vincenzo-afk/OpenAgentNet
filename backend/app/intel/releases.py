"""Release tracker: published GitHub Releases of catalogue resources.

Only *published releases* count. A commit, a tag without a release, or a
metadata change is never reported as a release. Flags such as "breaking" are
read from the release notes' own wording and shown as "the notes mention...",
not as InterAgent Protocol's judgement.
"""

from __future__ import annotations

import html
import os
import re
import xml.etree.ElementTree as ET
from datetime import UTC, datetime, timedelta
from typing import Any
from urllib.parse import unquote

import httpx
from sqlalchemy import and_, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.catalogue.connectors import USER_AGENT, SourceUnavailable
from app.catalogue.identity import github_repo
from app.models.catalogue import CatalogueResource as R
from app.models.intel import ResourceRelease

NOTES_LIMIT = 20_000
FLAG_PATTERNS = {
    "breaking": re.compile(r"\bbreaking\s+changes?\b|\bBREAKING\b|⚠️\s*breaking", re.I),
    "security": re.compile(r"\bsecurity\b|\bCVE-\d{4}-\d+|\bGHSA-[a-z0-9-]+", re.I),
    "deprecation": re.compile(r"\bdeprecat(ed|es|ion)\b", re.I),
    "migration": re.compile(r"\bmigrat(e|ion|ing)\b|\bupgrade guide\b", re.I),
}
SECTION = re.compile(r"^#{1,4}\s*(.+?)\s*$", re.M)


def _dt(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None


def flags(notes: str) -> list[str]:
    return [name for name, pat in FLAG_PATTERNS.items() if pat.search(notes or "")]


def sections(notes: str) -> list[str]:
    """Headings the authors used in their notes (e.g. "Bug fixes", "Breaking changes")."""
    return [m.group(1)[:80] for m in SECTION.finditer(notes or "")][:20]


def map_release(item: dict[str, Any]) -> dict[str, Any] | None:
    if item.get("draft") or not item.get("tag_name"):
        return None
    notes = (item.get("body") or "")[:NOTES_LIMIT]
    return {
        "tag": str(item["tag_name"])[:200],
        "title": (item.get("name") or None),
        "notes": notes or None,
        "url": item.get("html_url"),
        "kind": "prerelease" if item.get("prerelease") else "release",
        "source": "github",
        "flags": flags(notes),
        "published_at": _dt(item.get("published_at") or item.get("created_at")),
    }


_PRE = re.compile(r"(?:^|[-._\d])(?:alpha|beta|rc|dev|nightly|canary|preview|pre)(?:$|[-._\d])", re.I)
_ATOM = "{http://www.w3.org/2005/Atom}"


def _html_text(value: str) -> str:
    """Release notes as plain text, keeping headings and list items readable."""
    value = re.sub(r"<(script|style)[^>]*>.*?</\1>", "", value, flags=re.S | re.I)
    value = re.sub(r"<h[1-6][^>]*>", "\n## ", value, flags=re.I)
    value = re.sub(r"<li[^>]*>", "\n- ", value, flags=re.I)
    value = re.sub(r"<(br|/p|/h[1-6]|/ul|/ol|/pre)[^>]*>", "\n", value, flags=re.I)
    value = html.unescape(re.sub(r"<[^>]+>", "", value))
    return re.sub(r"\n[ \t]*\n[\s]*", "\n\n", value).strip()


def parse_atom(xml_text: str) -> list[dict[str, Any]]:
    """A repository's public ``releases.atom``. Entries without notes may be bare tags, so they are left out."""
    if "<!DOCTYPE" in xml_text[:2000].upper() or "<!ENTITY" in xml_text.upper():
        raise SourceUnavailable("github releases: feed contained a DTD")
    try:
        root = ET.fromstring(xml_text)  # nosec B314
    except ET.ParseError as exc:
        raise SourceUnavailable("github releases: feed was not XML") from exc
    out = []
    for e in root.iter(f"{_ATOM}entry"):
        link = e.find(f"{_ATOM}link")
        url = link.get("href") if link is not None else None
        notes = _html_text(e.findtext(f"{_ATOM}content") or "")[:NOTES_LIMIT]
        if not url or "/releases/tag/" not in url or not notes or notes == "No content.":
            continue
        tag = unquote(url.split("/releases/tag/", 1)[1])[:200]
        out.append({"tag": tag, "title": (e.findtext(f"{_ATOM}title") or "").strip() or None, "notes": notes,
                    "url": url, "kind": "prerelease" if _PRE.search(tag) else "release", "source": "github",
                    "flags": flags(notes), "published_at": _dt(e.findtext(f"{_ATOM}updated"))})
    return out


class AtomReleases:
    """The ten latest releases of a repository from its public feed. No key, and not counted by the API limit."""

    def __init__(self, client: httpx.AsyncClient | None = None):
        self.client = client or httpx.AsyncClient(timeout=20, follow_redirects=True, headers={"User-Agent": USER_AGENT})

    async def fetch(self, repo: str, per_page: int = 10) -> list[dict[str, Any]]:
        try:
            resp = await self.client.get(f"https://github.com/{repo}/releases.atom")
        except httpx.HTTPError as exc:
            raise SourceUnavailable(f"github releases: {exc.__class__.__name__}") from exc
        if resp.status_code == 404:
            return []
        if resp.status_code >= 400:
            raise SourceUnavailable(f"github releases: HTTP {resp.status_code}")
        return parse_atom(resp.text)[:per_page]


class GitHubReleases:
    def __init__(self, client: httpx.AsyncClient | None = None):
        headers = {"User-Agent": USER_AGENT, "Accept": "application/vnd.github+json"}
        if token := os.environ.get("GITHUB_TOKEN"):
            headers["Authorization"] = f"Bearer {token}"
        self.client = client or httpx.AsyncClient(timeout=20, headers=headers)

    async def fetch(self, repo: str, per_page: int = 10) -> list[dict[str, Any]]:
        try:
            resp = await self.client.get(f"https://api.github.com/repos/{repo}/releases", params={"per_page": per_page})
        except httpx.HTTPError as exc:
            raise SourceUnavailable(f"github releases: {exc.__class__.__name__}") from exc
        if resp.status_code == 404:
            return []
        if resp.status_code in (403, 429):
            raise SourceUnavailable("github releases: rate limited (set GITHUB_TOKEN for a higher limit)")
        if resp.status_code >= 400:
            raise SourceUnavailable(f"github releases: HTTP {resp.status_code}")
        return [r for r in (map_release(i) for i in resp.json() if isinstance(i, dict)) if r]


async def store(db: AsyncSession, resource_id: Any, releases: list[dict[str, Any]]) -> int:
    new = 0
    for rel in releases:
        stmt = insert(ResourceRelease).values(resource_id=resource_id, **rel)
        stmt = stmt.on_conflict_do_update(
            constraint="uq_catalogue_release",
            set_={k: stmt.excluded[k] for k in ("title", "notes", "url", "kind", "flags", "published_at")},
        ).returning(ResourceRelease.discovered_at)
        discovered = (await db.execute(stmt)).scalar_one()
        if (datetime.now(UTC) - discovered).total_seconds() < 5:
            new += 1
    return new


async def refresh_releases(db: AsyncSession, *, limit: int = 100, fetcher: GitHubReleases | AtomReleases | None = None) -> dict:
    """Check the most popular listings with a GitHub repository for new releases."""
    # Without a token the API allows 60 requests an hour; the public feeds have no such limit.
    fetcher = fetcher or (GitHubReleases() if os.environ.get("GITHUB_TOKEN") else AtomReleases())
    rows = (await db.execute(
        select(R.id, R.repo_url).where(R.hidden.is_(False), R.repo_url.ilike("https://github.com/%"))
        .order_by(R.popularity.desc()).limit(limit)
    )).all()
    checked = new = 0
    errors: list[str] = []
    for rid, repo_url in rows:
        repo = github_repo(repo_url)
        if not repo:
            continue
        try:
            items = await fetcher.fetch(repo)
        except SourceUnavailable as exc:
            errors.append(str(exc))
            break
        checked += 1
        new += await store(db, rid, items)
    await db.commit()
    return {"checked": checked, "new_releases": new, "errors": errors}


def _row(rel: ResourceRelease, r: R | None = None, previous: str | None = None, *, full: bool = False) -> dict:
    out: dict[str, Any] = {
        "id": str(rel.id),
        "tag": rel.tag,
        "title": rel.title,
        "kind": rel.kind,
        "source": rel.source,
        "url": rel.url,
        "flags": rel.flags,
        "published_at": rel.published_at.isoformat() if rel.published_at else None,
        "discovered_at": rel.discovered_at.isoformat() if rel.discovered_at else None,
    }
    if previous is not None:
        out["previous_tag"] = previous
    if r is not None:
        out["resource"] = {"slug": r.slug, "name": r.name, "resource_type": r.resource_type,
                           "publisher": r.publisher}
    if full:
        out["notes"] = rel.notes
        out["sections"] = sections(rel.notes or "")
    else:
        excerpt = (rel.notes or "").strip()
        out["excerpt"] = (excerpt[:240] + "…") if len(excerpt) > 240 else excerpt
    return out


async def recent(db: AsyncSession, *, days: int = 30, category: str | None = None, flag: str | None = None,
                 include_prereleases: bool = False, publisher: str | None = None, slugs: list[str] | None = None,
                 latest: bool = False, page: int = 1, per_page: int = 30) -> dict[str, Any]:
    """Releases, newest first. ``latest`` keeps one per project, so frequent automated releases cannot fill the list."""
    # Registry versions without a stated date are placed by when we first saw them (and shown as undated).
    when = func.coalesce(ResourceRelease.published_at, ResourceRelease.discovered_at)
    conds = [when >= datetime.now(UTC) - timedelta(days=days), R.hidden.is_(False)]
    if category:
        conds.append(R.categories.any(category))
    if flag:
        conds.append(ResourceRelease.flags.any(flag))
    if not include_prereleases:
        conds.append(ResourceRelease.kind == "release")
    if publisher:
        conds.append(func.lower(R.publisher) == publisher.lower())
    if slugs:
        conds.append(R.slug.in_(slugs[:100]))
    if latest:
        newest = (select(ResourceRelease.id).join(R, R.id == ResourceRelease.resource_id).where(and_(*conds))
                  .distinct(ResourceRelease.resource_id).order_by(ResourceRelease.resource_id, when.desc()))
        conds = [ResourceRelease.id.in_(newest)]
    base = select(ResourceRelease, R).join(R, R.id == ResourceRelease.resource_id).where(and_(*conds))
    total = (await db.execute(select(func.count()).select_from(base.subquery()))).scalar_one()
    rows = (await db.execute(
        base.order_by(when.desc()).offset((page - 1) * per_page).limit(per_page)
    )).all()
    return {"items": [_row(rel, r) for rel, r in rows], "total": total, "page": page, "per_page": per_page,
            "days": days}


async def history(db: AsyncSession, resource_id: Any, limit: int = 50) -> list[dict[str, Any]]:
    rows = (await db.execute(
        select(ResourceRelease).where(ResourceRelease.resource_id == resource_id)
        .order_by(ResourceRelease.published_at.desc().nulls_last()).limit(limit)
    )).scalars().all()
    out = []
    for i, rel in enumerate(rows):
        prev = next((x.tag for x in rows[i + 1:] if x.kind == "release"), None)
        out.append(_row(rel, previous=prev or ""))
    return out


async def get(db: AsyncSession, release_id: str) -> dict[str, Any] | None:
    row = (await db.execute(
        select(ResourceRelease, R).join(R, R.id == ResourceRelease.resource_id).where(ResourceRelease.id == release_id)
    )).first()
    if not row:
        return None
    rel, r = row
    prev = (await db.execute(
        select(ResourceRelease.tag).where(ResourceRelease.resource_id == r.id,
                                          ResourceRelease.published_at < rel.published_at)
        .order_by(ResourceRelease.published_at.desc()).limit(1)
    )).scalar_one_or_none() if rel.published_at else None
    return _row(rel, r, prev or "", full=True)


async def compare(db: AsyncSession, a_id: str, b_id: str) -> dict[str, Any] | None:
    a, b = await get(db, a_id), await get(db, b_id)
    if not a or not b or a["resource"]["slug"] != b["resource"]["slug"]:
        return None
    older, newer = sorted([a, b], key=lambda x: x["published_at"] or "")
    between = (await db.execute(
        select(ResourceRelease).join(R, R.id == ResourceRelease.resource_id)
        .where(R.slug == a["resource"]["slug"], ResourceRelease.published_at > older["published_at"],
               ResourceRelease.published_at < newer["published_at"])
        .order_by(ResourceRelease.published_at.asc())
    )).scalars().all() if older["published_at"] and newer["published_at"] else []
    return {"older": older, "newer": newer, "between": [_row(x, full=True) for x in between],
            "flags_since": sorted({f for x in [newer, *[_row(y) for y in between]] for f in x["flags"]})}


# ------------------------------------------------------------- changelogs --
CHANGELOG_FILES = ("CHANGELOG.md", "CHANGES.md", "HISTORY.md")
# "## [1.2.3] - 2024-01-02", "## v1.2.3 (2024-01-02)", "## 1.2.3 — 2024-01-02", "## 1.2.3"
CHANGELOG_HEAD = re.compile(
    r"^#{1,3}\s+\[?v?(?P<ver>\d+\.\d+(?:\.\d+)?(?:[-+][0-9A-Za-z.]+)?)\]?(?P<rest>.*)$", re.M)
_ISO = re.compile(r"(\d{4})-(\d{2})-(\d{2})")
_DMY = re.compile(r"(\d{1,2})(?:st|nd|rd|th)?\s+([A-Za-z]{3,9}),?\s+(\d{4})")
_MDY = re.compile(r"([A-Za-z]{3,9})\s+(\d{1,2})(?:st|nd|rd|th)?,?\s+(\d{4})")


def heading_date(rest: str) -> datetime | None:
    """A date written next to a version heading: 2024-01-02, 6th December 2024, December 6, 2024."""
    if m := _ISO.search(rest):
        fmt, val = "%Y-%m-%d", "-".join(m.groups())
    elif m := _DMY.search(rest):
        fmt, val = "%d %B %Y", f"{m.group(1)} {m.group(2)} {m.group(3)}"
    elif m := _MDY.search(rest):
        fmt, val = "%B %d %Y", f"{m.group(1)} {m.group(2)} {m.group(3)}"
    else:
        return None
    for f in (fmt, fmt.replace("%B", "%b")):
        try:
            return datetime.strptime(val, f).replace(tzinfo=UTC)
        except ValueError:
            continue
    return None


def parse_changelog(text: str, url: str, limit: int = 10) -> list[dict[str, Any]]:
    """Version entries from a Keep-a-Changelog style file. Undated entries keep no date."""
    heads = list(CHANGELOG_HEAD.finditer(text or ""))
    out: list[dict[str, Any]] = []
    for i, m in enumerate(heads[:limit]):
        body = text[m.end(): heads[i + 1].start() if i + 1 < len(heads) else len(text)].strip()[:NOTES_LIMIT]
        date = heading_date(m.group("rest"))
        out.append({"tag": m.group("ver")[:200], "title": None, "notes": body or None, "url": url,
                    "kind": "changelog", "source": "changelog", "flags": flags(body), "published_at": date})
    return out


async def refresh_changelogs(db: AsyncSession, *, limit: int = 100, client: httpx.AsyncClient | None = None) -> dict:
    """Read CHANGELOG.md for GitHub projects that publish no GitHub Releases (raw files, no API quota)."""
    client = client or httpx.AsyncClient(timeout=20, headers={"User-Agent": USER_AGENT}, follow_redirects=True)
    has_gh = select(ResourceRelease.resource_id).where(ResourceRelease.source == "github")
    rows = (await db.execute(
        select(R.id, R.repo_url).where(R.hidden.is_(False), R.repo_url.ilike("https://github.com/%"),
                                       R.id.not_in(has_gh))
        .order_by(R.popularity.desc()).limit(limit))).all()
    checked = found = new = 0
    errors: list[str] = []
    for rid, repo_url in rows:
        repo = github_repo(repo_url)
        if not repo:
            continue
        checked += 1
        for name in CHANGELOG_FILES:
            try:
                resp = await client.get(f"https://raw.githubusercontent.com/{repo}/HEAD/{name}")
            except httpx.HTTPError as exc:
                errors.append(f"changelog: {exc.__class__.__name__}")
                break
            if resp.status_code == 429:
                errors.append("changelog: rate limited")
                await db.commit()
                return {"checked": checked, "with_changelog": found, "new_entries": new, "errors": errors}
            if resp.status_code != 200:
                continue
            entries = parse_changelog(resp.text, f"https://github.com/{repo}/blob/HEAD/{name}")
            if entries:
                found += 1
                new += await store(db, rid, entries)
            break
    await db.commit()
    return {"checked": checked, "with_changelog": found, "new_entries": new, "errors": errors}
