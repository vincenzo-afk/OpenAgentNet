"""Publisher claims: prove control of a listing's website or repository, then edit that listing.

1. ``start_claim`` returns a one-time code (only its hash is stored).
2. The publisher puts the code in ``/.well-known/openagentnet.txt`` on the listing's
   website, or in ``.well-known/openagentnet.txt`` in its GitHub repository.
3. ``verify_claim`` fetches those two places only, never following redirects and
   never connecting to private addresses, and on a match issues a publisher token
   that can edit that one listing.
"""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import ipaddress
import secrets
import socket
from datetime import UTC, datetime
from typing import Any
from urllib.parse import urlsplit

import httpx

from app.catalogue.connectors import USER_AGENT
from app.catalogue.identity import github_repo
from app.core.security import create_access_token
from app.models.catalogue import CatalogueResource, CatalogueSubmission

PROOF_PATH = "/.well-known/openagentnet.txt"
PUBLISH_SCOPE = "catalogue:publish"
MAX_PROOF_BYTES = 4096


def _hash(code: str) -> str:
    return hashlib.sha256(code.encode()).hexdigest()


def proof_urls(resource: CatalogueResource) -> list[str]:
    urls = []
    if resource.website_url and resource.website_url.startswith("https://"):
        host = urlsplit(resource.website_url).netloc
        urls.append(f"https://{host}{PROOF_PATH}")
    repo = github_repo(resource.repo_url)
    if repo:
        urls.append(f"https://raw.githubusercontent.com/{repo}/HEAD{PROOF_PATH}")
    return urls


def new_claim(resource: CatalogueResource, contact: str | None) -> tuple[CatalogueSubmission, str]:
    code = "oan-claim-" + secrets.token_urlsafe(24)
    sub = CatalogueSubmission(kind="claim", resource_slug=resource.slug,
                              payload={"code_sha256": _hash(code), "contact": contact}, note=None)
    return sub, code


async def _is_public_host(host: str) -> bool:
    try:
        infos = await asyncio.get_running_loop().getaddrinfo(host, 443, type=socket.SOCK_STREAM)
    except OSError:
        return False
    for info in infos:
        ip = ipaddress.ip_address(info[4][0])
        if not ip.is_global:
            return False
    return bool(infos)


async def fetch_proof(url: str, client: httpx.AsyncClient | None = None) -> str | None:
    host = urlsplit(url).hostname or ""
    if not url.startswith("https://") or not await _is_public_host(host):
        return None
    own = client is None
    client = client or httpx.AsyncClient(timeout=10, headers={"User-Agent": USER_AGENT}, follow_redirects=False)
    try:
        async with client.stream("GET", url) as resp:
            if resp.status_code != 200:
                return None
            body = b""
            async for chunk in resp.aiter_bytes():
                body += chunk
                if len(body) > MAX_PROOF_BYTES:
                    return None
            return body.decode("utf-8", "replace")
    except httpx.HTTPError:
        return None
    finally:
        if own:
            await client.aclose()


async def verify(resource: CatalogueResource, sub: CatalogueSubmission, code: str,
                 client: httpx.AsyncClient | None = None) -> dict[str, Any] | None:
    """Return the proof location and a publisher token, or None when no proof was found."""
    if not hmac.compare_digest(_hash(code), str(sub.payload.get("code_sha256", ""))):
        return None
    for url in proof_urls(resource):
        text = await fetch_proof(url, client)
        if text and code in text.split():
            verification = dict(resource.verification or {})
            verification["publisher_checked"] = {
                "passed": True, "checked_at": datetime.now(UTC).isoformat(), "by": "automated",
                "note": f"Publisher placed a one-time code at {url}",
            }
            resource.verification = verification
            sub.status = "accepted"
            sub.reviewed_at = datetime.now(UTC)
            sub.payload = {**sub.payload, "proof_url": url}
            token = create_access_token(subject=f"publisher:{resource.slug}", scopes=[PUBLISH_SCOPE],
                                        extra_claims={"resource_slug": resource.slug, "claim_id": str(sub.id)})
            return {"proof_url": url, "publisher_token": token}
    return None
