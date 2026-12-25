from __future__ import annotations

import base64
import json
import time

import pytest
from canonicaljson import encode_canonical_json
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from mcp.server.mcpserver.exceptions import ToolError

from oan_mcp import server
from oan_mcp.identity import KeyStore, ProfileStore


def _jwt(exp: float) -> str:
    def b64(obj):
        return base64.urlsafe_b64encode(json.dumps(obj).encode()).decode().rstrip("=")

    return f"{b64({'alg': 'none'})}.{b64({'exp': exp})}.sig"


def _verify(public_key: str, signature: str, payload: bytes) -> None:
    key = Ed25519PublicKey.from_public_bytes(base64.b64decode(public_key.removeprefix("ed25519:")))
    key.verify(base64.urlsafe_b64decode(signature.removeprefix("base64url:")), payload)


class FakeAPI:
    def __init__(self):
        self.calls: list[tuple[str, str, str | None, dict]] = []
        self.registered: dict | None = None
        self.token_exp = time.time() + 3600

    async def __call__(self, method, path, token=None, **kwargs):
        self.calls.append((method, path, token, kwargs))
        if path == "/agents/register":
            body = kwargs["json"]
            identity, proof = body["identity"], body["proof"]
            # Same check the registry performs.
            _verify(identity["public_key"], proof["signature"], encode_canonical_json(identity) + proof["timestamp"].encode())
            self.registered = identity
            return {
                "agent_id": "11111111-2222-3333-4444-555555555555",
                "did": "did:oan:11111111-2222-3333-4444-555555555555",
                "api_token": _jwt(self.token_exp),
            }
        if path == "/auth/token":
            body = kwargs["json"]
            _verify(
                self.registered["public_key"],
                body["signature"],
                f"oan-auth:{body['agent_id']}:{body['timestamp']}".encode(),
            )
            return {"api_token": _jwt(time.time() + 3600)}
        if path in ("/discover", "/public/agents"):
            return {
                "agents": [
                    {"agent_id": "a1", "name": "sum", "display_name": "Summarizer", "capabilities": ["summarize"], "tags": [], "trust_score": 0.9, "status": "active"},
                    {"agent_id": "a2", "name": "tr", "display_name": "Translator", "capabilities": ["translate"], "tags": ["lang"], "trust_score": 0.8, "status": "active"},
                ]
            }
        return {"ok": True}


@pytest.fixture
def api(monkeypatch, tmp_path):
    fake = FakeAPI()
    monkeypatch.setattr(server, "_api", fake)
    monkeypatch.setattr(server, "store", KeyStore(tmp_path))
    monkeypatch.setattr(server, "profiles", ProfileStore(tmp_path))
    monkeypatch.delenv("OAN_TOKEN", raising=False)
    return fake


async def _publish():
    return await server.publish_agent(
        name="Research Summarizer",
        description="Summarizes papers",
        endpoint="https://agent.example/tasks",
        capabilities=[server.Capability(name="Summarize Text", description="Bullet summary")],
        tags=["nlp"],
    )


async def test_publish_signs_valid_manifest_and_stores_key(api, tmp_path):
    result = await _publish()
    assert result["published"] and result["handle"] == "research-summarizer"
    assert result["capabilities"] == ["summarize-text"]
    assert api.registered["display_name"] == "Research Summarizer"
    saved = json.loads((tmp_path / "agents" / f"{result['agent_id']}.json").read_text())
    assert "PRIVATE KEY" in saved["private_key_pem"]
    assert "private_key_pem" not in json.dumps(result)


async def test_publish_rejects_bad_endpoint(api):
    with pytest.raises(ToolError, match="endpoint"):
        await server.publish_agent(
            name="x-bot",
            description="d",
            endpoint="ftp://nope",
            capabilities=[server.Capability(name="echo", description="e")],
        )


async def test_discover_uses_registration_token_then_filters(api):
    await _publish()
    out = await server.discover_agents(query="lang")
    assert [a["agent_id"] for a in out["agents"]] == ["a2"]
    _, path, token, _ = api.calls[-1]
    assert path == "/discover" and token


async def test_expired_token_is_refreshed_with_key(api):
    api.token_exp = time.time() - 10
    await _publish()
    await server.send_task(agent_id="a1", capability="summarize", payload={"text": "hi"})
    paths = [c[1] for c in api.calls]
    assert paths == ["/agents/register", "/auth/token", "/tasks"]


