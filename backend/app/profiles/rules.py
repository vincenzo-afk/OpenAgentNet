"""What a profile and a published entry may contain. Everything here is shown to strangers, so it is
kept to plain text and public https addresses."""

from __future__ import annotations

import base64
import binascii
import hashlib
import ipaddress
import re
import secrets
import unicodedata
from typing import Annotated, Literal
from urllib.parse import urlsplit

from cryptography.hazmat.primitives.asymmetric import ec
from pydantic import AfterValidator, BaseModel, BeforeValidator, Field, model_validator

from app.catalogue.taxonomy import BY_SLUG

MAX_ENTRIES = 200
MAX_REPORTS = 50
KINDS = {"projects": "Project", "agents": "Agent", "tools": "App", "websites": "Website", "mcp-servers": "Connector", "skills": "Skill",
         "workflows": "Automation", "prompts": "Prompt", "models": "Model", "datasets": "Dataset", "articles": "Article", "videos": "Video",
         "other": "Other"}
NETWORK = "network-agent"  # not something a person can pick: it needs proof
HANDLE = re.compile(r"[a-z0-9](?:-?[a-z0-9]){2,29}")
# Names that would look like the site speaking, and words the site uses in its own addresses.
RESERVED = frozenset("about account entries queue admin administrator agent agents api chat help me messages mod moderation moderator new official "
                     "openagentnet people profile profiles root security settings staff support system team".split())


def _text(value: str) -> str:
    """One line of plain text: no control characters, and none that reverse or hide what follows."""
    value = unicodedata.normalize("NFC", value)
    value = "".join(" " if c.isspace() else c for c in value if c.isspace() or unicodedata.category(c) not in ("Cc", "Cf", "Co", "Cs", "Cn")
                    or c == "\u200d")  # joins emoji
    return re.sub(r" {2,}", " ", value).strip()


def _lines(value: str) -> str:
    """Several lines of plain text, with at most one empty line between them."""
    lines = [_text(line) for line in value.replace("\r\n", "\n").replace("\r", "\n").split("\n")]
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()


def _filled(value: str) -> str:
    if not any(c.isalnum() for c in value):
        raise ValueError("write at least one letter or number")
    return value


def public_url(value: str) -> str:
    """A public https address. It is only ever shown as a link, never fetched."""
    value = value.strip()
    try:
        parts = urlsplit(value)
        host, port = parts.hostname or "", parts.port
    except ValueError as exc:
        raise ValueError("this is not a valid address") from exc
    if parts.scheme != "https" or not host:
        raise ValueError("use a full address that starts with https://")
    if parts.username is not None or parts.password is not None or port not in (None, 443):
        raise ValueError("the address must not contain a sign-in or a port")
    try:
        ipaddress.ip_address(host)
    except ValueError:
        pass
    else:
        raise ValueError("use a domain name, not a number")
    if not host.isascii() or not re.fullmatch(r"(?:[a-z0-9](?:[a-z0-9-]*[a-z0-9])?\.)+[a-z][a-z0-9-]*[a-z0-9]", host) \
            or host.endswith((".local", ".internal", ".localhost")):
        raise ValueError("use a public web address")
    if not value.isascii() or not value.isprintable() or any(c in value for c in " \"'<>\\`"):
        raise ValueError("the address contains characters that do not belong in one")
    return value


def handle(value: str) -> str:
    value = value.strip().lower().removeprefix("@")
    if not HANDLE.fullmatch(value):
        raise ValueError("use 3 to 30 letters, numbers and single hyphens")
    if value in RESERVED or "openagentnet" in value.replace("-", ""):
        raise ValueError("this name is reserved")
    return value


def _interests(value: list[str]) -> list[str]:
    if unknown := [v for v in value if v not in BY_SLUG]:
        raise ValueError(f"unknown topic: {unknown[0][:40]}")
    return list(dict.fromkeys(value))


def _kind(value: str) -> str:
    if value not in KINDS:
        raise ValueError("choose one of: " + ", ".join(KINDS))
    return value


def _distinct(value: list[str]) -> list[str]:
    return list(dict.fromkeys(v for v in value if v))


Clean = BeforeValidator(lambda v: _text(v) if isinstance(v, str) else v)
Url = Annotated[str, Field(max_length=300), AfterValidator(public_url)]
Name = Annotated[str, Clean, Field(min_length=2, max_length=60), AfterValidator(_filled)]
Tag = Annotated[str, Clean, Field(max_length=30)]


class ProfileEdit(BaseModel):
    name: Name
    bio: Annotated[str, Clean, Field(max_length=300)] = ""
    links: Annotated[list[Url], Field(max_length=4), AfterValidator(_distinct)] = []
    interests: Annotated[list[Annotated[str, Field(max_length=40)]], Field(max_length=12), AfterValidator(_interests)] = []


class ProfileNew(ProfileEdit):
    handle: Annotated[str, Field(max_length=40), AfterValidator(handle)]


class Entry(BaseModel):
    kind: Annotated[str, Field(max_length=40), AfterValidator(_kind)] = "agents"
    name: Name
    summary: Annotated[str, Clean, Field(min_length=10, max_length=300), AfterValidator(_filled)]
    details: Annotated[str, BeforeValidator(lambda v: _lines(v) if isinstance(v, str) else v), Field(max_length=8000)] = ""
    url: Url | None = None
    repo: Url | None = None
    tags: Annotated[list[Tag], Field(max_length=8), AfterValidator(_distinct)] = []

    @model_validator(mode="after")
    def _something_to_see(self) -> Entry:
        if not (self.url or self.repo or self.details):
            raise ValueError("add a link, or write the details")
        return self


class Report(BaseModel):
    reason: Annotated[str, Clean, Field(min_length=5, max_length=500)]


def _point(value: str) -> str:
    """An uncompressed P-256 public key on the curve, as the browsers export it."""
    try:
        raw = base64.b64decode(value, altchars=b"-_", validate=True)
        ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), raw)
    except (binascii.Error, ValueError) as exc:
        raise ValueError("this is not a P-256 public key") from exc
    if len(raw) != 65:
        raise ValueError("this is not a P-256 public key")
    return value


class ChatKey(BaseModel):
    """The public key others seal messages with, or none to stop receiving them."""

    key: Annotated[str, Field(min_length=88, max_length=88), AfterValidator(_point)] | None


class Sealed(BaseModel):
    """A message only the other browser can open. The server passes it on as it is."""

    id: Annotated[str, Field(pattern=r"^[A-Za-z0-9_-]{16,40}$")]
    v: Literal[1] = 1
    salt: Annotated[str, Field(pattern=r"^[A-Za-z0-9_=-]{16,40}$")]
    iv: Annotated[str, Field(pattern=r"^[A-Za-z0-9_=-]{16}$")]
    box: Annotated[str, Field(min_length=24, max_length=24_000, pattern=r"^[A-Za-z0-9_=-]+$")]


def new_key() -> str:
    return "oanp_" + secrets.token_urlsafe(32)


def key_hash(key: str) -> str:
    return hashlib.sha256(key.encode()).hexdigest()
