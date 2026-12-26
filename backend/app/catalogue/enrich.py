"""Refresh existing listings from official APIs and check that their links work.

Enrichers never invent data: each one copies fields an official API states
(GitHub repository metadata, PyPI and npm package metadata), records the
source, and fills a verification dimension only with a note saying exactly
what was checked automatically.
"""

from __future__ import annotations

import asyncio
import os
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.catalogue.connectors import USER_AGENT, IngestStats, SourceUnavailable, _parse_dt
from app.catalogue.identity import content_hash, github_repo, license_class
from app.models.catalogue import CatalogueResource, CatalogueSourceRecord

R = CatalogueResource
STALE_AFTER = timedelta(days=730)
ACTIVE_WITHIN = timedelta(days=180)


def _now() -> datetime:
    return datetime.now(UTC)


def mark(resource: CatalogueResource, check: str, passed: bool, note: str) -> None:
    """Record one verification dimension (reassigns the dict so SQLAlchemy sees the change)."""
    verification = dict(resource.verification or {})
    verification[check] = {"passed": passed, "checked_at": _now().isoformat(), "note": note, "by": "automated"}
    resource.verification = verification


def maintenance_from(archived: bool, pushed_at: datetime | None) -> str:
    if archived:
        return "archived"
    if pushed_at is None:
        return "unknown"
    age = _now() - pushed_at
    if age <= ACTIVE_WITHIN:
        return "active"
    if age <= STALE_AFTER:
        return "maintained"
    return "unmaintained"


def apply_github(resource: CatalogueResource, repo: dict[str, Any]) -> dict[str, Any]:
    """Copy what the GitHub API states about a repository onto a listing."""
    pushed = _parse_dt(repo.get("pushed_at"))
    spdx = ((repo.get("license") or {}).get("spdx_id") or "").lower()
    fields = {
        "stars": repo.get("stargazers_count"),
        "forks": repo.get("forks_count"),
        "archived": bool(repo.get("archived")),
        "pushed_at": repo.get("pushed_at"),
        "license": spdx if spdx and spdx != "noassertion" else None,
        "homepage": repo.get("homepage") or None,
        "description": repo.get("description") or None,
    }
    resource.maintenance_status = maintenance_from(fields["archived"], pushed)
    if fields["stars"] is not None:
        attrs = dict(resource.attributes or {})
        attrs["github_stars"] = int(fields["stars"])
        resource.attributes = attrs
        if resource.source in ("editorial", "community", "mcp-registry"):
            resource.popularity = max(resource.popularity or 0, int(fields["stars"]))
    if fields["license"] and not resource.license:
        resource.license = fields["license"]
        if resource.license_class == "unknown":
            resource.license_class = license_class(fields["license"])
    if fields["license"]:
        agrees = not resource.license or resource.license.lower() == fields["license"]
        mark(
            resource,
            "license_identified",
            agrees,
            f"GitHub reports {fields['license']}"
            + ("" if agrees else f", which differs from the listed {resource.license}"),
        )
    if not resource.summary and fields["description"]:
        resource.summary = fields["description"][:500]
    if not resource.website_url and fields["homepage"] and str(fields["homepage"]).startswith("https://"):
        resource.website_url = fields["homepage"]
    resource.last_checked_at = _now()
    return fields


def apply_package(resource: CatalogueResource, registry: str, info: dict[str, Any]) -> dict[str, Any]:
    if registry == "pypi":
        data = info.get("info") or {}
        fields = {"version": data.get("version"), "license": (data.get("license_expression") or "").lower() or None}
        uploads = [u.get("upload_time_iso_8601") for u in info.get("urls") or [] if isinstance(u, dict)]
        if uploads and uploads[0]:
            fields["released_at"] = uploads[0]
    else:  # npm /latest
        lic = info.get("license")
        fields = {"version": info.get("version"), "license": lic.lower() if isinstance(lic, str) else None}
    if fields["version"]:
        resource.version = fields["version"]
    if fields["license"] and not resource.license:
        resource.license = fields["license"]
        if resource.license_class == "unknown":
            resource.license_class = license_class(fields["license"])
    resource.last_checked_at = _now()
    return fields


OSV_API = "https://api.osv.dev/v1/query"


def integrity_check(resource: CatalogueResource, registry: str, name: str, info: dict[str, Any]) -> None:
    """integrity_checked: the registry publishes checksums for every file of the latest release."""
    if registry == "pypi":
        files = info.get("urls") or []
        ok = bool(files) and all((f.get("digests") or {}).get("sha256") for f in files)
        note = (f"PyPI publishes SHA-256 digests for all {len(files)} files of {name}" if ok
                else f"PyPI lists no checksummed files for the latest {name} release")
    else:
        dist = info.get("dist") or {}
        ok = bool(dist.get("integrity") or dist.get("shasum"))
        note = (f"npm publishes an integrity hash for {name}@{info.get('version')}" if ok
                else f"npm lists no integrity hash for {name}")
    mark(resource, "integrity_checked", ok, note)


