"""Our own MCP server, asked the way AI apps ask it."""

from __future__ import annotations

import json
from pathlib import Path

import httpx
import pytest
from fastapi import FastAPI

from app.api.mcp import META, NEW, TOOLS, router
from app.api.v1.profiles import get_store
from app.api.v1.profiles import router as profiles
from app.profiles.stores import FileStore
from tests.people import as_their_ai, clerk_knows_everyone

LINK = {"name": "Mail sorter", "summary": "Sorts your inbox into three piles.", "url": "https://example.com/mail"}


@pytest.fixture
async def site(tmp_path, monkeypatch):
    clerk_knows_everyone(monkeypatch)
    app = FastAPI()
    app.include_router(profiles, prefix="/v1")
    app.include_router(router)
    store = FileStore(tmp_path / "profiles.json")
    app.dependency_overrides[get_store] = lambda: store

    @app.get("/v1/catalogue/resources")
    async def resources(q: str, per_page: int, category: str = "") -> dict:
        return {"query": q, "total": 1, "items": [{"slug": "whisper", "name": f"{q}/{category}/{per_page}", "license": None, "secret": 1}]}

    async with httpx.AsyncClient(transport=httpx.ASGITransport(app), base_url="http://t") as client:
        yield client


async def ask(site, method, params=None, headers=None, **more):
    return await site.post("/mcp", json={"jsonrpc": "2.0", "id": 7, "method": method, "params": params or {}, **more}, headers=headers)


async def ask_new(site, method, params=None, **headers):
    said = {"MCP-Protocol-Version": NEW, "Mcp-Method": method, **({"Mcp-Name": params["name"]} if params else {}), **headers}
    return await ask(site, method, {**(params or {}), "_meta": {META + "protocolVersion": NEW, META + "clientCapabilities": {}}}, said)


async def use(site, name, arguments=None, handle=None):
    r = (await ask(site, "tools/call", {"name": name, "arguments": arguments or {}}, as_their_ai(handle) if handle else None)).json()["result"]
    text = r["content"][0]["text"]
    return r["isError"], text if r["isError"] else json.loads(text)


async def test_an_app_that_begins_with_initialize(site):
    r = (await ask(site, "initialize", {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "x", "version": "1"}})).json()["result"]
    assert r["protocolVersion"] == "2025-06-18" and r["serverInfo"]["name"] == "interagentprotocol" and "tools" in r["capabilities"]
    assert (await ask(site, "initialize", {"protocolVersion": "2099-01-01"})).json()["result"]["protocolVersion"] == "2025-11-25"
    done = await site.post("/mcp", json={"jsonrpc": "2.0", "method": "notifications/initialized"})
    assert done.status_code == 202 and not done.content
    assert (await ask(site, "ping")).json()["result"] == {}
    tools = (await ask(site, "tools/list", headers={"MCP-Protocol-Version": "2025-11-25"})).json()["result"]["tools"]
    assert {t["name"] for t in tools} == set(TOOLS) and all(t["inputSchema"]["type"] == "object" for t in tools)
    both = await site.post("/mcp", json=[{"jsonrpc": "2.0", "id": i, "method": "ping"} for i in (1, 2)])
    assert [a["id"] for a in both.json()] == [1, 2]


async def test_an_app_that_says_its_version_every_time(site):
    found = (await ask_new(site, "server/discover")).json()["result"]
    assert found["supportedVersions"][0] == NEW and found["resultType"] == "complete" and found["_meta"][META + "serverInfo"]["name"] == "interagentprotocol"
    listed = (await ask_new(site, "tools/list")).json()["result"]
    assert listed["ttlMs"] and listed["cacheScope"] == "public"
    called = (await ask_new(site, "tools/call", {"name": "search_catalogue", "arguments": {"query": "speech"}})).json()["result"]
    assert called["resultType"] == "complete" and not called["isError"]
    for wrong in ({"MCP-Protocol-Version": "2025-06-18"}, {"Mcp-Method": "ping"}, {"Mcp-Name": "my_profile"}):
        r = await ask_new(site, "tools/call", {"name": "search_catalogue"}, **wrong)
        assert r.status_code == 400 and r.json()["error"]["code"] == -32020
    r = await ask(site, "tools/list", {"_meta": {META + "protocolVersion": "1900-01-01"}}, {"MCP-Protocol-Version": "1900-01-01"})
    assert r.status_code == 400 and r.json()["error"]["code"] == -32022 and NEW in r.json()["error"]["data"]["supported"]
    assert (await ask_new(site, "initialize")).status_code == 404


