"""Stopping an agent stops everything it had going, and the record of it cannot be quietly changed."""

from __future__ import annotations

import uuid
from datetime import timedelta
from urllib.parse import urlsplit

import pytest
import sqlalchemy as sa

from app.core.crypto import generate_ed25519_keypair, public_key_to_base64, public_key_to_bytes
from app.core.identifiers import build_did, derive_agent_id_from_bytes
from app.models.agent import Agent
from app.models.federation import FederatedRegistry
from app.models.security import Delegation, Incident, SecurityChain, SecurityEvent
from app.models.task import Task
from app.schemas.federation import AgentMigrationRequest, FederatedAgentRecord, RegistrySyncRequest
from app.security import engine, events
from app.services.federation.service import FederationService

KEY = "AKIAIOSFODNN7EXAMPLE"


async def test_quarantine_ends_everything_and_the_owner_cannot_lift_it(net):
    ada = await net.person("ada")
    bot, peer, helper = await net.bot("bot", ada), await net.bot("peer"), await net.bot("helper")
    await bot.send(peer, "out", code=201)
    await peer.send(bot, "in", code=201)
    await bot.ask("POST", "/security/agent/delegations", {"to": str(helper.id), "capabilities": ["sum"]}, 201)
    path, old = f"/security/platform/agents/{bot.id}/state", bot.headers
    stop = {"state": "QUARANTINED", "reason": "Reported"}
    await net.ask("POST", path, stop, peer.headers, 403)
    done = (await net.ask("POST", path, stop, net.admin(), 200))["done"]
    assert done == {"tasks": 2, "delegations": 1, "questions": 0}
    assert {t.status for t in await net.rows(sa.select(Task))} == {"cancelled"}
    assert all(d.revoked_at for d in await net.rows(sa.select(Delegation)))
    await bot.ask("GET", "/tasks/inbox", code=401)
    await peer.send(bot, "again")
    assert len(await net.rows(sa.select(Task))) == 2
    assert await peer.inbox() == []
    await ada.ask("POST", f"/agents/{bot.id}/state", {"state": "NORMAL", "reason": "It is fine"}, 403)
    case = (await ada.ask("GET", "/incidents", code=200))["items"][0]
    await ada.ask("POST", f"/incidents/{case['id']}/appeal", {"reason": "Please look again"}, 200)
    await net.ask("POST", path, {"state": "NORMAL", "reason": "Checked"}, net.admin(), 200)
    case = (await net.rows(sa.select(Incident)))[0]
    assert case.status == "resolved" and len(case.timeline) == 3
    await net.ask("GET", "/tasks/inbox", None, old, 401)  # the old sign-in stays ended


async def test_an_owner_stops_and_starts_their_own(net):
    ada = await net.person("ada")
    bot, peer = await net.bot("bot", ada), await net.bot("peer")
    await ada.ask("POST", f"/agents/{bot.id}/state", {"state": "QUARANTINED", "reason": "Odd"}, 200)
    await bot.send(peer, code=401)
    await ada.ask("POST", f"/agents/{bot.id}/state", {"state": "NORMAL", "reason": "Fine"}, 200)
    await peer.send(bot, code=201)


async def test_an_agent_that_keeps_leaking_stops_itself_and_only_itself(net):
    ada, bob = await net.person("ada"), await net.person("bob")
    leaky, victim = await net.bot("leaky", ada), await net.bot("victim", bob, access="approved")
    for n in range(3):
        await leaky.send(victim, f"{KEY} {n}", code=403)
    await leaky.send(victim, "x", code=401)
    states = {a["agent_id"]: a["state"] for a in (await ada.ask("GET", "/agents", code=200))["items"]}
    assert states[str(leaky.id)] == "QUARANTINED"
    assert {a["state"] for a in (await bob.ask("GET", "/agents", code=200))["items"]} == {"NORMAL"}
    assert KEY not in str([(i.title, i.timeline) for i in await net.rows(sa.select(Incident))])


async def test_repeated_attempts_lead_to_a_review_first(net):
    ada = await net.person("ada")
    bot, peer = await net.bot("bot", ada), await net.bot("peer")
    for _ in range(10):
        await bot.send(peer, delegation_id=str(uuid.uuid4()), code=403)
    assert (await ada.ask("GET", f"/agents/{bot.id}", code=200))["state"] == "UNDER_REVIEW"
    await bot.send(peer, "ordinary work goes on", code=201)


async def test_a_suspended_person_and_their_agents_are_out(net):
    ada = await net.person("ada")
    bot, peer = await net.bot("bot", ada), await net.bot("peer")
    await bot.send(peer, "before", code=201)
    await net.ask("POST", "/security/platform/people/ada", {"suspended": True, "reason": "Abuse"}, net.admin(), 200)
    await ada.ask("GET", "/overview", code=403)
    await bot.ask("GET", "/security/me", code=401)
    assert await peer.inbox() == []
    await net.ask("POST", "/security/platform/people/ada", {"suspended": False, "reason": "Settled"}, net.admin(), 200)
    await ada.ask("GET", "/overview", code=200)


async def _some(net, n=5):
    a, closed = await net.bot("a"), await net.bot("closed", await net.person("ada"), access="approved")
    for i in range(n):
        await a.send(closed, f"{i}", code=403)


