"""Who said it, was it said before, and is it still allowed when it arrives."""

from __future__ import annotations

import uuid
from datetime import timedelta

import jwt
import pytest
import sqlalchemy as sa

from app.core import security, workers
from app.core.crypto import canonical_json_bytes, generate_ed25519_keypair, public_key_to_base64, sign_message
from app.models.agent import Agent
from app.models.security import RevokedToken, Workspace
from app.models.task import Task
from app.models.task_contract import TaskContract
from app.models.task_stream import TaskStreamChunk
from app.security import engine, events, identity
from app.services.marketplace.service import MarketplaceService
from app.services.messaging.service import MessagingService


async def _keys(net, bot):
    private, public = generate_ed25519_keypair()
    await net.run(lambda db: db.execute(sa.update(Agent).where(Agent.id == bot.id).values(public_key=public_key_to_base64(public))))
    return private


async def _send(net, sender, envelope):
    return await net.run(lambda db: MessagingService().send_message(db, envelope, str(sender.id)))


async def test_a_signature_must_fit_the_sender_and_every_word(net):
    a, b, thief = await net.bot("a"), await net.bot("b"), await net.bot("thief")
    key, _ = await _keys(net, a), await _keys(net, thief)
    text = {"to": str(b.id), "task": {"name": "sum", "payload": {"text": "one"}}, "message_id": str(uuid.uuid4()), "ttl_seconds": 60}
    signed = {**text, "signature": sign_message(key, canonical_json_bytes(text))}
    for changed in ({"task": {"name": "wipe", "payload": {}}}, {"to": str(thief.id)}, {"message_id": str(uuid.uuid4())}, {"ttl_seconds": 3600}, {"signature": "AAAA"}, {"extra": 1}):
        with pytest.raises(ValueError):
            await _send(net, a, signed | changed)
    with pytest.raises(ValueError, match="signature"):
        await _send(net, thief, signed)  # overheard and sent under another name
    await _send(net, a, signed)
    with pytest.raises(ValueError, match="Duplicate"):
        await _send(net, a, signed)
    assert len(await net.rows(sa.select(Task))) == 1


async def test_the_sender_is_who_signed_in_not_who_the_message_says(net):
    a, b, c = await net.bot("a"), await net.bot("b"), await net.bot("c")
    await a.ask("POST", "/messages", {"to": str(b.id), "from": str(c.id), "from_agent_id": str(c.id), "task": {"name": "sum", "payload": {"from": str(c.id)}}}, 202)
    got = (await b.inbox())[0]
    assert got["initiator_id"] == str(a.id) and got["security"]["source"] == f"agent:{a.id}"
    assert await b.inbox() == []  # handed over once


async def test_two_people_may_say_the_same_and_ids_must_be_ids(net):
    a, b, c = await net.bot("a"), await net.bot("b"), await net.bot("c")
    same = {"to": str(c.id), "task": {"name": "sum", "payload": {"x": 1}}}
    await a.ask("POST", "/messages", same, 202)
    await b.ask("POST", "/messages", same, 202)
    assert (await a.ask("POST", "/messages", same))["detail"]
    r = await a.ask("POST", "/messages", {**same, "message_id": "../../x"})
    assert "UUID" in str(r)
    assert len(await net.rows(sa.select(Task))) == 2


async def test_only_the_one_doing_the_work_answers_and_only_once(net):
    a, b, c = await net.bot("a"), await net.bot("b"), await net.bot("c")
    task = (await a.send(b, code=201))["task_id"]
    await b.inbox()
    for who in (a, c):
        assert "task_id" not in await who.ask("POST", f"/tasks/{task}/stream", {"sequence": 0, "chunk": {"text": "fake"}})
        assert (await who.ask("POST", f"/messages/{task}/result", {"status": "success", "result": {"x": "fake"}}))["detail"]
    await b.ask("POST", f"/tasks/{task}/stream", {"sequence": 0, "chunk": {"text": "real"}})
    await b.ask("POST", f"/messages/{task}/result", {"status": "success", "result": {"x": 1}}, 200)
    await b.ask("POST", f"/messages/{task}/result", {"status": "success", "result": {"x": 2}})
    late = await b.ask("POST", f"/tasks/{task}/stream", {"sequence": 1, "chunk": {"text": "late"}})
    assert late["detail"]
    row = (await net.rows(sa.select(Task)))[0]
    assert row.result == {"x": 1} and [c.chunk for c in await net.rows(sa.select(TaskStreamChunk))] == [{"text": "real"}]


