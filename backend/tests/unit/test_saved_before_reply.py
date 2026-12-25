"""Writes are saved before the caller hears they worked, and blank publisher names never make a page."""

import re
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

from app.api.v1 import negotiations
from app.catalogue import live
from app.catalogue.identity import publisher_slug

API = Path(negotiations.__file__).parent


def test_every_route_commits_before_replying():
    uses = [(p.name, m) for p in API.glob("*.py") for m in re.findall(r"Depends\(get_db_session[^)]*\)", p.read_text("utf8"))]
    assert len(uses) > 50
    assert [u for u in uses if 'scope="function"' not in u[1]] == []


def test_a_failed_save_is_not_reported_as_success(monkeypatch):
    from app.core import dependencies

    class Session:
        async def get(self, *_):
            return None

    async def failing_db():
        yield Session()
        raise RuntimeError("commit failed")

    monkeypatch.setattr(dependencies, "get_db", failing_db)

    async def create(*_, **__):
        return {"negotiation_id": "n", "status": "proposed", "session_token": "t", "expires_at": "2026-01-01T00:00:00",
                "created_at": "2026-01-01T00:00:00"}

    monkeypatch.setattr(negotiations.negotiation_service, "create_proposal", create)
    app = FastAPI()
    app.include_router(negotiations.router, prefix="/v1")
    app.dependency_overrides[dependencies.get_current_subject] = lambda: {"agent_id": str(uuid4()), "scopes": ["agent:all"]}
    r = TestClient(app, raise_server_exceptions=False).post(
        "/v1/negotiations", json={"target_id": str(uuid4()), "capability": "x", "proposed_payload_schema": {}})
    assert r.status_code == 500


@pytest.mark.asyncio
async def test_negotiating_with_an_unknown_agent_is_a_404():
    async def get(*_):
        return None

    body = negotiations.NegotiationProposalRequest(target_id=str(uuid4()), capability="x", proposed_payload_schema={})
    with pytest.raises(HTTPException) as e:
        await negotiations.create_proposal(body, SimpleNamespace(get=get), {"agent_id": str(uuid4())})
    assert e.value.status_code == 404


@pytest.mark.parametrize("name,slug", [("Hugging Face", "hugging-face"), (None, ""), ("", ""), ("智谱", ""), ("--", "")])
def test_publisher_slug(name, slug):
    assert publisher_slug(name) == slug


def test_listings_without_a_publisher_do_not_break_the_publishers_page(tmp_path, monkeypatch):
    from app.local import api
    from app.local.store import Store

    s = Store(tmp_path / "c.json")
    monkeypatch.setattr(api, "store", s)
    for i, who in enumerate((None, "智谱", "Acme")):
        s.upsert({**live.map_space({"id": f"a/b{i}", "cardData": {"title": f"T{i}"}}, "voice"), "publisher": who})
    assert len(s.resources) == 3
    out = TestClient(api.app).get("/v1/catalogue/publishers").json()["publishers"]
    assert out == [{"slug": "acme", "name": "Acme", "count": 1}]