async def test_searching_needs_no_key_and_shows_only_what_a_card_has(site):
    bad, found = await use(site, "search_catalogue", {"query": "speech", "category": "models", "limit": 3})
    assert not bad and found["results"] == [{"slug": "whisper", "name": "speech/models/3"}]


async def test_publishing_with_a_persons_key(site):
    bad, why = await use(site, "publish_link", LINK)
    assert bad and "/account" in why
    assert (await use(site, "my_profile", handle="ada"))[0]
    assert (await use(site, "create_profile", {"handle": "ada", "name": "Ada"}, "ada"))[1]["page"].endswith("/u/ada")
    bad, made = await use(site, "publish_link", LINK, "ada")
    assert not bad and made["url"] == LINK["url"] and made["kind"] == "projects"
    assert (await use(site, "publish_link", {k: v for k, v in LINK.items() if k != "url"}, "ada"))[0]
    changed = (await use(site, "update_published", {"entry_id": made["id"], "name": "Post sorter"}, "ada"))[1]
    assert changed["name"] == "Post sorter" and changed["summary"] == LINK["summary"]
    assert (await use(site, "browse_published"))[1]["items"][0]["name"] == "Post sorter"
    await use(site, "create_profile", {"handle": "bob", "name": "Bob"}, "bob")
    assert (await use(site, "update_published", {"entry_id": made["id"], "name": "Mine now"}, "bob"))[0]
    assert (await use(site, "remove_published", {"entry_id": made["id"]}, "bob"))[0]
    assert (await use(site, "remove_published", {"entry_id": made["id"]}, "ada"))[1] == {"removed": made["id"]}
    assert (await use(site, "my_profile", handle="ada"))[1]["published"] == []


async def test_what_does_not_fit_is_refused(site):
    assert (await use(site, "search_catalogue", {"limit": 5000}))[0] and (await use(site, "search_catalogue", {"nonsense": 1}))[0]
    for slug in ("..", "../../internal/run-due", "a/b", ""):
        assert (await use(site, "get_catalogue_resource", {"slug": slug}))[0]
    assert (await ask(site, "tools/call", {"name": "rm"})).json()["error"]["code"] == -32602
    assert (await ask(site, "nothing/here")).json()["error"]["code"] == -32601
    assert (await site.post("/mcp", content="{", headers={"Content-Type": "application/json"})).json()["error"]["code"] == -32700
    assert (await site.post("/mcp", content="{}", headers={"Content-Type": "text/plain"})).status_code == 415
    assert (await site.post("/mcp", json=[{"jsonrpc": "2.0", "id": 1, "method": "ping"}] * 11)).status_code == 400
    assert (await site.post("/mcp", json=[])).status_code == 400 and (await site.post("/mcp", json=5)).status_code == 400
    assert (await ask(site, "ping", headers={"Origin": "https://evil.example"})).status_code == 403
    assert (await ask(site, "ping", headers={"Origin": "http://localhost:3000"})).status_code == 200
    assert (await site.get("/mcp")).status_code == 405 == (await site.delete("/mcp")).status_code


def test_the_program_for_your_computer_has_these_tools_too():
    program = (Path(__file__).parents[3] / "mcp-server/iap_mcp/server.py").read_text(encoding="utf-8")
    assert [t for t in TOOLS if f"def {t}(" not in program] == []
