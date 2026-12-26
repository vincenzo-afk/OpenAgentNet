"""Clerk's session tokens and API keys, checked as they arrive. Clerk itself is played by a small stand-in."""

from __future__ import annotations

import base64
import json
import time

import httpx
import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi import FastAPI

from app.core import clerk
from app.core.config import Settings

HOST = "calm-owl-1.clerk.accounts.dev"
SITE = "https://site.example"
ADA = "user_2abcDEF345ghiJKL678mnoPQR90"
KEY = "ak_" + "k" * 40
OURS, THEIRS = (rsa.generate_private_key(public_exponent=65537, key_size=2048) for _ in range(2))


class FakeClerk:
    def __init__(self):
        self.asked: list[str] = []
        self.down = False
        self.keys = {KEY: {"subject": ADA, "revoked": False, "expired": False}}
        self.users = {}

    def __call__(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path
        self.asked.append(path)
        assert request.url.host == "api.clerk.com" and request.headers["authorization"] == "Bearer sk_test_x"
        if self.down:
            return httpx.Response(503)
        if path == "/v1/jwks":
            jwk = json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(OURS.public_key()))
            return httpx.Response(200, json={"keys": [{**jwk, "kid": "k1", "alg": "RS256", "use": "sig"}]})
        if path == "/v1/api_keys/verify":
            found = self.keys.get(json.loads(request.content)["secret"])
            return httpx.Response(200, json=found) if found else httpx.Response(404, json={"errors": []})
        user = self.users.get(path.rsplit("/", 1)[1])
        return httpx.Response(200, json=user) if user else httpx.Response(404, json={"errors": []})


@pytest.fixture
def there(monkeypatch):
    fake = FakeClerk()
    real = httpx.AsyncClient
    publishable = "pk_test_" + base64.b64encode(f"{HOST}$".encode()).decode().rstrip("=")
    fake.settings = Settings(_env_file=None, clerk_secret_key="sk_test_x", clerk_publishable_key=publishable, site_url=SITE, cors_origins=[], serverless=True)
    monkeypatch.setattr(clerk, "get_settings", lambda: fake.settings)
    monkeypatch.setattr(clerk.httpx, "AsyncClient", lambda **k: real(**{"transport": httpx.MockTransport(fake), **k}))
    monkeypatch.setattr(clerk, "_public", (float("-inf"), {}))
    monkeypatch.setattr(clerk, "_checked", {})
    return fake


def _token(key=OURS, kid="k1", alg="RS256", **changes):
    now = int(time.time())
    said = {"iss": f"https://{HOST}", "sub": ADA, "azp": SITE, "iat": now, "nbf": now, "exp": now + 60, **changes}
    return jwt.encode({k: v for k, v in said.items() if v is not None}, key, algorithm=alg, headers={"kid": kid})


async def test_somebody_signed_in_is_known_and_the_public_keys_are_read_once(there):
    assert await clerk.verify(_token()) == (ADA, False)
    assert await clerk.verify(_token()) == (ADA, False)
    assert there.asked == ["/v1/jwks"]


@pytest.mark.parametrize("changes", [
    {"exp": int(time.time()) - 60}, {"nbf": int(time.time()) + 600}, {"iss": "https://other.clerk.accounts.dev"}, {"azp": "https://evil.example"},
    {"azp": None}, {"exp": None}, {"sub": "org_2abcDEF345ghiJKL678mnoPQR90"}, {"sts": "pending"}, {"key": THEIRS}, {"kid": "k2"},
    {"azp": "http://localhost:3000"},  # a page on somebody's computer cannot act on the public site
])
async def test_other_tokens_are_refused(there, changes):
    assert await clerk.verify(_token(**changes)) is None


async def test_a_token_cannot_choose_how_it_is_checked(there):
    now = int(time.time())
    said = {"iss": f"https://{HOST}", "sub": ADA, "azp": SITE, "iat": now, "nbf": now, "exp": now + 60}
    assert await clerk.verify(jwt.encode(said, None, algorithm="none", headers={"kid": "k1"})) is None
    assert await clerk.verify(jwt.encode(said, "x" * 40, algorithm="HS256", headers={"kid": "k1"})) is None
    for junk in ("", "a.b.c", "x" * 9000, "ak_short", "oanp_old"):
        assert await clerk.verify(junk) is None


