"""Profiles through the real endpoints, kept in a file as the local preview does. The PostgreSQL side of the
same rules is in tests/integration/test_profiles_db.py."""

from __future__ import annotations

import base64
import json

import httpx
import pytest
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
from fastapi import FastAPI

from app.api.v1.profiles import get_relay, get_store, router
from app.core.rate_limit import RateLimitMiddleware
from app.profiles import rules
from app.profiles.relay import MAX_LISTENERS, MemoryRelay, stream
from app.profiles.stores import FileStore
from tests.people import as_person, as_their_ai, clerk_knows_everyone, user_id

ENTRY = {"name": "Mail sorter", "summary": "Sorts your inbox into three piles.", "url": "https://example.com/mail"}


@pytest.fixture
async def site(tmp_path, monkeypatch):
    clerk_knows_everyone(monkeypatch)
    app = FastAPI()
    app.include_router(router, prefix="/v1")
    store = FileStore(tmp_path / "profiles.json")
    app.dependency_overrides[get_store] = lambda: store
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app), base_url="http://t/v1/profiles", follow_redirects=True) as client:
        client.store = store
        yield client


async def _join(site, handle="ada", **more):
    r = await site.post("", json={"handle": handle, "name": handle.title(), **more}, headers=as_person(handle))
    assert r.status_code == 201 and r.json()["handle"] == handle, r.text
    return as_person(handle)


async def test_what_someone_publishes_is_on_their_page_for_everyone(site):
    key = await _join(site, bio="Builds agents", interests=["agents"], links=["https://example.com"])
    made = await site.post("/me/entries", json=ENTRY, headers=key)
    assert made.status_code == 201
    page = (await site.get("/ADA")).json()
    assert page["bio"] == "Builds agents" and [e["name"] for e in page["items"]] == ["Mail sorter"]
    assert not {"clerk_id", "reports", "hidden"} & page.keys()
    assert (await site.get("")).json()["items"][0]["entries"] == 1
    assert (await site.get("/entries", params={"handles": "ada,bob"})).json()["items"][0]["by"] == "Ada"
    assert (await site.get("/entries", params={"handles": "bob"})).json()["total"] == 0
    assert (await site.get("/entries", params={"handles": ""})).json()["total"] == 0
    assert (await site.get("/entries", params={"q": "inbox sorter"})).json()["total"] == 1


async def test_only_where_something_is_published_is_kept(site):
    key = await _join(site)
    for kind in rules.KINDS:
        r = await site.post("/me/entries", json={**ENTRY, "kind": kind, "url": f"https://example.com/{kind}"}, headers=key)
        assert r.status_code == 201, kind
    repo = {"name": "Robot arm", "summary": "Picks up cups by itself.", "repo": "https://github.com/ada/arm"}
    made = await site.post("/me/entries", json=repo, headers=key)
    assert made.status_code == 201 and (await site.get(f"/entries/{made.json()['id']}")).json()["by"] == "Ada"
    nowhere = {k: v for k, v in repo.items() if k != "repo"}
    assert (await site.post("/me/entries", json=nowhere, headers=key)).status_code == 422
    for content in ({"details": "The whole prompt"}, {"code": "print(1)"}, {"endpoint": "https://example.com"}):  # the thing itself stays where it is
        assert (await site.post("/me/entries", json={**repo, **content}, headers=key)).status_code == 422
    assert "details" not in site.store.path.read_text(encoding="utf-8")


async def test_a_persons_ai_publishes_for_them_but_cannot_delete_the_profile(site):
    await _join(site)
    ai = as_their_ai("ada")
    made = await site.post("/me/entries", json=ENTRY, headers=ai)
    assert made.status_code == 201 and (await site.get("/ada")).json()["total"] == 1
    assert (await site.delete("/me", headers=ai)).status_code == 403
    assert (await site.delete(f"/me/entries/{made.json()['id']}", headers=ai)).status_code == 204
    assert (await site.post("", json={"handle": "bob", "name": "Bob"}, headers=as_their_ai("bob"))).status_code == 201


async def test_a_hidden_persons_entry_cannot_be_opened(site):
    key = await _join(site)
    made = (await site.post("/me/entries", json=ENTRY, headers=key)).json()
    assert (await site.get(f"/entries/{made['id']}")).status_code == 200
    await site.store.update("ada", {"hidden": True})
    assert (await site.get(f"/entries/{made['id']}")).status_code == 404
    assert (await site.get("/entries/00000000-0000-0000-0000-000000000000")).status_code == 404


async def test_only_its_owner_opens_a_profile_and_one_person_cannot_touch_anothers(site):
    ada, bob = await _join(site), await _join(site, "bob")
    made = (await site.post("/me/entries", json=ENTRY, headers=ada)).json()
    for call in (site.put(f"/me/entries/{made['id']}", json={**ENTRY, "name": "Mine now"}, headers=bob),
                 site.delete(f"/me/entries/{made['id']}", headers=bob)):
        assert (await call).status_code == 409
    for headers in ({}, {"X-Profile-Key": "oanp_old"}, {"X-Clerk-Token": "nonsense"}, {"Authorization": "Basic x"}):
        assert (await site.get("/me", headers=headers)).status_code == 401
        assert (await site.post("", json={"handle": "eve", "name": "Eve"}, headers=headers)).status_code == 401
    assert (await site.get("/me", headers=as_person("eve"))).status_code == 404  # signed in, without a profile
    assert (await site.get("/ada")).json()["items"][0]["name"] == "Mail sorter"