async def _record(db: AsyncSession, resource: CatalogueResource, source: str, source_id: str, url: str,
                  fields: dict[str, Any]) -> None:
    clean = {k: v for k, v in fields.items() if v not in (None, "")}
    row = (
        await db.execute(
            select(CatalogueSourceRecord).where(
                CatalogueSourceRecord.resource_id == resource.id,
                CatalogueSourceRecord.source == source,
                CatalogueSourceRecord.source_id == source_id,
            )
        )
    ).scalar_one_or_none()
    digest = content_hash(clean)
    if row is None:
        db.add(CatalogueSourceRecord(resource_id=resource.id, source=source, source_id=source_id, source_url=url,
                                     fields=clean, content_hash=digest, fetched_at=_now()))
    else:
        row.fields, row.content_hash, row.fetched_at = clean, digest, _now()


def parse_model_index(card: dict[str, Any] | None, cap: int = 40) -> list[dict[str, Any]]:
    """Benchmark results a publisher reports in a Hugging Face model card (``model-index``).

    These are the publisher's own numbers. InterAgent Protocol never runs evaluations; the
    ``verified`` flag is Hugging Face's, copied as-is.
    """
    out: list[dict[str, Any]] = []
    index = (card or {}).get("model-index")
    if not isinstance(index, list):
        return out
    for entry in index:
        for result in (entry or {}).get("results") or [] if isinstance(entry, dict) else []:
            if not isinstance(result, dict):
                continue
            ds = result.get("dataset") if isinstance(result.get("dataset"), dict) else {}
            task = result.get("task") if isinstance(result.get("task"), dict) else {}
            for m in result.get("metrics") or []:
                if not isinstance(m, dict) or not isinstance(m.get("value"), (int, float)) or isinstance(m.get("value"), bool):
                    continue
                out.append({
                    "dataset": str(ds.get("name") or ds.get("type") or "")[:200],
                    "dataset_id": str(ds.get("type") or "")[:200] or None,
                    "split": ds.get("split") if isinstance(ds.get("split"), str) else None,
                    "task": str(task.get("type") or task.get("name") or "")[:100] or None,
                    "metric": str(m.get("name") or m.get("type") or "")[:100],
                    "value": round(float(m["value"]), 4),
                    "verified": bool(m.get("verified")),
                })
                if len(out) >= cap:
                    return out
    return out


