"""Emails about questions and incidents: only to an address its owner confirmed, and saying nothing private."""

from __future__ import annotations

import re
from datetime import timedelta

import pytest
import sqlalchemy as sa

from app.core.config import get_settings
from app.intel import accounts
from app.models.security import Approval, Incident, SecurityAlert
from app.security import alerts


@pytest.fixture
def mail(monkeypatch):
    sent: list[tuple[str, str, str]] = []

    async def send(to: str, subject: str, body: str) -> None:
        sent.append((to, subject, body))

    monkeypatch.setattr(accounts, "email_configured", lambda: True)
    monkeypatch.setattr(accounts, "send_email", send)
    return sent


async def _signed_up(net, mail, who):
    r = await net.http.put("/v1/security/alerts", json={"email": "Owner@Example.org"}, headers=who.headers)
    assert r.status_code == 200 and r.json()["confirmed"] is False, r.text
    code = re.search(r"code is (\w+)", mail[-1][2]).group(1)
    return code


async def _ago(net, **values):
    async with net.base.request() as db:
        await db.execute(sa.update(SecurityAlert).values(**values))


async def test_nothing_is_sent_before_the_address_is_confirmed(net, mail):
    who = await net.person("ada")
    other = await net.person("bob")
    bot = await net.bot("worker", who)
    code = await _signed_up(net, mail, who)
    await _ago(net, sent_at=alerts._now() - timedelta(hours=1))
    async with net.base.request() as db:
        db.add(Incident(title="A secret name: something", severity="high", handle="ada", timeline=[]))
        for n in range(2):
            db.add(Approval(handle="ada", agent_id=bot.id, operation="tool.use", subject="secret name", digest=str(n), reason="", expires_at=alerts._now() + timedelta(days=1)))
    await alerts.send_due(net.base.request)
    assert len(mail) == 1  # only the code

    assert (await net.http.post("/v1/security/alerts/confirm", json={"code": code}, headers=other.headers)).status_code == 422
    assert (await net.http.post("/v1/security/alerts/confirm", json={"code": "00"}, headers=who.headers)).status_code == 422
    r = await net.http.post("/v1/security/alerts/confirm", json={"code": code.upper()}, headers=who.headers)
    assert r.json()["confirmed"] is True
    assert (await net.http.get("/v1/security/alerts", headers=other.headers)).json()["email"] is None

    await _ago(net, sent_at=alerts._now() - timedelta(hours=1))
    await alerts.send_due(net.base.request)
    await alerts.send_due(net.base.request)  # told once
    assert len(mail) == 2
    to, subject, body = mail[1]
    assert to == "owner@example.org" and subject == "2 questions wait for your answer and 1 new incident" and "secret name" not in body
    assert f"{get_settings().site_url}/security/incidents" in body and "/security/permissions" in body


async def test_a_code_cannot_be_guessed_or_asked_for_again_and_again(net, mail):
    who = await net.person("ada")
    code = await _signed_up(net, mail, who)
    assert (await net.http.put("/v1/security/alerts", json={"email": "someone@example.org"}, headers=who.headers)).status_code == 409
    for _ in range(5):
        assert (await net.http.post("/v1/security/alerts/confirm", json={"code": "ffff"}, headers=who.headers)).status_code == 422
    assert (await net.http.post("/v1/security/alerts/confirm", json={"code": code}, headers=who.headers)).status_code == 422
    assert len(mail) == 1


async def test_a_new_address_is_confirmed_again_and_leaving_erases_it(net, mail):
    who = await net.person("ada")
    await net.http.post("/v1/security/alerts/confirm", json={"code": await _signed_up(net, mail, who)}, headers=who.headers)
    r = await net.http.put("/v1/security/alerts", json={"email": "owner@example.org", "incidents": False}, headers=who.headers)
    assert r.json()["confirmed"] is True and r.json()["incidents"] is False and len(mail) == 1  # the same address needs no new code
    await _ago(net, asked_at=alerts._now() - timedelta(hours=1))
    assert (await net.http.put("/v1/security/alerts", json={"email": "new@example.org"}, headers=who.headers)).json()["confirmed"] is False
    assert (await net.http.delete("/v1/security/alerts", headers=who.headers)).status_code == 204
    assert await net.rows(sa.select(SecurityAlert)) == []


async def test_without_a_mail_server_it_says_so(net):
    who = await net.person("ada")
    assert (await net.http.get("/v1/security/alerts", headers=who.headers)).json()["available"] is False
    assert (await net.http.put("/v1/security/alerts", json={"email": "a@example.org"}, headers=who.headers)).status_code == 503
    assert await net.rows(sa.select(SecurityAlert)) == []
