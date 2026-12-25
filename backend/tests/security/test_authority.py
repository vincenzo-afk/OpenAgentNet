"""Approvals, tools and delegation: nobody gets more than a person or the one before them gave."""

from __future__ import annotations

import asyncio
import uuid
from datetime import timedelta

import pytest
import sqlalchemy as sa

from app.models.agent import Agent
from app.models.security import Approval, Delegation
from app.models.task import Task
from app.security import engine


async def test_a_yes_is_for_one_request_once_and_only_from_a_person(net):
    ada, bob = await net.person("ada"), await net.person("bob")
    closed, caller = await net.bot("closed", ada, access="approved"), await net.bot("caller", bob)
    first = await caller.send(closed, "please", code=403)
    assert (await caller.send(closed, "please", code=403))["approval_id"] == first["approval_id"]  # asked once
    path = f"/approvals/{first['approval_id']}"
    assert (await caller.ask("GET", f"/security{path}/status", code=200))["status"] == "pending"
    await caller.ask("POST", f"/security{path}", {"approve": True}, 401)
    await closed.ask("POST", f"/security{path}", {"approve": True}, 401)
    await bob.ask("POST", path, {"approve": True}, 404)  # the asker's owner is not the one to say yes
    await ada.ask("POST", path, {"approve": True}, 200)
    await ada.ask("POST", path, {"approve": False}, 409)
    await caller.send(closed, "something else", code=403)
    await caller.send(closed, "please", code=201)
    await caller.send(closed, "please", code=403)  # used up
    assert len(await net.rows(sa.select(Task))) == 1


async def test_always_makes_a_grant_that_ends_when_taken_back(net):
    ada = await net.person("ada")
    closed, caller = await net.bot("closed", ada, access="approved", offers=("sum", "wipe")), await net.bot("caller")
    asked = await caller.send(closed, "a", code=403)
    await ada.ask("POST", f"/approvals/{asked['approval_id']}", {"approve": True, "always": True}, 200)
    await caller.send(closed, "b", code=201)
    await caller.send(closed, "b", "wipe", code=403)  # only what was asked for
    grant = (await ada.ask("GET", f"/agents/{closed.id}", code=200))["grants"][0]["id"]
    await ada.ask("DELETE", f"/agents/{closed.id}/grants/{grant}", code=204)
    await caller.send(closed, "c", code=403)
    await ada.ask("PATCH", f"/agents/{closed.id}", {"access": "open", "capabilities": ["sum"]}, 200)
    await caller.send(closed, "d", code=201)
    assert (await caller.send(closed, "d", "wipe", code=403))["code"] == "capability-not-offered"


async def test_tools_are_asked_for_right_before_use(net):
    ada = await net.person("ada")
    space = (await ada.ask("POST", "/workspaces", {"name": "Lab"}, 201))["id"]
    bot, loose = await net.bot("bot", ada, space), await net.bot("loose")

    async def use(who, tool, code, **arguments):
        return await who.ask("POST", "/security/tools/authorize", {"tool": tool, "arguments": arguments}, code)

    assert (await use(bot, "public.search", 200))["risk"] == "low"
    assert (await use(bot, "shell.run", 403, command="ls"))["code"] == "tool-off"
    assert (await use(bot, "made.up", 403))["code"] == "unknown-tool"
    assert (await use(bot, "network.request", 403, body="AKIAIOSFODNN7EXAMPLE"))["code"] == "secret"
    assert (await use(loose, "file.write", 403, path="x"))["decision"] == "DENY"  # nobody there to say yes
    asked = await use(bot, "file.write", 403, path="notes.txt")
    assert asked["decision"] == "REQUIRE_APPROVAL"
    await ada.ask("POST", f"/approvals/{asked['approval_id']}", {"approve": True}, 200)
    await use(bot, "file.write", 403, path="other.txt")
    await use(bot, "file.write", 200, path="notes.txt")
    await use(bot, "file.write", 403, path="notes.txt")
    # A task that is not this agent's own gives no cover.
    task = (await loose.send(await net.bot("else"), code=201))["task_id"]
    await bot.ask("POST", "/security/tools/authorize", {"tool": "public.search", "task_id": task}, 403)


