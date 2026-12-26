"""Proof-of-possession login: POST /v1/auth/token."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from fastapi import HTTPException

from app.api.v1 import common
from app.core.crypto import public_key_to_base64, sign_message
from app.core.security import decode_token
from app.schemas.common import KeyAuthRequest


class _Registry:
    def __init__(self, agent: dict, public_key):
        self.agent = agent
        self.public_key = public_key

    async def get_agent(self, _db, agent_id):
        return self.agent if agent_id == self.agent["agent_id"] else None

    async def verify_agent_signature(self, _db, _agent_id, message, signature):
        from app.core.crypto import verify_signature

        return verify_signature(self.public_key, signature, message)


@pytest.fixture
def agent_setup(monkeypatch):
    key = Ed25519PrivateKey.generate()
    agent_id = str(uuid.uuid4())
    agent = {
        "agent_id": agent_id,
        "did": f"did:iap:{agent_id}",
        "status": "active",
        "public_key": public_key_to_base64(key.public_key()),
    }
    monkeypatch.setattr(common, "registry_service", _Registry(agent, key.public_key()))
    seen: set[str] = set()

    async def claim(signature: str) -> bool:
        if signature in seen:
            return False
        seen.add(signature)
        return True

    monkeypatch.setattr(common, "_claim_auth_signature", claim)
    return key, agent


def _request(key, agent_id, timestamp=None):
    ts = timestamp or datetime.now(UTC).isoformat()
    sig = sign_message(key, common.key_auth_message(agent_id, ts))
    return KeyAuthRequest(agent_id=agent_id, timestamp=ts, signature=sig)


@pytest.mark.asyncio
async def test_valid_signature_issues_token(agent_setup):
    key, agent = agent_setup
    resp = await common.issue_token_with_key(_request(key, agent["agent_id"]), db=None)
    claims = decode_token(resp.api_token)
    assert claims["agent_id"] == agent["agent_id"]
    assert claims["sub"] == agent["did"]
    assert "agent:all" in claims["scopes"]


@pytest.mark.asyncio
async def test_replayed_signature_rejected(agent_setup):
    key, agent = agent_setup
    body = _request(key, agent["agent_id"])
    await common.issue_token_with_key(body, db=None)
    with pytest.raises(HTTPException) as exc:
        await common.issue_token_with_key(body, db=None)
    assert exc.value.status_code == 401


@pytest.mark.asyncio
async def test_wrong_key_rejected(agent_setup):
    _key, agent = agent_setup
    other = Ed25519PrivateKey.generate()
    with pytest.raises(HTTPException) as exc:
        await common.issue_token_with_key(_request(other, agent["agent_id"]), db=None)
    assert exc.value.status_code == 401


@pytest.mark.asyncio
async def test_stale_timestamp_rejected(agent_setup):
    key, agent = agent_setup
    old = (datetime.now(UTC) - timedelta(minutes=10)).isoformat()
    with pytest.raises(HTTPException) as exc:
        await common.issue_token_with_key(_request(key, agent["agent_id"], old), db=None)
    assert "window" in exc.value.detail


@pytest.mark.asyncio
async def test_fuzzy_agent_id_rejected(agent_setup):
    key, agent = agent_setup
    partial = agent["agent_id"][:8]
    with pytest.raises(HTTPException) as exc:
        await common.issue_token_with_key(_request(key, partial), db=None)
    assert exc.value.status_code == 401


@pytest.mark.asyncio
async def test_suspended_agent_rejected(agent_setup):
    key, agent = agent_setup
    agent["status"] = "suspended"
    with pytest.raises(HTTPException) as exc:
        await common.issue_token_with_key(_request(key, agent["agent_id"]), db=None)
    assert exc.value.status_code == 401
