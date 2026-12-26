"""Security reports: what InterAgent Protocol has and has not checked for a resource.

Brings together the checks that bear on safety: advisories (OSV), package integrity, installation and
sandboxed execution. A missing check is reported as "not checked", never as a pass.
"""
from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.catalogue import CatalogueResource

SECURITY_CHECKS = ("security_scanned", "integrity_checked", "install_tested", "execution_tested", "license_identified")


def report(r: CatalogueResource) -> dict[str, Any]:
    v = r.verification or {}
    checks = []
    for key in SECURITY_CHECKS:
        e = v.get(key) or {}
        state = "not checked" if not e else ("passed" if e.get("passed") else "failed")
        checks.append({"key": key, "state": state, "note": e.get("note"), "checked_at": e.get("checked_at")})
    flagged = [c for c in checks if c["state"] == "failed"]
    return {"slug": r.slug, "name": r.name, "checks": checks, "flagged": len(flagged),
            "checked": sum(c["state"] != "not checked" for c in checks),
            "notice": "A listing is not an endorsement. Checks are automated and limited to what each note says."}


async def flagged(db: AsyncSession, limit: int = 100) -> list[dict[str, Any]]:
    """Resources where a security-related check was run and failed (for example, known advisories)."""
    rows = (await db.execute(select(CatalogueResource).where(CatalogueResource.verification.has_key("security_scanned"))
                             .order_by(CatalogueResource.updated_at.desc()).limit(2000))).scalars().all()
    out = [report(r) for r in rows]
    return [x for x in out if x["flagged"]][:limit]
