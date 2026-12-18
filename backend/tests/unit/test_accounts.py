import asyncio

import pytest

from app.intel import accounts


def test_clean_follows_drops_unknown_kinds_and_duplicates():
    f = accounts.clean_follows({"resource": ["a", "a", " ", "b"], "evil": ["x"], "topic": "notalist"})
    assert f == {"resource": ["a", "b"]}


def test_render_lists_only_recorded_items():
    d = {"releases": [{"name": "Ollama", "tag": "v1", "url": "https://x/r", "resource": "ollama"}],
         "resources": [], "papers": [{"slug": "arxiv-1", "title": "T", "url": "u"}], "hackathons": []}
    body = accounts.render(d, "http://site/account")
    assert "Ollama v1  https://x/r" in body and "/research/arxiv-1" in body and "http://site/account" in body
    assert accounts.render({"releases": [], "resources": [], "papers": [], "hackathons": []}, "u") is None


def test_sign_in_refused_without_smtp(monkeypatch):
    monkeypatch.setattr(accounts, "email_configured", lambda: False)
    with pytest.raises(accounts.EmailUnavailable):
        asyncio.run(accounts.request_link(None, "a@b.co"))
    with pytest.raises(ValueError):
        asyncio.run(accounts.request_link(None, "not-an-email"))


def test_sign_in_stores_only_token_hash_and_emails_link(monkeypatch):
    sent, added = [], []

    class Res:
        def scalar_one_or_none(self):
            return None

    class DB:
        async def execute(self, *_):
            return Res()

        def add(self, row):
            added.append(row)

        async def commit(self):
            pass

    async def fake_send(to, subject, body):
        sent.append((to, body))

    monkeypatch.setattr(accounts, "email_configured", lambda: True)
    monkeypatch.setattr(accounts, "send_email", fake_send)
    asyncio.run(accounts.request_link(DB(), " A@B.co ", {"resource": ["ollama"]}, "daily"))
    row = added[0]
    assert row.email == "a@b.co" and row.frequency == "daily" and row.follows == {"resource": ["ollama"]}
    token = sent[0][1].split("#token=")[1].split()[0]
    assert row.token_hash == accounts.hash_token(token) and token not in row.token_hash
