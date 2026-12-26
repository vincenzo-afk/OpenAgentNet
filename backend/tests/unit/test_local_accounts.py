"""What people follow in the local preview, through the real endpoints."""

from __future__ import annotations

import json
from datetime import timedelta

import httpx
import pytest
from fastapi import FastAPI

from app.intel import accounts
from app.local.accounts import AccountFile, make_router
from app.local.store import Row, Store, now
from tests.people import as_person, as_their_ai, clerk_knows_everyone, user_id


@pytest.fixture
def world(tmp_path, monkeypatch):
    clerk_knows_everyone(monkeypatch)
    store = Store(tmp_path / "catalogue.json")
    app = FastAPI()
    app.include_router(make_router(AccountFile(tmp_path / "accounts.json"), lambda: store))

    def client():
        return httpx.AsyncClient(transport=httpx.ASGITransport(app), base_url="http://localhost:8000/v1/intel")
    client.store, client.path = store, tmp_path / "accounts.json"
    return client


async def test_follows_are_kept_for_whoever_is_signed_in(world):
    ada, bob = as_person("ada"), as_person("bob")
    async with world() as c:
        assert (await c.get("/account")).status_code == 401
        assert (await c.get("/account", headers=ada)).json()["follows"] == {} and not world.path.exists()  # looking keeps nothing
        got = (await c.put("/account", headers=ada, json={"follows": {"resource": ["ollama"]}, "frequency": "daily", "notify": ["trends", "nonsense"]})).json()
        assert got["frequency"] == "daily" and got["notify"] == ["trends"] and "email" not in got
        assert (await c.get("/account", headers=bob)).json()["follows"] == {}
        kept = json.loads(world.path.read_text(encoding="utf-8"))
        assert list(kept) == [user_id("ada")] and kept[user_id("ada")].keys() == {"follows", "frequency", "notify", "last_sent_at", "created_at"}
        assert (await c.delete("/account", headers=as_their_ai("ada"))).status_code == 403
        assert (await c.delete("/account", headers=ada)).status_code == 204
        assert json.loads(world.path.read_text(encoding="utf-8")) == {}


async def test_the_preview_lists_what_changed(world):
    store, at = world.store, now()
    store.resources["ollama"] = Row(slug="ollama", name="Ollama", publisher="Ollama", created_at=at - timedelta(days=90), updated_at=at)
    for i, days in enumerate((1, 40)):
        store.releases[str(i)] = Row(slug="ollama", tag=f"v{i}", url="https://example.com", published_at=at - timedelta(days=days))
    async with world() as c:
        await c.put("/account", headers=as_person("ada"), json={"follows": {"resource": ["ollama"]}})
        d = (await c.get("/account/digest", headers=as_person("ada"))).json()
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
