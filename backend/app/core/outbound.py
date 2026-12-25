"""Requests the server makes to addresses other people supplied (agent endpoints, publisher sites).

Anyone can register an agent with any endpoint, so without a check a task could be used to make this
server call its own database port, a cloud metadata address or a machine on the office network. The host
is looked up once, every address it resolves to must be public, and the connection then goes to that same
address: a name that answers differently the second time gains nothing. Redirects are not followed.

Set ALLOW_PRIVATE_ENDPOINTS=true when agents legitimately live on a private network (local development,
agents inside the same cluster).
"""

from __future__ import annotations

import asyncio
import ipaddress
import socket
from typing import Any
from urllib.parse import urlsplit

import httpx

from app.core.config import get_settings


class BlockedAddress(ValueError):
    """The address is not one this server may call."""


def _public(ip: str) -> bool:
    addr = ipaddress.ip_address(ip.split("%")[0])
    mapped = getattr(addr, "ipv4_mapped", None)
    addr = mapped or addr
    return addr.is_global and not addr.is_multicast


async def public_address(host: str, port: int) -> str:
    """One address of `host` to connect to; raises BlockedAddress when any of them is not public."""
    try:
        infos = await asyncio.get_running_loop().getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except (OSError, UnicodeError) as exc:
        raise BlockedAddress("the host could not be found") from exc
    ips = [str(info[4][0]) for info in infos]
    if not ips or not all(_public(ip) for ip in ips):
        raise BlockedAddress("the address is not on the public internet")
    return ips[0]


async def pinned(url: str) -> tuple[str, dict[str, str], dict[str, Any]]:
    """The URL rewritten to a checked address, with the headers and TLS name that keep it valid."""
    parts = urlsplit(url)
    try:
        port = parts.port or (443 if parts.scheme == "https" else 80)
    except ValueError as exc:
        raise BlockedAddress("the port is not valid") from exc
    if parts.scheme not in ("http", "https") or not parts.hostname or parts.username or parts.password:
        raise BlockedAddress("only plain http and https addresses are allowed")
    if get_settings().allow_private_endpoints:
        return url, {}, {}
    ip = await public_address(parts.hostname, port)
    literal = f"[{ip}]" if ":" in ip else ip
    target = parts._replace(netloc=f"{literal}:{port}", fragment="").geturl()
    return target, {"Host": parts.netloc}, {"sni_hostname": parts.hostname}


async def post_json(url: str, body: Any, *, timeout: float) -> int:
    """POST `body` and return the status code. Raises BlockedAddress or httpx.HTTPError."""
    target, headers, extensions = await pinned(url)
    async with httpx.AsyncClient(timeout=timeout, follow_redirects=False, trust_env=False) as client:
        async with client.stream("POST", target, json=body, headers=headers, extensions=extensions) as resp:
            return resp.status_code  # the answer itself is never read: it could be endless
