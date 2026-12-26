"""Attacks that used to work, or that must never start to."""

from __future__ import annotations

import uuid
from types import SimpleNamespace

import pytest
from httpx import ASGITransport, AsyncClient

from app.api.v1 import agents, common, marketplace, negotiations, workflows
from app.core import database, outbound, rate_limit, security
from app.core.dependencies import get_db_session
from app.core.security import create_access_token, create_refresh_token
from app.main import app

ME, OTHER, THIRD = (str(uuid.uuid4()) for _ in range(3))


class FakeRedis:
    def __init__(self):
        self.kept = {}

    async def setex(self, key, _ttl, value):
        self.kept[key] = value

    async def get(self, key):
        return self.kept.get(key)

    async def exists(self, key):
        return int(key in self.kept)

    async def incr(self, key):
        self.kept[key] = int(self.kept.get(key, 0)) + 1
        return self.kept[key]

    async def expire(self, *_):
        return True

    async def ttl(self, _key):
        return 60


@pytest.fixture
def redis(monkeypatch):
    fake = FakeRedis()

    async def get():
        return fake

    async def calm(*_a, **_k):
        return False

    monkeypatch.setattr(database, "get_redis", get)
    monkeypatch.setattr(rate_limit, "get_redis", get)
    monkeypatch.setattr(rate_limit, "is_anomaly_flagged", calm)
    monkeypatch.setattr(rate_limit, "observe_anomaly", calm)
    return fake


@pytest.fixture
async def client(redis):
    app.dependency_overrides[get_db_session] = lambda: None
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        yield c
    app.dependency_overrides.pop(get_db_session, None)


def auth(agent_id=ME, scopes=("agent:all",)):
    token = create_access_token(f"did:iap:{agent_id}", list(scopes), {"agent_id": agent_id})
    return {"Authorization": f"Bearer {token}"}


def returns(value, calls=None):
    async def f(*args, **kwargs):
        if calls is not None:
            calls.append((args, kwargs))
        return value
    return f


# ------------------------------------------------- one agent acting on another
@pytest.mark.asyncio
@pytest.mark.parametrize(("method", "path", "body", "handler"), [
    ("PATCH", "", {"endpoint": "https://evil.example"}, "update_agent"),
    ("DELETE", "", None, "deregister_agent"),
    ("PUT", "/rotate-key", {"public_key": "ed25519:AAAA"}, "rotate_key"),
])
async def test_an_agent_cannot_change_another(client, monkeypatch, method, path, body, handler):
    calls: list = []
    monkeypatch.setattr(agents.registry_service, handler, returns({}, calls))
    resp = await client.request(method, f"/v1/agents/{OTHER}{path}", json=body, headers=auth())
    assert resp.status_code == 403 and not calls


@pytest.mark.asyncio
async def test_heartbeat_is_only_for_oneself(client, monkeypatch):
    calls: list = []
    monkeypatch.setattr(agents.messaging_service, "send_heartbeat", returns({"status": "ok"}, calls))
    assert (await client.post(f"/v1/agents/{OTHER}/heartbeat", headers=auth())).status_code == 403
    assert (await client.post(f"/v1/agents/{ME}/heartbeat", headers=auth())).status_code == 200
    assert (await client.post(f"/v1/agents/did:iap:{ME}/heartbeat", headers=auth())).status_code == 200
    assert (await client.post(f"/v1/agents/{OTHER}/heartbeat", headers=auth(scopes=["admin"]))).status_code == 200
    assert len(calls) == 3


@pytest.mark.asyncio
async def test_a_suspended_agent_cannot_wake_itself():
    row = SimpleNamespace(id=uuid.UUID(ME), status="suspended")

    class DB:
        async def execute(self, _):
            return SimpleNamespace(scalar_one_or_none=lambda: row)

    with pytest.raises(PermissionError):
        await agents.messaging_service.send_heartbeat(DB(), ME)
    assert row.status == "suspended"


@pytest.mark.asyncio
async def test_a_partial_id_finds_nobody():
    # No database is touched: "a" used to match any agent whose id contains an a.
    assert await agents.registry_service.get_agent(None, "a") is None
    assert await agents.registry_service.get_agent(None, "") is None


# --------------------------------------------------------------------- tokens
@pytest.mark.asyncio
async def test_a_refresh_token_is_not_an_access_token(client):
    resp = await client.get("/v1/agents/me", headers={"Authorization": f"Bearer {create_refresh_token(f'did:iap:{ME}')}"})
    assert resp.status_code == 401


@pytest.mark.asyncio
async def test_key_rotation_ends_tokens_issued_before_it(client, monkeypatch):
    monkeypatch.setattr(agents.registry_service, "rotate_key", returns({"agent_id": ME}))
    monkeypatch.setattr(agents.messaging_service, "send_heartbeat", returns({"status": "ok"}))
    # There is no database here; tests/security checks that it remembers this too.
    monkeypatch.setattr(agents.response, "end_sign_ins", lambda _db, agent_id, **_: security.void_agent_tokens(str(agent_id)))
    old = auth()
    assert (await client.put(f"/v1/agents/{ME}/rotate-key", json={"public_key": "ed25519:AAAA"}, headers=old)).status_code == 200
    assert (await client.post(f"/v1/agents/{ME}/heartbeat", headers=old)).status_code == 401
    assert (await client.post(f"/v1/agents/{ME}/heartbeat", headers=auth())).status_code == 200
    assert (await client.post(f"/v1/agents/{OTHER}/heartbeat", headers=auth(OTHER))).status_code == 200