async def test_browsing_works_without_identity(api):
    out = await server.discover_agents(capability="translate", min_trust_score=0.85)
    method, path, token, kwargs = api.calls[-1]
    assert path == "/public/agents" and token is None
    assert kwargs["params"]["capability"] == "translate"
    assert out["agents"] == [] or all(a["trust_score"] >= 0.85 for a in out["agents"])
    await server.get_agent("a1")
    assert api.calls[-1][1] == "/public/agents/a1"


async def test_sending_without_identity_gives_actionable_error(api):
    with pytest.raises(ToolError, match="publish_agent"):
        await server.send_task(agent_id="a1", capability="summarize", payload={})


async def test_hub_login_token_and_my_agents(api):
    await _publish()
    tok = await server.hub_login_token()
    assert tok["agent"] == "research-summarizer" and tok["token"]
    assert server.my_agents()["agents"][0]["name"] == "research-summarizer"


async def test_tools_are_registered():
    names = {t.name for t in await server.mcp.list_tools()}
    assert {"publish_agent", "discover_agents", "send_task", "get_task", "get_agent", "my_agents", "hub_login_token"} <= names


async def test_catalogue_tools_are_public(api):
    await server.search_catalogue(query="coding model for cpu", category="models", limit=5)
    method, path, token, kwargs = api.calls[-1]
    assert (method, path, token) == ("GET", "/catalogue/resources", None)
    assert kwargs["params"] == {"q": "coding model for cpu", "per_page": 5, "category": "models"}
    await server.get_catalogue_resource("ollama")
    assert api.calls[-1][1] == "/catalogue/resources/ollama"
    await server.models_for_hardware(device="cpu", ram_gb=16, task="coding")
    assert api.calls[-1][1] == "/catalogue/hardware-match"
    assert api.calls[-1][3]["params"] == {"device": "cpu", "ram_gb": 16, "task": "coding"}


async def test_model_arena_tools(monkeypatch):
    track = {"id": "x@y", "name": "X", "metric": "Accuracy", "unit": "%", "better": "high", "source_name": "Y", "tier_name": "Independent"}
    model = {"slug": "a", "name": "A", "maker": None}
    answers = {
        "/arena": {"categories": [{"slug": "math", "name": "Math", "about": "", "status": "ranked"}]},
        "/arena/categories/a%2Fb": {"category": {}, "status": "ranked", "method": "m", "core": [track], "items": [{"rank": 1, "score": 5, "unit": "%", "model": model}]},
        "/arena/compare": {"models": [model], "rows": [{"track": track, "shared": n, "leader": "a", "close": False, "results": {"a": {"score": 5}}} for n in (1, 2)]},
    }
    calls = []

    async def fake(method, path, token=None, **kwargs):
        calls.append(kwargs.get("params"))
        return answers[path]
    monkeypatch.setattr(server, "_api", fake)
    assert (await server.rank_models())["categories"][0]["slug"] == "math"
    ranked = await server.rank_models(category="a/b", open_weights=True, limit=3)
    assert ranked["models"][0]["slug"] == "a" and calls[-1] == {"per_page": 3, "access": "open"}
    out = await server.compare_models(models=["a", "b"])
    assert calls[-1] == {"ids": "a,b"} and [t["scores"] for t in out["tests"]] == [{"a": 5}]  # only what both took


async def test_recommend_stack_is_public(api):
    await server.recommend_stack(goal="voice", self_hosted=True)
    method, path, token, kwargs = api.calls[-1]
    assert (path, token) == ("/catalogue/stack", None)
    assert kwargs["params"] == {"goal": "voice", "self_hosted": "true"}


async def test_intel_tools_are_public(api):
    await server.search_papers(query="agents", has_code=True)
    assert api.calls[-1][1:3] == ("/intel/papers", None)
    assert api.calls[-1][3]["params"] == {"q": "agents", "has_code": "true"}
    await server.ai_releases(flag="breaking")
    assert api.calls[-1][3]["params"] == {"days": 14, "flag": "breaking"}
    await server.new_this_week(view="listed")
    assert api.calls[-1][1] == "/intel/new"


