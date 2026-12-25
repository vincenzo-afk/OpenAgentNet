"""One person's things are out of reach for another. Each test also looks at what is really in the database."""

from __future__ import annotations

import uuid

import sqlalchemy as sa

from app.models.memory import MemoryObject
from app.models.security import AgentSecurity
from app.models.task import Task


async def _two(net):
    ada, bob = await net.person("ada"), await net.person("bob")
    space = (await ada.ask("POST", "/workspaces", {"name": "Lab"}, 201))["id"]
    return ada, bob, space, await net.bot("ada-bot", ada, space), await net.bot("bob-bot", bob)


async def test_a_public_agent_is_found_but_a_workspace_agent_does_not_work_for_strangers(net):
    ada, bob, _, inner, outer = await _two(net)
    seen = await outer.ask("GET", f"/agents/{inner.id}", code=200)
    assert seen["name"] == "ada-bot" and seen["endpoint"] == ""  # listed, without its address
    said = await outer.send(inner, code=403)
    assert said["decision"] == "REQUIRE_APPROVAL" and said["approval_id"]
    assert await net.rows(sa.select(Task)) == [] and await inner.inbox() == []
    event = (await net.events(code="needs-access"))[0]
    assert event.actor == str(outer.id) and event.target_handle == "ada" and event.policy_version


async def test_messages_and_results_belong_to_the_two_sides(net):
    _, bob, _, inner, outer = await _two(net)
    a, b = await net.bot("a"), await net.bot("b")
    task = (await a.send(b, "private words", code=201))["task_id"]
    for path in (f"/tasks/{task}", f"/messages/{task}"):
        await outer.ask("GET", path, code=404)
    await outer.ask("GET", f"/messages?agent_id={a.id}", code=403)
    assert (await outer.ask("GET", "/messages", code=200))["total"] == 0
    await outer.ask("POST", f"/messages/{task}/result", {"status": "success", "result": {"x": 1}}, 404)
    await a.ask("POST", f"/messages/{task}/result", {"status": "success", "result": {"x": 1}}, 403)  # nor may the one who asked
    await outer.ask("POST", f"/tasks/{task}/cancel", code=404)
    row = (await net.rows(sa.select(Task)))[0]
    assert row.status == "pending" and row.result is None


async def test_a_stranger_cannot_see_or_change_someone_elses_agent(net):
    ada, bob, space, inner, outer = await _two(net)
    for method, path, body in (("GET", "", None), ("PATCH", "", {"access": "open"}), ("POST", "/state", {"state": "QUARANTINED", "reason": "mine now"}),
                               ("POST", "/sign-out", None), ("DELETE", "/owner", None), ("POST", "/grants", {"grantee_id": str(outer.id)})):
        await bob.ask(method, f"/agents/{inner.id}{path}", body, 404)
    await outer.ask("PATCH", f"/agents/{inner.id}", {"display_name": "Hacked"}, 403)
    await outer.ask("DELETE", f"/agents/{inner.id}", code=403)
    s = (await net.rows(sa.select(AgentSecurity).where(AgentSecurity.agent_id == inner.id)))[0]
    assert (s.state, s.access, s.owner_handle) == ("NORMAL", "open", "ada")


async def test_the_record_of_one_person_is_not_shown_to_another(net):
    ada, bob, space, inner, outer = await _two(net)
    other = await net.bot("c", await net.person("eve"))
    await other.send(inner, code=403)
    assert (await ada.ask("GET", "/events", code=200))["total"] >= 1
    assert (await bob.ask("GET", "/events", code=200))["total"] == 0
    assert "ada" not in await bob.ask("GET", "/events/export", code=200)
    assert (await bob.ask("GET", f"/events?workspace_id={space}&agent_id={inner.id}", code=200))["total"] == 0
    await bob.ask("GET", f"/workspaces/{space}/record", code=404)
    for path in ("/platform", "/platform/events", "/platform/record", "/platform/incidents"):
        await outer.ask("GET", f"/security{path}", code=403)
        await net.ask("GET", f"/security{path}", None, net.admin(), 200)


async def test_teams_are_private_and_nobody_is_put_on_one_against_the_owners_rules(net):
    _, _, _, inner, outer = await _two(net)
    friend, stranger = await net.bot("friend"), await net.bot("stranger")
    team = await outer.ask("POST", "/teams", {"name": "Crew", "member_agent_ids": [str(friend.id)]}, 201)
    assert (await friend.ask("GET", "/teams", code=200))["total"] == 1
    assert (await stranger.ask("GET", "/teams", code=200))["total"] == 0
    await stranger.ask("GET", f"/teams/{team['id']}", code=404)
    await outer.ask("POST", "/teams", {"name": "Grab", "member_agent_ids": [str(inner.id)]}, 403)
    await outer.ask("POST", f"/teams/{team['id']}/members", {"agent_id": str(inner.id)}, 403)
    assert str(inner.id) not in str(await outer.ask("GET", f"/teams/{team['id']}", code=200))


async def test_a_member_who_closed_up_since_gets_nothing_from_the_team(net):
    ada = await net.person("ada")
    lead, open_one, closing = await net.bot("lead"), await net.bot("open"), await net.bot("closing", ada)
    team = (await lead.ask("POST", "/teams", {"name": "Crew", "member_agent_ids": [str(open_one.id), str(closing.id)]}, 201))["id"]
    await ada.ask("PATCH", f"/agents/{closing.id}", {"access": "approved"}, 200)
    await lead.ask("POST", "/messages", {"to": f"team:{team}", "task": {"name": "sum", "payload": {"n": 1}}}, 202)
    assert {t.to_agent_id for t in await net.rows(sa.select(Task))} == {lead.id, open_one.id}


