"""Emails about questions and incidents: only to the address confirmed at Clerk, and saying nothing private."""

from __future__ import annotations

from datetime import timedelta

import pytest
import sqlalchemy as sa

from app.core import clerk
from app.core.config import get_settings
from app.intel import accounts
from app.models.security import Approval, Incident, SecurityAlert
from app.security import alerts
from tests.people import user_id


@pytest.fixture
def mail(monkeypatch):
    sent: list[tuple[str, str, str]] = []

    async def send(to: str, subject: str, body: str) -> None:
        sent.append((to, subject, body))

    monkeypatch.setattr(accounts, "email_configured", lambda: True)
    monkeypatch.setattr(accounts, "send_email", send)

    async def email_of(user: str) -> str | None:
        if user == user_id("gone"):
            raise clerk.Gone(user)
        return "owner@example.org" if user == user_id("ada") else None

    monkeypatch.setattr(clerk, "email_of", email_of)
    return sent


async def _an_hour_ago(net):
    async with net.base.request() as db:
        await db.execute(sa.update(SecurityAlert).values(sent_at=alerts._now() - timedelta(hours=1)))


async def _trouble(net, who, bot):
    async with net.base.request() as db:
        db.add(Incident(title="A secret name: something", severity="high", handle=who.handle, timeline=[]))
        for n in range(2):
            db.add(Approval(handle=who.handle, agent_id=bot.id, operation="tool.use", subject="secret name", digest=f"{who.handle}{n}", reason="", expires_at=alerts._now() + timedelta(days=1)))


async def test_one_email_says_how_many_and_where_but_not_what(net, mail):
    who = await net.person("ada")
    bot = await net.bot("worker", who)
    await _trouble(net, who, bot)
    await alerts.send_due(net.base.request)
    assert mail == []  # nobody asked for emails yet
    r = await net.http.put("/v1/security/alerts", json={}, headers=who.headers)
    assert r.json() == {"available": True, "on": True, "approvals": True, "incidents": True}
    await _an_hour_ago(net)
    await alerts.send_due(net.base.request)
    await alerts.send_due(net.base.request)  # told once
    assert len(mail) == 1
    to, subject, body = mail[0]
    assert to == "owner@example.org" and subject == "2 questions wait for your answer and 1 new incident" and "secret name" not in body
    assert f"{get_settings().site_url}/security/incidents" in body and "/security/permissions" in body


async def test_without_a_confirmed_address_nothing_is_sent_and_a_closed_account_is_forgotten(net, mail):
    for handle in ("bob", "gone"):
        who = await net.person(handle)
        await _trouble(net, who, await net.bot(f"of-{handle}", who))
        assert (await net.http.put("/v1/security/alerts", json={"incidents": False}, headers=who.headers)).json()["incidents"] is False
    await _an_hour_ago(net)
    await alerts.send_due(net.base.request)
    assert mail == [] and [r.handle for r in await net.rows(sa.select(SecurityAlert))] == ["bob"]


async def test_the_choice_can_be_taken_back(net, mail):
    who = await net.person("ada")
    await net.http.put("/v1/security/alerts", json={}, headers=who.headers)
    assert (await net.http.delete("/v1/security/alerts", headers=who.headers)).status_code == 204
    assert await net.rows(sa.select(SecurityAlert)) == []


async def test_without_a_mail_server_it_says_so(net):
    who = await net.person("ada")
    assert (await net.http.get("/v1/security/alerts", headers=who.headers)).json()["available"] is False
    assert (await net.http.put("/v1/security/alerts", json={}, headers=who.headers)).status_code == 503
    assert await net.rows(sa.select(SecurityAlert)) == []