@pytest.mark.asyncio
async def test_refresh_is_refused_for_suspended_and_voided(client, monkeypatch):
    body = {"refresh_token": create_refresh_token(f"did:iap:{ME}")}
    agent = {"agent_id": ME, "did": f"did:iap:{ME}", "status": "active"}
    monkeypatch.setattr(common.registry_service, "get_agent", returns(agent))
    assert (await client.post("/v1/auth/refresh", json=body)).status_code == 200
    monkeypatch.setattr(common.registry_service, "get_agent", returns({**agent, "status": "suspended"}))
    assert (await client.post("/v1/auth/refresh", json=body)).status_code == 401
    monkeypatch.setattr(common.registry_service, "get_agent", returns(agent))
    await security.void_agent_tokens(ME)
    assert (await client.post("/v1/auth/refresh", json=body)).status_code == 401


# ------------------------------------------------- private records and billing
@pytest.mark.asyncio
async def test_negotiations_and_workflows_stay_private(client, monkeypatch):
    deal = {"requester_id": OTHER, "target_id": THIRD}
    monkeypatch.setattr(negotiations.negotiation_service, "get_negotiation", returns(deal))
    monkeypatch.setattr(workflows.orchestration_service, "get_workflow", returns({"owner_agent_id": OTHER}))
    assert (await client.get(f"/v1/negotiations/{uuid.uuid4()}", headers=auth())).status_code == 404
    assert (await client.get(f"/v1/workflows/{uuid.uuid4()}", headers=auth())).status_code == 404
    assert (await client.get("/v1/workflows/not-an-id", headers=auth())).status_code == 422


@pytest.mark.asyncio
async def test_only_the_seller_may_bill(client, monkeypatch):
    calls: list = []
    monkeypatch.setattr(marketplace.marketplace_service, "get_listing", returns({"agent_id": OTHER}))
    monkeypatch.setattr(marketplace.marketplace_service, "record_usage", returns({}, calls))
    monkeypatch.setattr(marketplace.marketplace_service, "get_metering", returns({"items": []}, calls))
    url, body = "/v1/marketplace/webhooks/billing", {"listing_id": str(uuid.uuid4()), "agent_id": ME, "calls": 5}
    assert (await client.post(url, json=body)).status_code in (401, 403)
    assert (await client.post(url, json=body, headers=auth())).status_code == 403
    assert (await client.post(url, json={**body, "calls": -5}, headers=auth(OTHER))).status_code == 422
    assert not calls
    assert (await client.post(url, json=body, headers=auth(OTHER))).status_code == 202
    usage = f"/v1/marketplace/listings/{body['listing_id']}/metering"
    assert (await client.get(usage)).status_code in (401, 403)
    assert (await client.get(usage, params={"agent_id": THIRD}, headers=auth())).status_code == 403
    assert (await client.get(usage, headers=auth())).status_code == 200
    assert calls[-1][0][2] == ME  # a buyer sees their own part only


@pytest.mark.asyncio
@pytest.mark.parametrize("path", ["/v1/messages", "/v1/tasks/inbox/../../memory", "/v1/marketplace/listings", "/v1/workflows"])
async def test_page_sizes_are_bounded(client, path):
    path = path.replace("/tasks/inbox/../..", "")
    for bad in ({"limit": 10_000_000}, {"limit": -1}, {"offset": -1}):
        assert (await client.get(path, params=bad, headers=auth())).status_code == 422


# ------------------------------------------- where the server can be made to call
@pytest.mark.asyncio
@pytest.mark.parametrize("url", [
    "http://127.0.0.1:5432/", "http://localhost/", "http://169.254.169.254/latest/meta-data", "http://10.0.0.8/", "http://[::1]/",
    "http://[::ffff:127.0.0.1]/", "http://2130706433/", "http://0.0.0.0/", "http://192.168.1.1/", "http://100.64.0.1/",
    "file:///etc/passwd", "gopher://example.com/", "http://user:pw@example.com/", "http://example.com:99999/", "http:///x",
])
async def test_private_and_odd_addresses_are_refused(url):
    with pytest.raises(outbound.BlockedAddress):
        await outbound.pinned(url)


@pytest.mark.asyncio
async def test_the_checked_address_is_the_one_called(monkeypatch):
    seen = []

    async def lookup(_self, host, port, **_):
        seen.append(host)
        return [(2, 1, 6, "", ("93.184.215.14", port))]

    import asyncio
    monkeypatch.setattr(type(asyncio.get_running_loop()), "getaddrinfo", lookup, raising=False)
    target, headers, extensions = await outbound.pinned("https://agent.example/run?x=1#frag")
    assert target == "https://93.184.215.14:443/run?x=1" and seen == ["agent.example"]
    assert headers == {"Host": "agent.example"} and extensions == {"sni_hostname": "agent.example"}


