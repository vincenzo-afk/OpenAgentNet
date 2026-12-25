"""Profiles through the real endpoints, kept in a file as the local preview does. The PostgreSQL side of the
same rules is in tests/integration/test_profiles_db.py."""

from __future__ import annotations

import json

import httpx
import pytest
from fastapi import FastAPI

from app.api.v1.profiles import get_store, router
from app.core.rate_limit import RateLimitMiddleware
from app.profiles import rules
from app.profiles.stores import FileStore

ENTRY = {"name": "Mail sorter", "summary": "Sorts your inbox into three piles.", "url": "https://example.com/mail"}


@pytest.fixture
async def site(tmp_path):
    app = FastAPI()
    app.include_router(router, prefix="/v1")
    store = FileStore(tmp_path / "profiles.json")
    app.dependency_overrides[get_store] = lambda: store
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app), base_url="http://t/v1/profiles", follow_redirects=True) as client:
        client.store = store
        yield client


async def _join(site, handle="ada", **more):
    r = await site.post("", json={"handle": handle, "name": handle.title(), **more})
    assert r.status_code == 201, r.text
    return {"X-Profile-Key": r.json()["key"]}


async def test_what_someone_publishes_is_on_their_page_for_everyone(site):
    key = await _join(site, bio="Builds agents", interests=["agents"], links=["https://example.com"])
    made = await site.post("/me/entries", json=ENTRY, headers=key)
    assert made.status_code == 201
    page = (await site.get("/ADA")).json()
    assert page["bio"] == "Builds agents" and [e["name"] for e in page["items"]] == ["Mail sorter"]
    assert not {"key_hash", "reports", "hidden"} & page.keys()
    assert (await site.get("")).json()["items"][0]["entries"] == 1
    assert (await site.get("/entries", params={"handles": "ada,bob"})).json()["items"][0]["by"] == "Ada"
    assert (await site.get("/entries", params={"handles": "bob"})).json()["total"] == 0
    assert (await site.get("/entries", params={"handles": ""})).json()["total"] == 0
    assert (await site.get("/entries", params={"q": "inbox sorter"})).json()["total"] == 1


async def test_only_the_key_opens_a_profile_and_one_person_cannot_touch_anothers(site):
    ada, bob = await _join(site), await _join(site, "bob")
    made = (await site.post("/me/entries", json=ENTRY, headers=ada)).json()
    for call in (site.put(f"/me/entries/{made['id']}", json={**ENTRY, "name": "Mine now"}, headers=bob),
                 site.delete(f"/me/entries/{made['id']}", headers=bob)):
        assert (await call).status_code == 409
    for headers in ({}, {"X-Profile-Key": "oanp_guess"}, {"X-Profile-Key": ""}):
        assert (await site.get("/me", headers=headers)).status_code == 401
    assert (await site.get("/ada")).json()["items"][0]["name"] == "Mail sorter"


async def test_the_key_is_kept_only_as_a_hash_and_a_new_one_replaces_it(site):
    old = await _join(site)
    assert old["X-Profile-Key"] not in site.store.path.read_text(encoding="utf-8")
    new = {"X-Profile-Key": (await site.post("/me/key", headers=old)).json()["key"]}
    assert (await site.get("/me", headers=old)).status_code == 401
    assert (await site.get("/me", headers=new)).json()["handle"] == "ada"


async def test_profiles_survive_a_restart_and_leave_nothing_behind_when_deleted(site):
    key = await _join(site)
    await site.post("/me/entries", json=ENTRY, headers=key)
    site.store._data = None  # as after a restart
    assert (await site.get("/ada")).json()["total"] == 1
    assert (await site.delete("/me", headers=key)).status_code == 204
    assert json.loads(site.store.path.read_text(encoding="utf-8")) == {"profiles": {}, "entries": []}
    assert (await site.get("/ada")).status_code == 404


async def test_names_are_unique_and_reserved_ones_refused(site):
    await _join(site)
    assert (await site.post("", json={"handle": "@ADA", "name": "Other"})).status_code == 409
    for bad in ("admin", "me", "openagentnet", "open-agent-net", "ab", "a--b", "-abc", "a b", "аdmin", "x" * 31):
        assert (await site.post("", json={"handle": bad, "name": "Other"})).status_code == 422, bad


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
    assert (await site.post("", json={"handle": "ada", "name": "Again"})).status_code == 409


def test_new_profiles_and_edits_are_limited_apart_from_reading():
    limit = RateLimitMiddleware(app=None)._get_rate_limit
    assert limit("/v1/profiles", "POST") == (5, 3600)
    assert limit("/v1/profiles/me/entries", "POST") == limit("/v1/profiles/ada/report", "POST") == (60, 3600)
    assert limit("/v1/profiles", "GET") == limit("/v1/profiles/ada") == (240, 60)
