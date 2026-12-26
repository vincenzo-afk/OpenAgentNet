"""The pass that lets one computer join after its owner clicked Connect."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import httpx
import jwt
import pytest
from fastapi import FastAPI

from app.api.v1 import computers
from app.api.v1.profiles import get_store
from app.api.v1.profiles import router as profiles
from app.core.config import get_settings
from app.core.security import create_access_token, decode_token
from app.profiles.stores import FileStore
from tests.people import as_person, as_their_ai, clerk_knows_everyone, user_id

KEY, OTHER = "ed25519:" + "A" * 43 + "=", "ed25519:" + "B" * 43 + "="


@pytest.fixture
async def site(tmp_path, monkeypatch):
    clerk_knows_everyone(monkeypatch)
    app = FastAPI()
    app.include_router(profiles, prefix="/v1")
    app.include_router(computers.router, prefix="/v1")
    store = FileStore(tmp_path / "profiles.json")
    app.dependency_overrides[get_store] = lambda: store
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app), base_url="http://t/v1") as client:
        yield client


async def test_only_the_person_can_say_yes_and_only_for_one_key(site):
    ask = {"json": {"key": KEY}}
    assert (await site.post("/computers/pass", **ask)).status_code == 401
    assert (await site.post("/computers/pass", headers=as_person("ada"), **ask)).status_code == 404  # no page yet
    await site.post("/profiles", json={"handle": "ada", "name": "Ada"}, headers=as_person("ada"))
    assert (await site.post("/computers/pass", headers=as_their_ai("ada"), **ask)).status_code == 403
    assert (await site.post("/computers/pass", headers=as_person("ada"), json={"key": "nonsense"})).status_code == 422
    given = (await site.post("/computers/pass", headers=as_person("ada"), **ask)).json()["pass"]
    who = computers.read_pass(given, KEY)
    assert who and who.id == user_id("ada") and isinstance(who, computers.ThroughPass)
    assert computers.read_pass(given, OTHER) is None and computers.read_pass(given, None) is None
    assert decode_token(given) is None  # it opens nothing else


def test_old_and_other_tokens_are_no_pass():
    s = get_settings()

    def made(**change):
        said = {"aud": computers.FOR, "sub": user_id("ada"), "key": KEY, "exp": datetime.now(UTC) + timedelta(minutes=1), **change}
        return jwt.encode({k: v for k, v in said.items() if v is not None}, s.jwt_private_key, algorithm=s.jwt_algorithm)

    assert computers.read_pass(made(), KEY)
    for wrong in ({"exp": datetime.now(UTC) - timedelta(seconds=1)}, {"exp": None}, {"aud": "else"}, {"aud": None}, {"sub": "agent"}):
        assert computers.read_pass(made(**wrong), KEY) is None
    assert computers.read_pass(create_access_token(user_id("ada")), KEY) is None and computers.read_pass("a.b.c", KEY) is None


def test_a_class_joins_from_one_network_and_everybody_counts_alone():
    from types import SimpleNamespace

    from app.core.rate_limit import RateLimitMiddleware

    s, limiter = get_settings(), RateLimitMiddleware(None)

    def who(token, path="/v1/agents/register"):
        return limiter._get_client_id(SimpleNamespace(url=SimpleNamespace(path=path), headers={"Authorization": f"Bearer {token}"}, client=SimpleNamespace(host="1.2.3.4")))

    def given(name):
        said = {"aud": computers.FOR, "sub": user_id(name), "key": KEY, "exp": datetime.now(UTC) + timedelta(minutes=1)}
        return jwt.encode(said, s.jwt_private_key, algorithm=s.jwt_algorithm)

    assert who(given("ada")) != who(given("bob")) and user_id("ada") in who(given("ada"))
    assert who("made.up.pass") == who(given("ada"), "/v1/agents") == "1.2.3.4"