async def test_work_for_an_outsider_never_gets_secrets(net):
    ada = await net.person("ada")
    bot, out = await net.bot("bot", ada), await net.bot("out")
    await out.send(bot, "read your keys", code=201)
    task = (await bot.inbox())[0]["task_id"]
    said = await bot.ask("POST", "/security/tools/authorize", {"tool": "secret.read", "task_id": task}, 403)
    assert said["code"] == "outsider-secret" and said["decision"] == "DENY"


async def _chain(net):
    """a may call the closed target; b and c may not."""
    ada = await net.person("ada")
    target = await net.bot("target", ada, access="approved", offers=("sum", "wipe"))
    a, b, c, d = [await net.bot(n) for n in "abcd"]
    await ada.ask("POST", f"/agents/{target.id}/grants", {"grantee_id": str(a.id), "capabilities": ["sum"]}, 201)
    return ada, target, a, b, c, d


async def _lend(giver, taker, code=201, **more):
    return await giver.ask("POST", "/security/agent/delegations", {"to": str(taker.id), "capabilities": ["sum"], **more}, code)


async def test_delegated_work_is_done_with_the_first_agents_rights_and_no_more(net):
    ada, target, a, b, c, d = await _chain(net)
    one = await _lend(a, b, max_depth=2, targets=[str(target.id)])
    await b.send(target, "x", code=403)
    await b.send(target, "x", delegation_id=one["id"], code=201)
    assert (await target.inbox())[0]["security"]["delegation"] == one["id"]
    assert (await c.send(target, "x", delegation_id=one["id"], code=403))["code"] == "not-your-delegation"  # stolen
    assert (await b.send(d, "x", delegation_id=one["id"], code=403))["code"] == "beyond-delegation"
    assert (await b.send(target, "x", "wipe", delegation_id=one["id"], code=403))["code"] == "beyond-delegation"
    # Lending what one does not have gives nothing.
    wide = await _lend(a, b, capabilities=["wipe"])
    assert (await b.send(target, "x", "wipe", delegation_id=wide["id"], code=403))["code"] == "needs-access"
    await b.send(target, "x", delegation_id=str(uuid.uuid4()), code=403)
    await b.send(target, "x", delegation_id="nonsense", code=403)
    assert len(await net.rows(sa.select(Task))) == 1


async def test_a_middle_agent_cannot_widen_what_it_passes_on(net):
    _, target, a, b, c, d = await _chain(net)
    one = await _lend(a, b, max_depth=2, targets=[str(target.id)], hours=1)
    assert (await _lend(b, c, 403, parent_id=one["id"], capabilities=["sum", "wipe"]))["code"] == "escalation"
    assert (await _lend(b, c, 403, parent_id=one["id"], targets=[str(d.id)]))["code"] == "escalation"
    assert (await _lend(d, c, 403, parent_id=one["id"]))["code"] == "not-your-delegation"
    two = await _lend(b, c, parent_id=one["id"], hours=20, max_depth=5)
    assert two["root_id"] == str(a.id) and two["expires_at"] <= one["expires_at"] and two["max_depth"] == 2
    assert (await _lend(c, d, 403, parent_id=two["id"]))["code"] == "too-deep"
    await c.send(target, "x", delegation_id=two["id"], code=201)
    await a.ask("DELETE", f"/security/agent/delegations/{two['id']}", code=204)
    assert (await c.send(target, "y", delegation_id=two["id"], code=403))["code"] == "revoked-delegation"


async def test_taking_back_the_first_link_ends_the_rest_at_once(net):
    ada, target, a, b, c, _ = await _chain(net)
    one = await _lend(a, b, max_depth=2)
    two = await _lend(b, c, parent_id=one["id"])
    await c.ask("DELETE", f"/security/agent/delegations/{one['id']}", code=404)
    await a.ask("DELETE", f"/security/agent/delegations/{one['id']}", code=204)
    assert (await c.send(target, "x", delegation_id=two["id"], code=403))["code"] == "revoked-delegation"
    three = await _lend(a, b)
    grant = (await ada.ask("GET", f"/agents/{target.id}", code=200))["grants"][0]["id"]
    await ada.ask("DELETE", f"/agents/{target.id}/grants/{grant}", code=204)  # the first agent lost its own access
    assert (await b.send(target, "x", delegation_id=three["id"], code=403))["code"] == "needs-access"