async def _check(net):
    return await net.run(lambda db: events.verify(db, "platform"))


@pytest.mark.parametrize("change", [
    sa.update(SecurityEvent).where(SecurityEvent.seq == 3).values(reason="nothing happened"), sa.update(SecurityEvent).where(SecurityEvent.seq == 3).values(decision="ALLOW"),
    sa.delete(SecurityEvent).where(SecurityEvent.seq == 3), sa.delete(SecurityEvent).where(SecurityEvent.seq == 5), sa.update(SecurityChain).values(hash="0" * 64),
])
async def test_a_changed_or_missing_event_is_noticed(net, change):
    await _some(net)
    assert await _check(net) == {"intact": True, "checked": 5}
    await net.run(lambda db: db.execute(change))
    assert not (await _check(net))["intact"]
    assert not (await net.ask("GET", "/security/platform/record", None, net.admin(), 200))["intact"]


async def test_old_events_go_and_the_rest_still_adds_up(net, monkeypatch):
    await _some(net)
    await net.run(lambda db: db.execute(sa.update(SecurityEvent).where(SecurityEvent.seq <= 2).values(at=engine.utcnow() - timedelta(days=400))))
    assert await net.run(lambda db: events.forget(db, 365)) == 2
    assert await _check(net) == {"intact": True, "checked": 3}
    assert await net.run(lambda db: events.forget(db, -1)) == 3
    assert await _check(net) == {"intact": True, "checked": 0}


async def test_without_a_record_a_refusal_stands_and_a_change_does_not_happen(net, monkeypatch):
    ada = await net.person("ada")
    closed, a, b = await net.bot("closed", ada, access="approved"), await net.bot("a"), await net.bot("b")

    async def fail(*_, **__):
        raise OSError("disk full")

    monkeypatch.setattr(events, "add", fail)
    await a.send(closed, code=403)
    assert await net.rows(sa.select(Task)) == []
    r = None
    try:
        r = await net.http.patch(f"/v1/security/agents/{closed.id}", json={"access": "open"}, headers=ada.headers)
    except OSError:
        pass  # the test client hands the error on; a server answers 500
    assert r is None or r.status_code >= 500
    monkeypatch.undo()


async def test_an_export_holds_what_the_owner_may_see_and_runs_nothing(net):
    ada, bob = await net.person("ada"), await net.person("bob")
    bot = await net.bot("bot", ada)
    await bot.ask("POST", "/security/tools/authorize", {"tool": "=HYPERLINK(1)"}, 403)
    for person, there in ((ada, True), (bob, False)):
        for kind in ("csv", "json"):
            r = await net.http.get(f"/v1/security/events/export?format={kind}", headers=person.headers)
            assert r.status_code == 200 and (str(bot.id) in r.text) is there
            assert not any(cell.strip('"').startswith("=") for line in r.text.splitlines() for cell in line.split(","))


async def test_another_registry_cannot_restart_or_take_over_an_agent(net):
    _, public = generate_ed25519_keypair()
    agent_id = derive_agent_id_from_bytes(public_key_to_bytes(public))
    service = FederationService()
    record = {"agent_id": str(agent_id), "did": build_did(agent_id), "name": "far", "version": "1", "region": "eu", "endpoint": "https://one.example", "public_key": public_key_to_base64(public)}

    async def sync(registry, **changes):
        body = RegistrySyncRequest(source_registry_id=registry, agents=[FederatedAgentRecord(**record | changes)])
        return await net.run(lambda db: service.sync_registry(db, FederatedRegistry(registry_id=registry, region="eu"), body))

    assert (await sync("one"))["accepted"] == 1
    assert (await sync("two", endpoint="https://evil.example"))["rejected"] == 1
    await net.ask("POST", f"/security/platform/agents/{agent_id}/state", {"state": "QUARANTINED", "reason": "Reported"}, net.admin(), 200)
    assert (await sync("one", status="active"))["accepted"] == 1
    await net.run(lambda db: service.migrate_agent(db, str(agent_id), AgentMigrationRequest(target_region="us", target_registry_id="one")))
    agent = (await net.rows(sa.select(Agent)))[0]
    assert agent.status == "suspended" and urlsplit(agent.endpoint).hostname == "one.example"


async def test_stopped_agents_are_not_listed_and_one_report_is_enough(net):
    ada = await net.person("ada")
    bot, peer = await net.bot("bot", ada), await net.bot("peer")
    await ada.ask("POST", f"/agents/{bot.id}/state", {"state": "QUARANTINED", "reason": "Odd"}, 200)
    await peer.ask("GET", "/discover?status=suspended", code=422)
    assert str(bot.id) not in str(await peer.ask("GET", "/discover", code=200))
    await net.http.get(f"/v1/public/agents/{bot.id}")
    assert (await net.http.get(f"/v1/public/agents/{bot.id}")).status_code == 404
    other = await net.bot("other")
    report = {"reported_agent_id": str(other.id), "reason": "It sent odd things"}
    await peer.ask("POST", "/trust/disputes", report, 201)
    assert (await net.http.post("/v1/trust/disputes", json=report, headers=peer.headers)).status_code in (400, 409)
