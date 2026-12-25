"""Local agent identities: Ed25519 keys, manifest signing and the on-disk keystore.

Private keys are generated and stored on the user's machine only
(``~/.openagentnet/agents/<agent_id>.json`` by default, override with ``OAN_HOME``).
They are never sent to the network.
"""

from __future__ import annotations

import base64
import json
import os
import re
import time
import uuid
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from canonicaljson import encode_canonical_json
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

SLUG = re.compile(r"^[a-z0-9-]+$")


def slugify(value: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")
    return slug[:100]


def oan_home() -> Path:
    return Path(os.environ.get("OAN_HOME") or Path.home() / ".openagentnet")


def public_key_string(key: Ed25519PrivateKey) -> str:
    raw = key.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
    return "ed25519:" + base64.b64encode(raw).decode()


def sign(key: Ed25519PrivateKey, payload: bytes) -> str:
    return "base64url:" + base64.urlsafe_b64encode(key.sign(payload)).decode()


def private_key_pem(key: Ed25519PrivateKey) -> str:
    return key.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    ).decode()


def load_private_key(pem: str) -> Ed25519PrivateKey:
    key = serialization.load_pem_private_key(pem.encode(), password=None)
    if not isinstance(key, Ed25519PrivateKey):
        raise ValueError("Not an Ed25519 private key")
    return key


def build_manifest(
    key: Ed25519PrivateKey,
    *,
    name: str,
    description: str,
    endpoint: str,
    capabilities: list[dict[str, Any]],
    display_name: str | None = None,
    version: str = "1.0.0",
    tags: list[str] | None = None,
    owner_name: str | None = None,
) -> dict[str, Any]:
    """Full manifest including every default the backend's model_dump() emits,
    so the canonical bytes we sign match exactly what the registry verifies."""
    return {
        "protocol_version": "0.1.0",
        "name": name,
        "display_name": display_name,
        "version": version,
        "description": description,
        "owner": {"id": str(uuid.uuid4()), "type": "user", "name": owner_name or "anonymous"},
        "capabilities": [
            {
                "name": cap["name"],
                "description": cap["description"],
                "input_schema": cap.get("input_schema") or {"type": "object"},
                "output_schema": cap.get("output_schema") or {"type": "object"},
                "tags": list(cap.get("tags") or []),
                "latency_estimate_ms": cap.get("latency_estimate_ms"),
                "cost_estimate": cap.get("cost_estimate"),
            }
            for cap in capabilities
        ],
        "endpoint": endpoint,
        "health_endpoint": None,
        "public_key": public_key_string(key),
        "permissions_required": [],
        "permissions_offered": [],
        "tags": list(tags or []),
        "metadata": {"shared_via": "oan-mcp"},
    }


def registration_proof(key: Ed25519PrivateKey, manifest: dict[str, Any]) -> dict[str, str]:
    timestamp = datetime.now(UTC).isoformat()
    return {"timestamp": timestamp, "signature": sign(key, encode_canonical_json(manifest) + timestamp.encode())}


def login_proof(key: Ed25519PrivateKey, agent_id: str) -> dict[str, str]:
    """Body for POST /v1/auth/token (signs ``oan-auth:{agent_id}:{timestamp}``)."""
    timestamp = datetime.now(UTC).isoformat()
    return {
        "agent_id": agent_id,
        "timestamp": timestamp,
        "signature": sign(key, f"oan-auth:{agent_id}:{timestamp}".encode()),
    }


def token_expiry(token: str) -> float:
    """Unverified ``exp`` claim of a JWT (0 if unreadable). Used only to decide when to refresh."""
    try:
        payload = token.split(".")[1]
        payload += "=" * (-len(payload) % 4)
        return float(json.loads(base64.urlsafe_b64decode(payload))["exp"])
    except Exception:
        return 0.0


@dataclass
class StoredAgent:
    agent_id: str
    did: str
    name: str
    display_name: str | None
    base_url: str
    private_key_pem: str
    token: str = ""
    created_at: str = ""

    @property
    def key(self) -> Ed25519PrivateKey:
        return load_private_key(self.private_key_pem)

    def token_valid(self, margin_seconds: int = 60) -> bool:
        return bool(self.token) and token_expiry(self.token) - margin_seconds > time.time()

    def summary(self) -> dict[str, Any]:
        return {
            "agent_id": self.agent_id,
            "did": self.did,
            "name": self.name,
            "display_name": self.display_name,
            "network": self.base_url,
            "created_at": self.created_at,
        }


def _write_private(path: Path, data: dict[str, Any]) -> None:
    """Replace a file in one step, readable only by its owner from the first byte."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    with os.fdopen(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w", encoding="utf-8") as fh:
        json.dump(data, fh, indent=2)
    os.replace(tmp, path)


class ProfileStore:
    """The profile this computer publishes on, one per network, in ``~/.openagentnet/profiles``."""

    def __init__(self, root: Path | None = None):
        self.root = (root or oan_home()) / "profiles"

    def _path(self, base_url: str) -> Path:
        return self.root / f"{slugify(base_url.split('://', 1)[-1])}.json"

    def save(self, base_url: str, handle: str, key: str) -> Path:
        path = self._path(base_url)
        _write_private(path, {"handle": handle, "key": key, "base_url": base_url})
        return path

    def get(self, base_url: str) -> dict[str, str] | None:
        try:
            data = json.loads(self._path(base_url).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
        return data if data.get("key") and data.get("base_url") == base_url else None


class KeyStore:
    def __init__(self, root: Path | None = None):
        self.root = (root or oan_home()) / "agents"

    def _path(self, agent_id: str) -> Path:
        if not re.fullmatch(r"[0-9a-fA-F-]{36}", agent_id):
            raise ValueError("Invalid agent id")
        return self.root / f"{agent_id}.json"

    def save(self, agent: StoredAgent) -> Path:
        path = self._path(agent.agent_id)
        _write_private(path, asdict(agent))
        return path

    def all(self) -> list[StoredAgent]:
        if not self.root.exists():
            return []
        agents = []
        for path in self.root.glob("*.json"):
            try:
                agents.append(StoredAgent(**json.loads(path.read_text(encoding="utf-8"))))
            except (ValueError, TypeError):
                continue
        return sorted(agents, key=lambda a: a.created_at, reverse=True)

    def find(self, ref: str | None, base_url: str | None = None) -> StoredAgent | None:
        """Look up by agent id, DID or name; ``None`` means the most recent agent."""
        agents = [a for a in self.all() if base_url is None or a.base_url == base_url]
        if not agents:
            return None
        if not ref:
            return agents[0]
        ref = ref.strip()
        for a in agents:
            if ref in (a.agent_id, a.did, a.name):
                return a
        return None
