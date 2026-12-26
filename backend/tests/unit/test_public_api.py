"""Unauthenticated hub routes expose agent cards only."""

from __future__ import annotations

import uuid

import pytest
from fastapi import HTTPException

from app.api.v1 import public

PRIVATE_FIELDS = {"endpoint", "public_key", "metadata", "owner", "health_endpoint"}
AGENT_ID = str(uuid.uuid4())


def _agent(status="active"):
    return {
        "agent_id": AGENT_ID,
        "did": f"did:iap:{AGENT_ID}",
        "name": "sum",
        "display_name": "Summarizer",
        "version": "1.0.0",
        "description": "Summarizes",
        "status": status,
        "region": "local",
        "endpoint": "https://secret.internal/tasks",
        "public_key": "ed25519:AAAA",
        "metadata": {"owner_email": "x@example.com"},
        "capabilities": [
            {"name": "summarize", "description": "Sum", "input_schema": {"type": "object"}, "output_schema": {}, "cost_estimate": {"usd": 1}}
        ],
        "tags": ["nlp"],
        "created_at": "2026-01-01T00:00:00",
    }


class _Discovery:
    def __init__(self, agents):
        self.agents = agents
        self.kwargs = None

    async def search(self, _db, **kwargs):
        self.kwargs = kwargs
        return {"total": len(self.agents), "agents": self.agents}


class _Registry:
    def __init__(self, agent):
        self.agent = agent

    async def get_agent(self, _db, agent_id):
        return self.agent if self.agent and agent_id == self.agent["agent_id"] else None


class _Result:
    def scalar_one_or_none(self):
        return 0.91


class _DB:
    async def execute(self, _stmt):
        return _Result()


@pytest.mark.asyncio
async def test_list_returns_cards_without_private_fields(monkeypatch):
    item = {**_agent(), "capabilities": ["summarize"], "trust_score": 0.9}
    fake = _Discovery([item])
    monkeypatch.setattr(public, "discovery_service", fake)
    out = await public.list_public_agents(db=None, sort="drop table", limit=10)
    assert out["agents"][0]["capabilities"] == ["summarize"]
    assert not PRIVATE_FIELDS & out["agents"][0].keys()
    assert fake.kwargs["sort"] == "trust_score:desc"  # unknown sorts fall back
    assert fake.kwargs["filters"] == {"status": "active"}


@pytest.mark.asyncio
async def test_detail_hides_endpoint_key_and_metadata(monkeypatch):
    monkeypatch.setattr(public, "registry_service", _Registry(_agent()))
    out = await public.get_public_agent(AGENT_ID, db=_DB())
    assert out["trust_score"] == 0.91
    assert out["capabilities"][0] == {"name": "summarize", "description": "Sum", "input_schema": {"type": "object"}, "output_schema": {}}
    assert not PRIVATE_FIELDS & out.keys()
    assert "secret.internal" not in repr(out)


@pytest.mark.asyncio
@pytest.mark.parametrize("ref", ["not-a-uuid", str(uuid.uuid4())])
async def test_detail_unknown_agent_404(monkeypatch, ref):
    monkeypatch.setattr(public, "registry_service", _Registry(_agent()))
    with pytest.raises(HTTPException) as exc:
        await public.get_public_agent(ref, db=_DB())
    assert exc.value.status_code == 404


@pytest.mark.asyncio
async def test_suspended_agent_hidden(monkeypatch):
    monkeypatch.setattr(public, "registry_service", _Registry(_agent("suspended")))
    with pytest.raises(HTTPException):
        await public.get_public_agent(AGENT_ID, db=_DB())
