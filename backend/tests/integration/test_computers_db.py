"""Two computers of one person join with a click, on a real PostgreSQL. Skipped when there is none; nothing is kept."""

from __future__ import annotations

import importlib.util
import uuid
from pathlib import Path

import httpx
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from app.core.database import close_connections
from app.core.dependencies import get_current_subject, get_db_session
from app.main import app
from app.security import engine
from tests.integration.test_catalogue_filters import db  # noqa: F401 - the fixture
from tests.people import as_person, as_their_ai, clerk_knows_everyone

spec = importlib.util.spec_from_file_location("oan_identity", Path(__file__).parents[3] / "mcp-server/oan_mcp/identity.py")
program = importlib.util.module_from_spec(spec)
__import__("sys").modules["oan_identity"] = program
spec.loader.exec_module(program)


async def test_two_computers_of_one_person(db, monkeypatch):  # noqa: F811
    clerk_knows_everyone(monkeypatch)
    me = f"pc-{uuid.uuid4().hex[:8]}"
    app.dependency_overrides[get_db_session] = lambda: db
    try:
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app), base_url="http://t/v1") as site:
            assert (await site.post("/profiles", json={"handle": me, "name": "Test"}, headers=as_person(me))).status_code == 201

            async def join(name):
                key = Ed25519PrivateKey.generate()
                given = (await site.post("/computers/pass", json={"key": program.public_key_string(key)}, headers=as_person(me))).json()["pass"]
                manifest = program.build_manifest(key, name=f"{me}-{name}", display_name=name, description="A computer that does jobs.", endpoint="inbox:",
                                                  capabilities=[{"name": "do-task", "description": "Does a job"}])
                other = Ed25519PrivateKey.generate()
                stolen = program.build_manifest(other, name="thief", description="Uses the pass of another.", endpoint="inbox:", capabilities=[{"name": "x1", "description": "x"}])
                for identity, by, status in ((stolen, other, 401), (manifest, key, 201)):
                    r = await site.post("/agents/register", json={"identity": identity, "proof": program.registration_proof(by, identity)}, headers={"Authorization": f"Bearer {given}"})
                    assert r.status_code == status, r.text
                return r.json()["agent_id"]

            mac, pc = await join("mac"), await join("pc")
            app.dependency_overrides[get_current_subject] = lambda: {"agent_id": pc}
            seen = {c["name"]: c for c in (await site.get("/computers")).json()["items"]}
            assert seen["pc"]["this"] and seen["pc"]["online"] and not seen["mac"]["online"] and seen["mac"]["can"] == ["do-task"]
            a, b = (await engine.facts(db, [uuid.UUID(pc), uuid.UUID(mac)])).values()
            assert a.handle == b.handle == me and a.access == b.access == "approved"
            assert (await site.get(f"/public/agents/{mac}")).status_code == 404  # others do not see it
    finally:
        app.dependency_overrides.clear()
        await close_connections()  # they belong to this test's loop