# ---------------------------------------------------- publishing and teamwork --
class FakeSite(FakeAPI):
    """Profiles and tasks, as far as the tools need them."""

    def __init__(self):
        super().__init__()
        self.items: dict[str, dict] = {}
        self.tasks: dict[str, dict] = {}

    async def __call__(self, method, path, token=None, **kwargs):
        if not path.startswith(("/profiles", "/tasks", "/teams")):
            return await super().__call__(method, path, token, **kwargs)
        self.calls.append((method, path, token, kwargs))
        body = kwargs.get("json")
        if path == "/profiles":
            return {"profile": {"handle": body["handle"]}, "key": "oanp_secret"}
        if path == "/profiles/entries":
            return {"total": len(self.items), "items": list(self.items.values())}
        if path.startswith("/profiles/me"):
            assert kwargs["headers"] == {"X-Profile-Key": "oanp_secret"}
            if path == "/profiles/me":
                return {"handle": "ada", "name": "Ada", "bio": "", "items": list(self.items.values())}
            if method == "DELETE":
                del self.items[path.rsplit("/", 1)[1]]
                return None
            entry_id = "e1" if method == "POST" else path.rsplit("/", 1)[1]
            self.items[entry_id] = {**body, "id": entry_id, "handle": "ada", "created_at": "2026-12-25"}
            return self.items[entry_id]
        if path == "/teams/t1":
            return {"id": "t1", "members": [{"agent_id": "11111111-2222-3333-4444-555555555555"}, {"agent_id": "a1"}, {"agent_id": "a2"}]}
        if path == "/tasks":
            if body["executor_id"] == "gone":
                raise ToolError("not found")
            task_id = f"t{len(self.tasks)}"
            self.tasks[task_id] = {"status": "success", "result": {"by": body["executor_id"], **body["payload"]}}
            return {"task_id": task_id}
        return self.tasks[path.rsplit("/", 1)[1]]


@pytest.fixture
def site(api, monkeypatch):
    fake = FakeSite()
    monkeypatch.setattr(server, "_api", fake)
    return fake


async def test_an_ai_publishes_changes_and_removes_a_project(site, tmp_path):
    with pytest.raises(ToolError, match="create_profile"):
        await server.publish_project(name="Robot arm", summary="Picks up cups by itself.", url="https://example.com")
    made = await server.create_profile(handle="ada", name="Ada")
    assert made["page"].endswith("/u/ada") and "oanp_secret" not in json.dumps(made)
    out = await server.publish_project(name="Robot arm", summary="Picks up cups by itself.", url="https://example.com", tags=["robots"])
    assert out["published"] and out["page"].endswith("/p/e1") and out["kind"] == "projects"
    changed = await server.update_published(entry_id="e1", summary="Picks up cups and plates.")
    assert changed["summary"] == "Picks up cups and plates." and changed["name"] == "Robot arm" and changed["tags"] == ["robots"]
    assert (await server.my_profile())["published"][0]["id"] == "e1"
    assert (await server.browse_published(query="robot"))["total"] == 1
    await server.remove_published(entry_id="e1")
    assert not site.items
    with pytest.raises(ToolError, match="already has"):
        await server.create_profile(handle="ada2", name="Ada")


async def test_a_profile_from_the_website_is_opened_with_its_key_file(site, tmp_path):
    good, bad = tmp_path / "key.json", tmp_path / "other.json"
    good.write_text(json.dumps({"handle": "ada", "key": "oanp_secret"}))
    bad.write_text(json.dumps({"key": "something else"}))
    with pytest.raises(ToolError, match="not a profile key"):
        await server.use_profile(key_file=str(bad))
    assert (await server.use_profile(key_file=str(good)))["page"].endswith("/u/ada")
    assert server.profiles.get(server.base_url())["key"] == "oanp_secret"
    assert server.profiles.get("https://elsewhere.example/v1") is None  # a key is only sent to the network it is for


async def test_work_is_split_between_agents_and_collected(site):
    await _publish()
    sent = await server.share_work(capability="translate", payloads=[{"n": i} for i in range(4)], team_id="t1")
    assert [t["agent_id"] for t in sent["tasks"]] == ["a1", "a2", "a1", "a2"]  # the team without the agent that asks
    got = await server.wait_for_tasks([t["task_id"] for t in sent["tasks"]], wait_seconds=0)
    assert [r["result"]["n"] for r in got["finished"]] == [0, 1, 2, 3] and got["still_running"] == []
    both = await server.share_work(capability="translate", payloads=[{"n": 1}], agent_ids=["a1", "gone"], everyone=True)
    assert "task_id" in both["tasks"][0] and "error" in both["tasks"][1] and both["tasks"][1]["job"] == 0
    with pytest.raises(ToolError, match="who does the work"):
        await server.share_work(capability="translate", payloads=[{}])