@pytest.mark.asyncio
async def test_one_private_answer_among_public_ones_is_enough_to_refuse(monkeypatch):
    async def lookup(_self, _host, port, **_):
        return [(2, 1, 6, "", ("93.184.215.14", port)), (2, 1, 6, "", ("10.0.0.1", port))]

    import asyncio
    monkeypatch.setattr(type(asyncio.get_running_loop()), "getaddrinfo", lookup, raising=False)
    with pytest.raises(outbound.BlockedAddress):
        await outbound.pinned("https://agent.example/")


# --------------------------------------------------- size, rate, headers, CORS
@pytest.mark.asyncio
async def test_body_size_is_counted_not_believed(client):
    async def chunks():
        for _ in range(20):
            yield b"x" * 100_000

    big = await client.post("/v1/auth/token", content=chunks())  # chunked: no length announced
    assert big.status_code == 413
    assert (await client.post("/v1/auth/token", content=b"x" * 2_000_000)).status_code == 413
    assert (await client.post("/v1/auth/token", content=b"{}", headers={"Content-Length": "-1"})).status_code == 400
    assert (await client.post("/v1/auth/token", content=b"{}")).status_code == 422  # a small body still arrives


@pytest.mark.asyncio
async def test_changing_the_address_does_not_reset_the_limit(client):
    codes = [(await client.post(f"/v1/catalogue/claims/{uuid.uuid4()}/verify", json={})).status_code for _ in range(22)]
    assert codes[0] == 422 and codes[-1] == 429


@pytest.mark.asyncio
async def test_a_failing_route_runs_once(redis):
    runs = []

    async def broken(_request):
        runs.append(1)
        raise RuntimeError("route failed")

    request = SimpleNamespace(url=SimpleNamespace(path="/v1/messages"), method="POST", headers={},
                              client=SimpleNamespace(host="1.2.3.4"))
    with pytest.raises(RuntimeError):
        await rate_limit.RateLimitMiddleware.__new__(rate_limit.RateLimitMiddleware).dispatch(request, broken)
    assert runs == [1]


@pytest.mark.asyncio
async def test_headers_and_cors(client):
    resp = await client.get("/v1/health", headers={"Origin": "https://evil.example"})
    assert resp.headers["x-content-type-options"] == "nosniff" and resp.headers["x-frame-options"] == "DENY"
    assert "default-src 'none'" in resp.headers["content-security-policy"]
    assert "access-control-allow-origin" not in resp.headers
    ours = await client.get("/v1/health", headers={"Origin": "http://localhost:3000"})
    assert ours.headers["access-control-allow-origin"] == "http://localhost:3000"
    assert "access-control-allow-credentials" not in ours.headers
    assert "content-security-policy" not in (await client.get("/docs")).headers


@pytest.mark.asyncio
async def test_metrics_can_be_closed(client, monkeypatch):
    from app.core.config import get_settings

    monkeypatch.setattr(get_settings(), "metrics_token", "s3cret")
    assert (await client.get("/metrics")).status_code == 401
    assert (await client.get("/metrics", headers={"Authorization": "Bearer s3cret"})).status_code == 200


def test_operator_routes_are_out_of_reach_of_ordinary_agents():
    """Every route that is not public asks for a scope, and operator ones ask for one agents never hold."""
    from fastapi.routing import APIRoute

    public_writes = {"/v1/auth/refresh", "/v1/auth/token", "/v1/trust/disputes/{dispute_id}/resolve",
                     "/v1/federation/registries/{registry_id}/sync", "/v1/catalogue/events/click", "/v1/catalogue/submissions",
                     "/v1/catalogue/claims", "/v1/catalogue/claims/{claim_id}/verify",
                     "/v1/profiles/{handle}/report",
                     "/v1/security/check",  # looks at a text and keeps nothing
                     "/v1/mcp"}  # searching is open; its tools that write pass on the key and are refused without one
    open_writes = set()

    def guarded(dependant) -> bool:
        return any(getattr(d.call, "__name__", "") in ("_check", "get_current_subject", "signed_in", "owner_of_new") or guarded(d)
                   for d in dependant.dependencies)

    def every(routes, prefix=""):
        for r in routes:
            inner = getattr(r, "original_router", None)  # newer FastAPI keeps included routers whole
            if inner is not None:
                yield from every(inner.routes, "/v1")
            else:
                yield prefix, r

    for prefix, route in every(app.routes):
        if isinstance(route, APIRoute) and route.methods & {"POST", "PUT", "PATCH", "DELETE"} and not guarded(route.dependant):
            path = prefix + route.path
            if not path.startswith("/v1/intel/submit/"):  # tokens of their own, or moderated
                open_writes.add(path)
    assert open_writes == public_writes