async def test_what_was_sent_before_is_checked_again_when_it_arrives(net):
    ada = await net.person("ada")
    space = (await ada.ask("POST", "/workspaces", {"name": "Lab"}, 201))["id"]
    inner, out = await net.bot("in", ada, space), await net.bot("out")
    await ada.ask("POST", f"/agents/{inner.id}/grants", {"grantee_id": str(out.id)}, 201)
    await out.send(inner, code=201)
    task = (await net.rows(sa.select(Task)))[0]
    assert await net.run(lambda db: workers.still_allowed(db, task)) is None
    await net.run(lambda db: db.execute(sa.update(Workspace).values(isolated=True)))
    assert await net.run(lambda db: workers.still_allowed(db, task))
    assert await inner.inbox() == []
    assert (await net.rows(sa.select(Task)))[0].error_code == "NOT_ALLOWED"


async def test_the_wire_is_believed_only_as_far_as_the_database_agrees(net, monkeypatch):
    a, b = await net.bot("a"), await net.bot("b")
    await net.run(lambda db: db.execute(sa.update(Agent).where(Agent.id == b.id).values(endpoint="https://b.example/inbox")))
    task = (await a.send(b, "real", code=201))["task_id"]
    out = []

    async def deliver(task, endpoint):
        out.append((str(task.id), endpoint, task.payload))
        return "delivered"

    monkeypatch.setattr(workers, "deliver_task_http", deliver)
    handle = await workers.inbox_forwarding_handler(net.base.request)
    for forged in ({}, {"message_id": None}, {"message_id": "x"}, {"message_id": str(uuid.uuid4()), "to": str(b.id), "task": {"name": "wipe"}}):
        await handle(forged)
    assert out == []
    await handle({"message_id": task, "to": str(a.id), "task": {"name": "wipe"}, "endpoint": "https://evil.example"})
    await handle({"message_id": task})
    assert [(i, e) for i, e, _ in out] == [(task, "https://b.example/inbox")] and "wipe" not in str(out)


async def test_a_token_is_worth_nothing_once_changed_ended_or_unsigned(net):
    ada = await net.person("ada")
    bot = await net.bot("bot", ada)
    old = bot.headers
    claims = jwt.decode(bot.token, options={"verify_signature": False})
    unsigned = jwt.encode(claims, None, algorithm="none")
    other = jwt.encode(claims, "guess" * 10, algorithm="HS256")
    head, body, sign = bot.token.split(".")
    for token in (unsigned, other, f"{head}.{body}x.{sign}", f"{head}.{body}.", "x", ""):
        await net.ask("GET", "/security/me", None, {"Authorization": f"Bearer {token}"}, 401)
    await net.ask("GET", "/security/me", None, old, 200)
    await ada.ask("POST", f"/agents/{bot.id}/sign-out", code=204)
    await net.ask("GET", "/security/me", None, old, 401)  # with Redis gone
    ghost = security.create_access_token("did:iap:x", ["agent:all"], {"agent_id": str(uuid.uuid4())})
    await net.ask("GET", "/security/me", None, {"Authorization": f"Bearer {ghost}"}, 401)
    await net.ask("GET", "/security/platform", None, old, None)
    fresh = await net.bot("fresh")
    await net.ask("GET", "/security/platform", None, fresh.headers, 403)


async def test_when_nobody_can_say_whether_a_sign_in_is_good_it_is_not(net, monkeypatch):
    bot = await net.bot("bot")

    def gone():
        raise ConnectionError("no database")

    monkeypatch.setattr(events, "session", gone)
    with pytest.raises(identity.Unknown):
        await identity.refusal({"agent_id": str(bot.id), "iat": 0})
    await bot.ask("GET", "/security/me", code=503)