class Enricher:
    def __init__(self, client: httpx.AsyncClient | None = None, *, delay: float = 0.3):
        headers = {"User-Agent": USER_AGENT, "Accept": "application/json"}
        token = os.environ.get("GITHUB_TOKEN")
        self.github_headers = {"Authorization": f"Bearer {token}"} if token else {}
        self.client = client or httpx.AsyncClient(timeout=20, headers=headers, follow_redirects=True)
        self.delay = delay

    async def _json(self, url: str, headers: dict[str, str] | None = None) -> dict[str, Any] | None:
        try:
            resp = await self.client.get(url, headers=headers or {})
        except httpx.HTTPError as exc:
            raise SourceUnavailable(f"{url}: {exc.__class__.__name__}") from exc
        if resp.status_code == 404:
            return None
        if resp.status_code in (403, 429):
            raise SourceUnavailable(f"{url}: rate limited ({resp.status_code})")
        if resp.status_code >= 400:
            raise SourceUnavailable(f"{url}: HTTP {resp.status_code}")
        return resp.json()

    async def benchmarks(self, resource: CatalogueResource) -> bool:
        """Copy reported benchmark results from a Hugging Face model card."""
        if resource.source != "huggingface" or not resource.source_id:
            return False
        data = await self._json(f"https://huggingface.co/api/models/{resource.source_id}?expand[]=cardData")
        results = parse_model_index((data or {}).get("cardData"))
        attrs = dict(resource.attributes or {})
        if attrs.get("benchmarks") == results or (not results and "benchmarks" not in attrs):
            return False
        if results:
            attrs["benchmarks"] = results
        else:
            attrs.pop("benchmarks", None)
        resource.attributes = attrs
        return True

    async def github(self, db: AsyncSession, resource: CatalogueResource) -> bool:
        repo = github_repo(resource.repo_url)
        if not repo:
            return False
        data = await self._json(f"https://api.github.com/repos/{repo}", self.github_headers)
        if data is None:
            mark(resource, "source_checked", False, f"GitHub repository {repo} was not found")
            return True
        fields = apply_github(resource, data)
        await _record(db, resource, "github", repo, f"https://github.com/{repo}", fields)
        if resource.id is not None:
            from app.intel.trends import snapshot

            await snapshot(db, resource.id, "github_stars", fields.get("stars"))
            await snapshot(db, resource.id, "github_forks", fields.get("forks"))
        return True

    async def packages(self, db: AsyncSession, resource: CatalogueResource) -> bool:
        done = False
        for registry, name in (resource.package or {}).items():
            if registry == "pypi":
                url = f"https://pypi.org/pypi/{name}/json"
            elif registry == "npm":
                url = f"https://registry.npmjs.org/{name}/latest"
            else:
                continue
            data = await self._json(url)
            if data is None:
                continue
            fields = apply_package(resource, registry, data)
            await _record(db, resource, registry, name, url, fields)
            integrity_check(resource, registry, name, data)
            if fields.get("version") and resource.id is not None:
                from app.catalogue.service import record_version

                await record_version(db, resource.id, str(fields["version"]), registry)
                from app.intel.releases import store as store_releases

                version = str(fields["version"])
                page = (f"https://pypi.org/project/{name}/{version}/" if registry == "pypi"
                        else f"https://www.npmjs.com/package/{name}/v/{version}")
                await store_releases(db, resource.id, [{
                    "tag": version, "title": None, "notes": None, "url": page, "kind": "release",
                    "source": registry, "flags": [], "published_at": _parse_dt(fields.get("released_at")),
                }])
            if fields.get("version"):
                await self.osv(resource, registry, name, fields["version"])
            done = True
            await asyncio.sleep(self.delay)
        return done

    async def osv(self, resource: CatalogueResource, registry: str, name: str, version: str) -> None:
        """security_scanned: the published version has no known advisories in OSV.dev."""
        ecosystem = {"pypi": "PyPI", "npm": "npm"}[registry]
        try:
            resp = await self.client.post(OSV_API, json={"package": {"name": name, "ecosystem": ecosystem},
                                                         "version": version})
        except httpx.HTTPError as exc:
            raise SourceUnavailable(f"osv: {exc.__class__.__name__}") from exc
        if resp.status_code >= 400:
            raise SourceUnavailable(f"osv: HTTP {resp.status_code}")
        vulns = [v.get("id") for v in (resp.json() or {}).get("vulns", []) if v.get("id")]
        mark(resource, "security_scanned", not vulns,
             f"OSV.dev lists no known vulnerabilities for {name} {version}" if not vulns
             else f"OSV.dev lists {len(vulns)} advisories for {name} {version}: {', '.join(vulns[:5])}")

    async def links(self, resource: CatalogueResource) -> None:
        """source_checked: every official link answers with a non-error status."""
        urls = [u for u in (resource.website_url, resource.repo_url, resource.docs_url, resource.download_url) if u]
        if not urls:
            return
        broken = []
        for url in urls:
            try:
                resp = await self.client.head(url)
                if resp.status_code in (403, 405):  # some sites refuse HEAD
                    resp = await self.client.get(url)
                if resp.status_code >= 400:
                    broken.append(f"{url} ({resp.status_code})")
            except httpx.HTTPError as exc:
                broken.append(f"{url} ({exc.__class__.__name__})")
        mark(
            resource,
            "source_checked",
            not broken,
            "All official links responded" if not broken else "Not reachable: " + ", ".join(broken),
        )
        resource.last_checked_at = _now()


async def refresh(
    db: AsyncSession,
    *,
    limit: int = 100,
    older_than: timedelta = timedelta(days=7),
    enricher: Enricher | None = None,
    check_links: bool = True,
) -> IngestStats:
    """Refresh the listings checked longest ago. Stops early if an API rate-limits us."""
    enricher = enricher or Enricher()
    stats = IngestStats(source="refresh")
    cutoff = _now() - older_than
    rows = (
        await db.execute(
            select(R)
            .where(R.hidden.is_(False), or_(R.last_checked_at.is_(None), R.last_checked_at < cutoff))
            .order_by(R.last_checked_at.asc().nulls_first())
            .limit(limit)
        )
    ).scalars().all()
    for resource in rows:
        stats.seen += 1
        try:
            changed = await enricher.github(db, resource)
            changed = await enricher.packages(db, resource) or changed
            changed = await enricher.benchmarks(resource) or changed
            if check_links:
                await enricher.links(resource)
            resource.last_checked_at = _now()
            stats.updated += 1 if changed else 0
            stats.unchanged += 0 if changed else 1
        except SourceUnavailable as exc:
            stats.errors.append(str(exc))
            break
        await asyncio.sleep(enricher.delay)
    await db.commit()
    return stats