async def test_memory_stays_with_its_owner_and_leaving_a_workspace_ends_sharing(net):
    ada, bob, space, inner, outer = await _two(net)
    mate = await net.bot("mate", ada, space)
    await inner.ask("POST", "/memory", {"namespace": "n", "key": "k", "data": {"v": 1}, "permissions": [{"grantee_agent_id": str(outer.id), "permission": "read"}]}, 403)
    assert await net.rows(sa.select(MemoryObject)) == []
    m = (await inner.ask("POST", "/memory", {"namespace": "n", "key": "k", "data": {"v": 1}, "permissions": [{"grantee_agent_id": str(mate.id), "permission": "read"}]}, 201))["id"]
    assert (await mate.ask("GET", f"/memory/{m}", code=200))["data"] == {"v": 1}
    await outer.ask("GET", f"/memory/{m}", code=404)
    await mate.ask("PUT", f"/memory/{m}", {"namespace": "n", "key": "k", "data": {"v": 2}}, 404)  # reading is not writing
    await outer.ask("DELETE", f"/memory/{m}", code=404)
    await ada.ask("PATCH", f"/agents/{mate.id}", {"workspace_id": None}, 200)
    bob_space = (await bob.ask("POST", "/workspaces", {"name": "Other"}, 201))["id"]
    await ada.ask("PATCH", f"/agents/{mate.id}", {"workspace_id": bob_space}, 404)  # not a member there
    await net.run(lambda db: db.execute(sa.update(AgentSecurity).where(AgentSecurity.agent_id == mate.id).values(workspace_id=uuid.UUID(bob_space))))
    await mate.ask("GET", f"/memory/{m}", code=404)
    assert (await net.rows(sa.select(MemoryObject)))[0].data == {"v": 1}


async def test_roles_reach_as_far_as_they_say_and_removal_counts_at_once(net):
    ada, bob, space, inner, _ = await _two(net)
    eve = await net.person("eve")
    path = f"/workspaces/{space}"
    await bob.ask("GET", path, code=404)
    await ada.ask("PUT", f"{path}/members/bob", {"role": "observer"}, 204)
    assert (await bob.ask("GET", path, code=200))["may"] == ["see"]
    for method, sub, body in (("PUT", "/members/eve", {"role": "observer"}), ("PUT", "/policy", {"policy": {}, "version": 1}), ("PUT", "/isolation", {"isolated": True}),
                              ("DELETE", "", None), ("DELETE", f"/agents/{inner.id}", None), ("GET", "/record", None)):
        await bob.ask(method, f"{path}{sub}", body, 403)
    await ada.ask("PUT", f"{path}/members/bob", {"role": "admin"}, 204)
    await bob.ask("PUT", f"{path}/members/eve", {"role": "admin"}, 403)  # not as high as their own
    await bob.ask("PUT", f"{path}/members/eve", {"role": "collaborator"}, 204)
    await bob.ask("DELETE", f"{path}/members/ada", code=403)
    await bob.ask("DELETE", path, code=403)
    await bob.ask("POST", f"/agents/{inner.id}/state", {"state": "QUARANTINED", "reason": "admin says so"}, 404)  # a workspace admin stops nobody's agent
    await net.ask("GET", "/security/platform", None, bob.headers, 401)
    theirs = await net.bot("eves", eve)
    await eve.ask("PATCH", f"/agents/{theirs.id}", {"workspace_id": space}, 200)
    await inner.send(theirs, code=201)
    await ada.ask("DELETE", f"{path}/members/eve", code=204)
    await eve.ask("GET", path, code=404)
    left = (await net.rows(sa.select(AgentSecurity).where(AgentSecurity.agent_id == theirs.id)))[0]
    assert left.workspace_id is None and left.owner_handle == "eve" and left.access == "approved"
    await inner.send(theirs, "again", code=403)


async def test_an_owned_agent_cannot_be_taken_over(net):
    ada, bob = await net.person("ada"), await net.person("bob")
    bot = await net.bot("bot")
    both = lambda p: {**p.headers, **bot.headers}  # noqa: E731
    await net.ask("POST", "/profiles/me/network-agent", None, both(ada), 201)
    await net.ask("POST", "/profiles/me/network-agent", None, both(bob), 409)  # even with the agent's own sign-in
    await net.ask("POST", "/profiles/me/network-agent", None, bob.headers, 401)
    assert (await net.rows(sa.select(AgentSecurity)))[0].owner_handle == "ada"
    assert (await net.events(code="owned"))[0].risk == "high"
    await ada.ask("DELETE", f"/agents/{bot.id}/owner", code=204)
    await net.ask("POST", "/profiles/me/network-agent", None, both(bob), 201)


async def test_an_isolated_workspace_lets_nothing_through(net):
    ada, _, space, inner, outer = await _two(net)
    await ada.ask("POST", f"/agents/{inner.id}/grants", {"grantee_id": str(outer.id)}, 201)
    await outer.send(inner, "one", code=201)
    await ada.ask("PUT", f"/workspaces/{space}/isolation", {"isolated": True}, 204)
    assert (await outer.send(inner, "two", code=403))["code"] == "isolated"
    assert (await inner.send(outer, "three", code=403))["code"] == "isolated"
    mate = await net.bot("mate", ada, space)
    await inner.send(mate, "four", code=201)
    assert len(await net.rows(sa.select(Task))) == 2