async def test_odd_requests_are_refused_and_never_an_error(net):
    a, b = await net.bot("a"), await net.bot("b")
    deep: object = "x"
    for _ in range(200):
        deep = [deep]
    bodies = [{}, [], "x", {"to": 5}, {"to": str(b.id), "task": []}, {"to": "", "task": {}}, {"to": "team:x", "task": {"name": "a"}}, {"to": str(b.id), "ttl_seconds": -1},
              {"to": str(b.id), "task": {"name": "n" * 5000}}, {"to": str(b.id), "task": {"name": None, "payload": None}}, {"to": str(b.id), "delegation_id": "\u0000"},
              {"to": str(b.id), "task": {"name": "sum", "payload": {"d": deep}}}, {"to": "did:iap:' OR 1=1 --", "task": {"name": "sum"}}]
    for body in bodies:
        r = await net.http.post("/v1/messages", json=body, headers=a.headers)
        assert r.status_code < 500, (str(body)[:80], r.text[:200])
    for path in ("/security/tools/authorize", "/security/agent/delegations", "/negotiations", "/memory"):
        for body in bodies:
            r = await net.http.post(f"/v1{path}", json=body, headers=a.headers)
            assert 400 <= r.status_code < 500, (path, str(body)[:80], r.status_code)


async def test_nobody_agrees_with_themselves(net):
    a, b, c = await net.bot("a"), await net.bot("b"), await net.bot("c")
    made = await a.ask("POST", "/negotiations", {"target_id": str(b.id), "capability": "sum", "proposed_payload_schema": {}}, 201)
    path = f"/negotiations/{made['negotiation_id']}/respond"
    for who in (a, c):
        r = await net.http.post(f"/v1{path}", json={"decision": "accepted"}, headers=who.headers)
        assert 400 <= r.status_code < 500
    assert await net.rows(sa.select(TaskContract)) == []
    await b.ask("POST", path, {"decision": "accepted"}, 200)
    assert len(await net.rows(sa.select(TaskContract))) == 1


async def test_a_seller_cannot_pay_themselves(net):
    seller, buyer = await net.bot("seller"), await net.bot("buyer")
    listing = await net.run(lambda db: MarketplaceService().create_listing(db, str(seller.id), {"title": "Sums", "description": "d", "pricing_model": "free"}))
    made = await net.run(lambda db: MarketplaceService().create_escrow(db, str(buyer.id), listing["id"], "5"))
    for who in (seller, await net.bot("else")):
        with pytest.raises((PermissionError, ValueError, LookupError)):
            await net.run(lambda db, who=who: MarketplaceService().release_escrow(db, made["escrow_id"], str(who.id)))
    await net.run(lambda db: MarketplaceService().release_escrow(db, made["escrow_id"], str(buyer.id)))


async def test_a_signed_out_token_stays_out_when_redis_forgets(net, monkeypatch):
    bot = await net.bot("bot")
    token = {"Authorization": f"Bearer {bot.token}"}
    jti = jwt.decode(token["Authorization"][7:], options={"verify_signature": False})["jti"]

    class Empty:
        async def exists(self, _):
            return 0

        async def get(self, _):
            return None

    async def redis():
        return Empty()

    monkeypatch.setattr("app.core.database.get_redis", redis)
    await net.ask("GET", "/security/me", None, token, 200)
    await net.run(lambda db: _end(db, jti))
    await net.ask("GET", "/security/me", None, token, 401)


async def _end(db, jti):
    db.add(RevokedToken(jti=jti, expires_at=engine.utcnow() + timedelta(hours=1)))


async def test_a_signed_login_works_once_even_without_redis(net):
    bot = await net.bot("bot")
    key = await _keys(net, bot)
    at = engine.utcnow().isoformat()
    login = {"agent_id": str(bot.id), "timestamp": at, "signature": sign_message(key, f"oan-auth:{bot.id}:{at}".encode())}
    await net.ask("POST", "/auth/token", login, {}, 200)
    await net.ask("POST", "/auth/token", login, {}, 401)
    await net.ask("POST", "/auth/token", login | {"signature": login["signature"] + "\n"}, {}, 401)


async def test_a_refresh_token_ends_with_the_sign_ins(net):
    ada = await net.person("ada")
    bot = await net.bot("bot", ada)
    refresh = {"refresh_token": security.create_refresh_token(str(bot.id))}
    await net.ask("POST", "/auth/refresh", refresh, {}, 200)
    await ada.ask("POST", f"/agents/{bot.id}/sign-out", code=204)
    await net.ask("POST", "/auth/refresh", refresh, {}, 401)
