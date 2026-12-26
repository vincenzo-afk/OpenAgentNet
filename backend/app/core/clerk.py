"""Who is asking, as Clerk tells it. People and their AI agents sign in with Clerk, and only Clerk keeps what that takes:
names, email addresses, passwords, sessions and API keys. This server stores nothing but Clerk's id of the person.

Two kinds of proof are accepted: the short-lived session token of somebody signed in on the website, checked here with
Clerk's public keys, and an API key somebody made in their account for an AI agent, which Clerk checks.
"""

from __future__ import annotations

import hashlib
import logging
import re
import time
from base64 import b64decode
from typing import Annotated, Any, NamedTuple
from urllib.parse import urlsplit

import httpx
import jwt
from fastapi import Depends, HTTPException, Request, status

from app.core.config import get_settings

log = logging.getLogger(__name__)
API = "https://api.clerk.com/v1"
HEADER = "X-Clerk-Token"  # for the calls whose Authorization header already carries an agent's own sign-in
KEY = re.compile(r"ak_[A-Za-z0-9_-]{16,300}")
USER = re.compile(r"user_[A-Za-z0-9]{10,60}")
KEYS_FOR = 3600  # seconds Clerk's public keys are used before they are read again
ASK_AGAIN = 60  # at most one extra reading a minute for a key nobody knows
CHECK_FOR = 60  # an API key somebody takes back stops working within this time
MOST = 5000


class Caller(NamedTuple):
    id: str  # Clerk's id of the person
    agent: bool  # true when an API key was used


class Unavailable(RuntimeError):
    """Clerk is not set up here, or did not answer."""


class Gone(LookupError):
    """Clerk no longer knows this person."""


_public: tuple[float, dict[str, Any]] = (float("-inf"), {})
_checked: dict[str, tuple[float, Caller | None]] = {}


def configured() -> bool:
    return bool(get_settings().clerk_secret_key)


async def _ask(method: str, path: str, **more: Any) -> httpx.Response:
    if not configured():
        raise Unavailable("Sign-in is not set up on this server yet")
    headers = {"Authorization": f"Bearer {get_settings().clerk_secret_key}", "User-Agent": "InterAgentProtocol-catalogue"}
    try:
        async with httpx.AsyncClient(timeout=10) as http:
            r = await http.request(method, API + path, headers=headers, **more)
    except httpx.HTTPError as exc:
        raise Unavailable("Sign-in cannot be checked right now. Try again shortly") from exc
    if r.status_code in (401, 403, 429) or r.status_code >= 500:  # about this server or Clerk, not about the caller
        log.warning("Clerk answered %s to %s", r.status_code, path.split("/")[1])
        raise Unavailable("Sign-in cannot be checked right now. Try again shortly")
    return r


async def _public_key(kid: str) -> Any | None:
    global _public
    read, keys = _public
    age = time.monotonic() - read
    if age > KEYS_FOR or (kid not in keys and age > ASK_AGAIN):
        r = await _ask("GET", "/jwks")
        if r.status_code != 200:
            raise Unavailable("Sign-in cannot be checked right now. Try again shortly")
        keys = {k["kid"]: jwt.PyJWK(k, algorithm="RS256").key for k in r.json().get("keys", []) if k.get("kty") == "RSA" and k.get("kid")}
        _public = (time.monotonic(), keys)
    return keys.get(kid)


def issuer() -> str | None:
    """The address Clerk signs tokens as. The publishable key contains it."""
    part = get_settings().clerk_publishable_key.rpartition("_")[2]
    try:
        host = b64decode(part + "=" * (-len(part) % 4)).decode("ascii").rstrip("$")
    except ValueError:
        return None
    return f"https://{host}" if re.fullmatch(r"[a-z0-9.-]+\.[a-z]+", host) else None


def _our_page(azp: Any) -> bool:
    """A token made for another website that uses the same Clerk account must not work here."""
    s = get_settings()
    if not isinstance(azp, str):
        return False
    if azp.rstrip("/") in {u.rstrip("/") for u in (s.site_url, *s.cors_origins, *s.clerk_authorized_parties)}:
        return True
    return not s.serverless and urlsplit(azp).scheme == "http" and urlsplit(azp).hostname in ("localhost", "127.0.0.1")


async def _session(token: str) -> Caller | None:
    try:
        head = jwt.get_unverified_header(token)
        if head.get("alg") != "RS256" or not isinstance(head.get("kid"), str):
            return None
        key = await _public_key(head["kid"])
        if key is None:
            return None
        said = jwt.decode(token, key, algorithms=["RS256"], leeway=5, issuer=issuer(),
                          options={"require": ["exp", "nbf", "iat", "iss", "sub"], "verify_aud": False})
    except jwt.PyJWTError:
        return None
    if said.get("sts") == "pending" or not _our_page(said.get("azp")) or not USER.fullmatch(str(said["sub"])):
        return None
    return Caller(said["sub"], False)


async def _api_key(secret: str) -> Caller | None:
    name, at = hashlib.sha256(secret.encode()).hexdigest(), time.monotonic()
    known = _checked.get(name)
    if known and at - known[0] < CHECK_FOR:
        return known[1]
    r = await _ask("POST", "/api_keys/verify", json={"secret": secret})
    said = r.json() if r.status_code == 200 else {}
    good = said.get("revoked") is False and said.get("expired") is False and USER.fullmatch(str(said.get("subject")))
    caller = Caller(said["subject"], True) if good else None
    if len(_checked) >= MOST:
        _checked.clear()
    _checked[name] = (at, caller)
    return caller


async def verify(token: str) -> Caller | None:
    """Whom this token or API key belongs to, or None when it is not (or no longer) good."""
    if not configured():
        raise Unavailable("Sign-in is not set up on this server yet")
    if KEY.fullmatch(token):
        return await _api_key(token)
    return await _session(token) if len(token) <= 8000 and token.count(".") == 2 else None


async def email_of(user_id: str) -> str | None:
    """The person's confirmed main address, asked for when a mail is about to go out and never kept."""
    r = await _ask("GET", f"/users/{user_id}")
    if r.status_code == 404:
        raise Gone(user_id)
    if r.status_code != 200:
        raise Unavailable("Clerk did not say")
    said = r.json()
    main = next((e for e in said.get("email_addresses") or [] if e.get("id") == said.get("primary_email_address_id")), None)
    return main["email_address"] if main and (main.get("verification") or {}).get("status") == "verified" else None


async def signed_in(request: Request) -> Caller:
    """The person asking, or the person whose AI agent asks."""
    token = request.headers.get(HEADER) or ""
    if not token:
        scheme, _, token = request.headers.get("Authorization", "").partition(" ")
        token = token.strip() if scheme.lower() == "bearer" else ""
    if not token:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Sign in first")
    try:
        caller = await verify(token)
    except Unavailable as exc:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, str(exc)) from exc
    if caller is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "This sign-in or API key is not valid, or no longer")
    return caller


SignedIn = Annotated[Caller, Depends(signed_in)]


async def in_person(caller: SignedIn) -> Caller:
    """For what cannot be undone: an AI agent's key is not enough."""
    if caller.agent:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only you can do this, signed in on the website. An API key cannot")
    return caller


InPerson = Annotated[Caller, Depends(in_person)]