async def test_local_pages_count_only_on_an_own_server(there):
    there.settings = there.settings.model_copy(update={"serverless": False})
    assert await clerk.verify(_token(azp="http://localhost:3124")) == (ADA, False)
    assert await clerk.verify(_token(azp="http://localhost.evil.example")) is None


async def test_unknown_key_names_do_not_make_the_server_ask_again_and_again(there):
    for n in range(5):
        assert await clerk.verify(_token(kid=f"other{n}")) is None
    assert there.asked == ["/v1/jwks"]


async def test_an_ai_agent_uses_an_api_key_until_it_is_taken_back(there, monkeypatch):
    assert await clerk.verify(KEY) == (ADA, True) == await clerk.verify(KEY)
    assert there.asked == ["/v1/api_keys/verify"]  # remembered for a minute
    assert KEY not in repr(clerk._checked)
    there.keys[KEY]["revoked"] = True
    later = time.monotonic() + clerk.CHECK_FOR + 1
    monkeypatch.setattr(clerk.time, "monotonic", lambda: later)
    assert await clerk.verify(KEY) is None
    assert await clerk.verify("ak_" + "z" * 40) is None
    there.keys["ak_" + "m" * 40] = {"subject": "mch_2abcDEF345ghiJKL678mnoPQR90", "revoked": False, "expired": False}
    assert await clerk.verify("ak_" + "m" * 40) is None  # a machine's or an organisation's key names no person


async def test_the_address_is_asked_for_and_only_a_confirmed_one_is_used(there):
    def user(state):
        return {"primary_email_address_id": "b", "email_addresses": [
            {"id": "a", "email_address": "old@example.org", "verification": {"status": "verified"}},
            {"id": "b", "email_address": "ada@example.org", "verification": {"status": state}}]}
    there.users[ADA] = user("verified")
    assert await clerk.email_of(ADA) == "ada@example.org"
    there.users[ADA] = user("unverified")
    assert await clerk.email_of(ADA) is None
    with pytest.raises(clerk.Gone):
        await clerk.email_of("user_gone0000000")


async def test_the_answers_people_get(there):
    app = FastAPI()

    @app.get("/me")
    async def me(caller: clerk.SignedIn):
        return caller.id

    @app.delete("/me")
    async def leave(caller: clerk.InPerson):
        return caller.id

    async with httpx.AsyncClient(transport=httpx.ASGITransport(app), base_url="http://t") as c:
        assert (await c.get("/me")).status_code == 401
        assert (await c.get("/me", headers={"Authorization": "Bearer nonsense"})).status_code == 401
        assert (await c.get("/me", headers={"Authorization": f"Bearer {KEY}"})).json() == ADA
        assert (await c.get("/me", headers={"Authorization": "Bearer agents.own.token", clerk.HEADER: _token()})).json() == ADA
        assert (await c.delete("/me", headers={"Authorization": f"Bearer {KEY}"})).status_code == 403
        assert (await c.delete("/me", headers={"Authorization": f"Bearer {_token()}"})).status_code == 200
        there.down = True
        assert (await c.get("/me", headers={"Authorization": "Bearer ak_" + "n" * 40})).status_code == 503  # not a "no": nobody could tell
        there.settings = Settings(_env_file=None, clerk_secret_key="")
        r = await c.get("/me", headers={"Authorization": f"Bearer {KEY}"})
        assert r.status_code == 503 and "not set up" in r.json()["detail"]


def test_the_publishable_key_may_come_under_the_websites_name(monkeypatch):
    monkeypatch.setenv("NEXT_PUBLIC_CLERK_PUBLISHABLE_KEY", "pk_live_x")
    assert Settings(_env_file=None).clerk_publishable_key == "pk_live_x"