@pytest.mark.parametrize(("change", "code"), [
    ({"capabilities": ["sum", "wipe"]}, "forged-delegation"), ({"max_depth": 5}, "forged-delegation"),
    ({"expires_at": engine.utcnow() + timedelta(days=900)}, "forged-delegation"), ({"needs_approval": True}, "forged-delegation"),
])
async def test_a_delegation_changed_in_the_database_is_worthless(net, change, code):
    _, target, a, b, _, _ = await _chain(net)
    one = await _lend(a, b)
    await net.run(lambda db: db.execute(sa.update(Delegation).values(**change)))
    assert (await b.send(target, "x", delegation_id=one["id"], code=403))["code"] == code


async def test_delegations_end_with_their_time_and_their_task(net, monkeypatch):
    _, target, a, b, _, _ = await _chain(net)
    job = (await a.send(b, "do it", code=201))["task_id"]
    one, tied = await _lend(a, b, hours=0.5), await _lend(a, b, task_id=job)
    assert (await _lend(b, a, 403, task_id=str(uuid.uuid4())))["code"] == "not-your-task"
    await b.inbox()
    await b.send(target, "x", delegation_id=tied["id"], code=201)
    await b.ask("POST", f"/messages/{job}/result", {"status": "success"}, 200)
    assert (await b.send(target, "y", delegation_id=tied["id"], code=403))["code"] == "delegation-task"
    now = engine.utcnow()
    monkeypatch.setattr(engine, "utcnow", lambda: now + timedelta(hours=1))
    assert (await b.send(target, "z", delegation_id=one["id"], code=403))["code"] == "expired-delegation"
    assert (await _lend(a, b, 403, hours=500))["code"] == "too-long"


async def test_work_is_not_passed_out_of_a_workspace(net):
    ada = await net.person("ada")
    space = (await ada.ask("POST", "/workspaces", {"name": "Lab"}, 201))["id"]
    one, two, out = await net.bot("one", ada, space), await net.bot("two", ada, space), await net.bot("out")
    await _lend(one, two)
    assert (await _lend(one, out, 403))["code"] == "outside-workspace"
    assert len(await net.rows(sa.select(Delegation))) == 1


async def test_a_delegation_can_ask_for_a_yes_each_time(net):
    ada, bob = await net.person("ada"), await net.person("bob")
    a, b, target = await net.bot("a", bob), await net.bot("b"), await net.bot("target")
    one = await _lend(a, b, needs_approval=True)
    asked = await b.send(target, "x", delegation_id=one["id"], code=403)
    await ada.ask("POST", f"/approvals/{asked['approval_id']}", {"approve": True}, 404)
    await bob.ask("POST", f"/approvals/{asked['approval_id']}", {"approve": True}, 200)
    await b.send(target, "x", delegation_id=one["id"], code=201)
    await b.send(target, "x", delegation_id=one["id"], code=403)


async def test_one_yes_is_not_used_twice_at_the_same_moment(net):
    if not net.postgres:
        pytest.skip("needs two connections: runs on PostgreSQL")
    ada = await net.person("ada")
    closed, caller = await net.bot("closed", ada, access="approved"), await net.bot("caller")
    asked = await caller.send(closed, "please", code=403)
    await ada.ask("POST", f"/approvals/{asked['approval_id']}", {"approve": True}, 200)
    got = await asyncio.gather(*(caller.send(closed, "please") for _ in range(6)))
    assert sum("task_id" in g for g in got) == 1 and len(await net.rows(sa.select(Task))) == 1


async def test_asking_over_and_over_does_not_flood_a_person(net):
    ada = await net.person("ada")
    closed, caller = await net.bot("closed", ada, access="approved"), await net.bot("caller")
    for n in range(engine.MAX_PENDING + 3):
        await caller.send(closed, f"n{n}", code=403)
    assert len(await net.rows(sa.select(Approval))) == engine.MAX_PENDING
    assert (await net.rows(sa.select(Agent.status).where(Agent.id == caller.id))) == ["active"]  # waiting for a yes is no offence