async def test_nothing_about_signing_in_is_kept_but_clerks_id(site):
    await _join(site)
    kept = json.loads(site.store.path.read_text(encoding="utf-8"))["profiles"]["ada"]
    assert kept["clerk_id"] == user_id("ada")
    assert kept.keys() == {"handle", "name", "bio", "links", "interests", "hidden", "reports", "clerk_id", "created_at"}


async def test_profiles_survive_a_restart_and_leave_nothing_behind_when_deleted(site):
    key = await _join(site)
    await site.post("/me/entries", json=ENTRY, headers=key)
    site.store._data = None  # as after a restart
    assert (await site.get("/ada")).json()["total"] == 1
    assert (await site.delete("/me", headers=key)).status_code == 204
    assert json.loads(site.store.path.read_text(encoding="utf-8")) == {"profiles": {}, "entries": []}
    assert (await site.get("/ada")).status_code == 404


async def test_names_are_unique_and_reserved_ones_refused(site):
    me = await _join(site)
    bob = as_person("bob")
    assert (await site.post("", json={"handle": "@ADA", "name": "Other"}, headers=bob)).status_code == 409
    assert (await site.post("", json={"handle": "ada-two", "name": "Second"}, headers=me)).status_code == 409  # one for each person
    for bad in ("admin", "me", "interagentprotocol", "open-agent-net", "ab", "a--b", "-abc", "a b", "аdmin", "x" * 31):
        assert (await site.post("", json={"handle": bad, "name": "Other"}, headers=bob)).status_code == 422, bad


@pytest.mark.parametrize("url", [
    "javascript:alert(1)", "http://example.com", "https://user:pw@example.com", "https://127.0.0.1/x", "https://[::1]/", "https://localhost",
    "https://printer.local", "https://example.com:8443", "https://exa mple.com", "https://example.com/\u202egpj.exe", "https://аpple.com",
    "https://example.com/\"onx=", "//example.com", "https://2130706433", "https://example.com\\@evil.com",
])
async def test_links_that_could_mislead_are_refused(site, url):
    key = await _join(site)
    assert (await site.post("/me/entries", json={**ENTRY, "url": url}, headers=key)).status_code == 422
    assert (await site.put("/me", json={"name": "Ada", "links": [url]}, headers=key)).status_code == 422


async def test_text_is_plain_and_limits_hold(site):
    key = await _join(site)
    r = await site.put("/me", json={"name": "A\u202eda\n\x00B", "bio": "x"}, headers=key)
    assert r.json()["name"] == "Ada B"
    for bad in ({"name": "\u200b\u200b\u200b"}, {"name": "Ada", "interests": ["nonsense"]}, {"name": "Ada", "bio": "x" * 301}):
        assert (await site.put("/me", json=bad, headers=key)).status_code == 422, bad
    assert (await site.post("/me/entries", json={**ENTRY, "kind": rules.NETWORK}, headers=key)).status_code == 422
    assert (await site.post("/me/entries", json=ENTRY, headers=key)).status_code == 201
    assert (await site.post("/me/entries", json={**ENTRY, "url": ENTRY["url"] + "/"}, headers=key)).status_code == 409
    for i in range(rules.MAX_ENTRIES - 1):
        assert (await site.post("/me/entries", json={**ENTRY, "url": f"https://example.com/{i}"}, headers=key)).status_code == 201
    assert (await site.post("/me/entries", json={**ENTRY, "url": "https://example.com/more"}, headers=key)).status_code == 409


async def test_a_hidden_profile_is_gone_everywhere_but_keeps_its_name(site):
    key = await _join(site)
    await site.post("/me/entries", json=ENTRY, headers=key)
    assert (await site.post("/ada/report", json={"reason": "This is spam"})).status_code == 202
    assert [p["reports"] for p in await site.store.reported()] == [["This is spam"]]
    assert "reports" not in (await site.get("/me", headers=key)).json()
    await site.store.update("ada", {"hidden": True, "reports": []})
    assert (await site.get("/ada")).status_code == 404
    assert (await site.get("")).json()["total"] == (await site.get("/entries")).json()["total"] == 0
    assert (await site.delete("/me", headers=key)).status_code == 403
    assert (await site.post("", json={"handle": "ada", "name": "Again"}, headers=as_person("bob"))).status_code == 409


def test_new_profiles_and_edits_are_limited_apart_from_reading():
    limit = RateLimitMiddleware(app=None)._get_rate_limit
    assert limit("/v1/profiles", "POST") == (60, 3600)
    assert limit("/v1/profiles/me/entries", "POST") == limit("/v1/profiles/ada/report", "POST") == (60, 3600)
    assert limit("/v1/profiles", "GET") == limit("/v1/profiles/ada") == (240, 60)


