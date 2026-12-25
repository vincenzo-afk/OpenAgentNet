"""Email accounts in the local preview, through the real endpoints."""

from __future__ import annotations

import json
from datetime import timedelta

import httpx
import pytest
from fastapi import FastAPI

from app.intel import accounts
from app.local.accounts import AccountFile, make_router
from app.local.store import Row, Store, now

HERE = {"host": "localhost:8000", "origin": "http://localhost:3124"}


@pytest.fixture
def world(tmp_path, monkeypatch):
    monkeypatch.setattr(accounts, "email_configured", lambda: False)
    store = Store(tmp_path / "catalogue.json")
    app = FastAPI()
    app.include_router(make_router(AccountFile(tmp_path / "accounts.json"), lambda: store))

    def client(ip="127.0.0.1", **headers):
        return httpx.AsyncClient(transport=httpx.ASGITransport(app, client=(ip, 1)), base_url="http://localhost:8000/v1/intel",
                                 headers={**HERE, **headers})
    client.store, client.path = store, tmp_path / "accounts.json"
    return client


async def _join(c, email="Me@Example.com"):
    r = await c.post("/submit/account-link", json={"email": email, "follows": {"resource": ["ollama"]}})
    assert r.status_code == 202, r.text
    return {"X-Account-Token": r.json()["token"]}


async def test_sign_in_change_and_delete(world):
    async with world() as c:
        assert (await c.get("/account-options")).json() == {"email": False, "direct": True}
        me = await _join(c)
        got = (await c.get("/account", headers=me)).json()
        assert got["email"] == "me@example.com" and got["follows"] == {"resource": ["ollama"]} and got["confirmed_at"]
        got = (await c.put("/account", headers=me, json={"frequency": "daily", "notify": ["trends", "nonsense"]})).json()
        assert got["frequency"] == "daily" and got["notify"] == ["trends"]
        assert me["X-Account-Token"] not in world.path.read_text(encoding="utf-8")
        assert (await c.delete("/account", headers=me)).status_code == 204
        assert (await c.get("/account", headers=me)).status_code == 401
        assert json.loads(world.path.read_text(encoding="utf-8")) == {}


async def test_a_new_link_replaces_the_old_one_and_keeps_what_was_followed(world):
    async with world() as c:
        old = await _join(c)
        new = await _join(c)
        assert (await c.get("/account", headers=old)).status_code == 401
        assert (await c.get("/account", headers=new)).json()["follows"] == {"resource": ["ollama"]}
        assert (await c.get("/account")).status_code == 401


@pytest.mark.parametrize("ip,headers", [
    ("192.168.1.9", {}),  # another computer
    ("127.0.0.1", {"host": "evil.example:8000"}),  # a web page that points its own name at this computer
    ("127.0.0.1", {"origin": "https://evil.example"}),
    ("127.0.0.1", {"sec-fetch-site": "cross-site"}),
])
async def test_the_link_is_shown_only_on_this_computer(world, ip, headers):
    async with world(ip, **headers) as c:
        r = await c.post("/submit/account-link", json={"email": "a@b.co"})
        assert r.status_code == 503 and "token" not in r.json()
        assert (await c.get("/account-options")).json()["direct"] is False


async def test_with_a_mail_server_the_link_is_only_emailed(world, monkeypatch):
    sent = []

    async def send(to, subject, body):
        sent.append((to, body))

    monkeypatch.setattr(accounts, "email_configured", lambda: True)
    monkeypatch.setattr(accounts, "send_email", send)
    async with world() as c:
        r = await c.post("/submit/account-link", json={"email": "a@b.co"})
        assert r.json()["status"] == "sent" and "token" not in r.json()
        token = sent[0][1].split("#token=")[1].split()[0]
        assert (await c.get("/account", headers={"X-Account-Token": token})).status_code == 200


async def test_the_preview_lists_what_changed(world):
    store, at = world.store, now()
    store.resources["ollama"] = Row(slug="ollama", name="Ollama", publisher="Ollama", created_at=at - timedelta(days=90), updated_at=at)
    for i, days in enumerate((1, 40)):
        store.releases[str(i)] = Row(slug="ollama", tag=f"v{i}", url="https://example.com", published_at=at - timedelta(days=days))
    async with world() as c:
        d = (await c.get("/account/digest", headers=await _join(c))).json()
    assert [r["tag"] for r in d["releases"]] == ["v0"]


def test_the_password_goes_only_to_a_checked_mail_server(monkeypatch):
    import smtplib
    import ssl
    from types import SimpleNamespace

    calls = []

    class Fake:
        def __init__(self, host, port, timeout, context=None):
            calls.append((type(self).__name__, port, context))

        def __enter__(self):
            return self

        def __exit__(self, *_):
            return False

        def starttls(self, context):
            calls.append(("starttls", context))

        def login(self, *_):
            calls.append("login")

        def send_message(self, _):
            calls.append("sent")

    class Direct(Fake):
        pass

    monkeypatch.setattr(smtplib, "SMTP", Fake)
    monkeypatch.setattr(smtplib, "SMTP_SSL", Direct)
    for port in (587, 465):
        monkeypatch.setattr(accounts, "get_settings", lambda port=port: SimpleNamespace(
            smtp_host="mail", smtp_port=port, smtp_from="a@b.co", smtp_user="u", smtp_password="p", smtp_starttls=True))
        accounts._send_sync("c@d.co", "s", "b")
    assert calls[1][0] == "starttls" and calls[1][1].verify_mode == ssl.CERT_REQUIRED and calls[2:4] == ["login", "sent"]
    assert calls[4][:2] == ("Direct", 465) and calls[4][2].check_hostname and calls[5:] == ["login", "sent"]