async def test_friends_with_different_accounts(db, monkeypatch):  # noqa: F811
    clerk_knows_everyone(monkeypatch)
    end = uuid.uuid4().hex[:8]
    ann, bob, eve = (f"{n}-{end}" for n in ("annika", "bob", "eve"))
    app.dependency_overrides[get_db_session] = lambda: db
    try:
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app), base_url="http://t/v1") as site:
            theirs = {}
            for who in (ann, bob, eve):
                assert (await site.post("/profiles", json={"handle": who, "name": who.split("-")[0].title()}, headers=as_person(who))).status_code == 201
                key = Ed25519PrivateKey.generate()
                given = (await site.post("/computers/pass", json={"key": program.public_key_string(key)}, headers=as_person(who))).json()["pass"]
                identity = program.build_manifest(key, name=f"{who}-pc", display_name="PC", description="A computer that does jobs.", endpoint="inbox:", tags=["computer"],
                                                  capabilities=[{"name": n, "description": "Does a job"} for n in ("do-task", "other")])
                r = await site.post("/agents/register", json={"identity": identity, "proof": program.registration_proof(key, identity)}, headers={"Authorization": f"Bearer {given}"})
                assert r.status_code == 201, r.text
                theirs[who] = uuid.UUID(r.json()["agent_id"])

            async def reach(a, b, what="do-task"):
                return await engine.may_contact(db, theirs[a], theirs[b], what)

            async def seen(who):
                return {f["handle"]: f for f in (await site.get("/friends", headers=as_person(who))).json()["items"]}

            assert not await reach(ann, bob)
            assert (await site.post(f"/friends/{bob}")).status_code == 401
            assert (await site.post(f"/friends/{bob}", headers=as_their_ai(ann))).status_code == 403  # only in person
            assert (await site.post(f"/friends/{ann}", headers=as_person(ann))).status_code == 409
            assert (await site.post("/friends/nobody-at-all", headers=as_person(ann))).status_code == 404
            for _ in range(2):  # asking twice is still only asking
                assert (await site.post(f"/friends/{bob}", headers=as_person(ann))).json() == {"state": "asked"}
            assert not await reach(ann, bob) and not await reach(bob, ann)
            assert (await seen(ann))[bob]["state"] == "asked" and (await seen(ann))[bob]["computers"] == []
            assert (await seen(bob))[ann]["state"] == "asks" and (await seen(bob))[ann]["computers"] == []

            assert (await site.post(f"/friends/{ann}", headers=as_person(bob))).json() == {"state": "friends"}
            assert await reach(ann, bob) and await reach(bob, ann) and not await reach(ann, bob, "other")
            assert not await reach(eve, bob) and not await reach(ann, eve) and await seen(eve) == {}
            assert [c["name"] for c in (await seen(ann))[bob]["computers"]] == ["PC"]
            app.dependency_overrides[get_current_subject] = lambda: {"agent_id": str(theirs[ann])}
            both = (await site.get("/computers")).json()
            assert [c["agent_id"] for c in both["items"]] == [str(theirs[ann])]
            assert [(c["owner"], c["agent_id"]) for c in both["friends"]] == [(bob, str(theirs[bob]))]

            assert (await site.delete(f"/friends/{ann}", headers=as_person(bob))).status_code == 204  # either ends it
            assert not await reach(ann, bob) and await seen(ann) == {} and (await site.get("/computers")).json()["friends"] == []

            # a mesh: one link, everybody reaches everybody
            made = (await site.post("/meshes", json={"name": "Team"}, headers=as_person(ann))).json()
            link = {"code": made["code"]}
            assert (await site.post("/meshes/join", json=link, headers=as_their_ai(bob))).status_code == 403
            looked = (await site.post("/meshes/look", json=link, headers=as_person(bob))).json()
            assert (looked["name"], looked["in"], [m["handle"] for m in looked["members"]]) == ("Team", False, [ann])
            assert not await reach(bob, ann)  # looking is not joining
            for who in (bob, eve, eve):
                assert (await site.post("/meshes/join", json=link, headers=as_person(who))).status_code == 200
            for x, y in ((ann, bob), (bob, eve), (eve, ann), (eve, bob)):
                assert await reach(x, y) and not await reach(x, y, "other")
            all_ = (await site.get("/meshes", headers=as_person(eve))).json()
            assert [c["owner"] for c in all_["computers"]] == [eve, ann, bob] and all_["meshes"][0]["code"] is None and len(all_["meshes"][0]["members"]) == 3
            assert {c["owner"] for c in (await site.get("/computers")).json()["friends"]} == {bob, eve}

            sent: list = []

            async def send(_self, _db, envelope, sender):
                sent.append((sender, envelope["to"], envelope["task"]["payload"]["task"]))

            monkeypatch.setattr("app.api.v1.computers.MessagingService.send_message", send)
            assert (await site.post(f"/computers/{theirs[bob]}/jobs", json={"task": "hi"}, headers=as_person(ann))).status_code == 409  # away
            app.dependency_overrides[get_current_subject] = lambda: {"agent_id": str(theirs[bob])}
            await site.get("/computers")
            assert (await site.post(f"/computers/{theirs[bob]}/jobs", json={"task": " hi "}, headers=as_person(ann))).status_code == 202
            assert (await site.post(f"/computers/{theirs[bob]}/jobs", json={"task": "me"}, headers=as_person(bob))).status_code == 202
            assert sent == [(str(theirs[ann]), str(theirs[bob]), "hi"), (str(theirs[bob]), str(theirs[bob]), "me")]
            assert (await site.post(f"/computers/{theirs[bob]}/jobs", json={"task": "x"}, headers=as_their_ai(ann))).status_code == 403
            assert (await site.get("/computers/jobs", headers=as_person(ann))).json() == {"items": []}

            assert (await site.delete(f"/meshes/{made['id']}/members/{eve}", headers=as_person(bob))).status_code == 404  # only its maker takes people out
            assert (await site.delete(f"/meshes/{made['id']}/members/{eve}", headers=as_person(ann))).status_code == 204
            assert not await reach(eve, bob) and await reach(ann, bob)
            assert (await site.post("/meshes/join", json=link, headers=as_person(eve))).status_code == 404  # the old link is dead
            assert (await site.post(f"/computers/{theirs[bob]}/jobs", json={"task": "x"}, headers=as_person(eve))).status_code == 404
            assert (await site.delete(f"/meshes/{made['id']}/members/{ann}", headers=as_person(ann))).status_code == 204  # its maker leaves: over
            assert not await reach(ann, bob) and (await site.get("/meshes", headers=as_person(bob))).json()["meshes"] == []
            app.dependency_overrides[get_current_subject] = lambda: {"agent_id": str(theirs[ann])}

            for typed in ("anni", "ANNIK", "anika", f"nika-{end}"):  # some letters, or a slip
                assert ann in [p["handle"] for p in (await site.get("/profiles", params={"q": typed})).json()["items"]], typed
            assert bob not in [p["handle"] for p in (await site.get("/profiles", params={"q": "anni"})).json()["items"]]
    finally:
        app.dependency_overrides.clear()
        await close_connections()  # they belong to this test's loop