# ---------------------------------------------------------------- messages --
def _public_key() -> str:
    point = ec.generate_private_key(ec.SECP256R1()).public_key().public_bytes(Encoding.X962, PublicFormat.UncompressedPoint)
    return base64.urlsafe_b64encode(point).decode()


SEALED = {"id": "m" * 22, "salt": "A" * 24, "iv": "B" * 16, "box": "C" * 64}


async def _pair(site):
    relay = MemoryRelay()
    site._transport.app.dependency_overrides[get_relay] = lambda: relay
    ada, bob = await _join(site), await _join(site, "bob")
    for who in (ada, bob):
        assert (await site.put("/me/chat-key", json={"key": _public_key()}, headers=who)).status_code == 200
    return relay, ada, bob


async def test_a_message_reaches_only_who_it_is_for_and_is_kept_nowhere(site):
    relay, ada, bob = await _pair(site)
    assert (await site.post("/messages/bob", json=SEALED, headers=ada)).json() == {"reached": 0}
    heard, other = stream(relay, "bob"), stream(relay, "ada")
    assert "ready" in await anext(heard) and "ready" in await anext(other)
    assert (await site.post("/messages/BOB", json={**SEALED, "from": "eve"}, headers=ada)).json() == {"reached": 1}
    got = json.loads((await anext(heard)).removeprefix("data: "))
    assert got["from"] == "ada" and got["box"] == SEALED["box"]  # the sender is who the sign-in says, and the first try is gone
    await heard.aclose()
    await other.aclose()
    assert (await site.post("/messages/bob", json=SEALED, headers=ada)).json() == {"reached": 0}
    assert SEALED["box"] not in site.store.path.read_text(encoding="utf-8") and not relay._open


async def test_who_may_send_and_receive(site):
    _, ada, bob = await _pair(site)
    eve = await _join(site, "eve")
    assert (await site.post("/messages/bob", json=SEALED)).status_code == 401
    assert (await site.get("/messages/stream")).status_code == 401
    assert (await site.post("/messages/bob", json=SEALED, headers=eve)).status_code == 409  # has not turned messages on
    assert (await site.post("/messages/eve", json=SEALED, headers=ada)).status_code == 409
    assert (await site.post("/messages/ada", json=SEALED, headers=ada)).status_code == 409
    await site.put("/me/chat-key", json={"key": None}, headers=bob)
    assert (await site.post("/messages/bob", json=SEALED, headers=ada)).status_code == 409
    await site.store.update("ada", {"hidden": True})
    assert (await site.post("/messages/bob", json=SEALED, headers=ada)).status_code == 403


@pytest.mark.parametrize("bad", [{"id": "short"}, {"iv": "x"}, {"box": "<script>" * 9}, {"box": "C" * 24_001}, {"v": 2}])
async def test_a_message_must_look_sealed(site, bad):
    _, ada, _ = await _pair(site)
    assert (await site.post("/messages/bob", json={**SEALED, **bad}, headers=ada)).status_code == 422


async def test_only_a_real_public_key_is_accepted(site):
    ada = await _join(site)
    off_the_curve = base64.urlsafe_b64encode(b"\x04" + b"\x01" * 64).decode()
    for key in ("A" * 88, off_the_curve, "x"):
        assert (await site.put("/me/chat-key", json={"key": key}, headers=ada)).status_code == 422
    assert (await site.get("/ada")).json()["chat_key"] is None


async def test_one_profile_cannot_hold_endless_connections():
    relay = MemoryRelay()
    streams = [stream(relay, "ada") for _ in range(MAX_LISTENERS + 1)]
    first = [await anext(s) for s in streams]
    assert ["ready" in f for f in first] == [True] * MAX_LISTENERS + [False]
    for s in streams:
        await s.aclose()
    assert not relay._open


def test_messages_have_their_own_write_limit():
    limit = RateLimitMiddleware(FastAPI())._get_rate_limit
    assert limit("/v1/profiles/messages/bob", "POST") == (120, 60) and limit("/v1/profiles/bob/report", "POST") == (60, 3600)


async def test_names_show_up_while_typing_and_despite_a_slip(tmp_path):
    from app.profiles.stores import FileStore

    store = FileStore(tmp_path / "people.json")
    for handle, name, bio in (("vincenzo", "Vincenzo Rossi", ""), ("maker-12", "Anna Vince", ""), ("zed", "Zed", "Friend of vincenzo"), ("ada", "Ada", "")):
        await store.create({"handle": handle, "name": name, "bio": bio, "links": [], "interests": []}, f"user_{handle}")

    async def found(q):
        return [p["handle"] for p in (await store.people(q, 24, 0))[0]]

    assert await found("vinc") == ["vincenzo", "maker-12", "zed"]
    assert (await found("vinzen"))[0] == "vincenzo" and await found("rossy") == ["vincenzo"]
    assert await found("ad") == ["ada"] and await found("qqqq") == [] and len(await found("")) == 4
