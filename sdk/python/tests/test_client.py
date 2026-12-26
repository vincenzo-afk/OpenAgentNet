from __future__ import annotations

import httpx
import json
import pytest

from interagentprotocol import InterAgentProtocolClient, InterAgentProtocolError


def test_send_task_sends_bearer_auth_and_payload() -> None:
    captured = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["authorization"] = request.headers["Authorization"]
        captured["json"] = request.read()
        return httpx.Response(201, json={"task_id": "t-1", "status": "pending"})

    transport = httpx.MockTransport(handler)
    with httpx.Client(transport=transport) as http_client:
        client = InterAgentProtocolClient("https://example.test/v1", token="secret", client=http_client)
        result = client.send_task("agent-1", "echo", {"text": "hi"})

    assert result["task_id"] == "t-1"
    assert captured["authorization"] == "Bearer secret"
    assert json.loads(captured["json"])["capability_slug"] == "echo"


def test_send_task_forwards_contract_id() -> None:
    captured = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["json"] = json.loads(request.read())
        return httpx.Response(201, json={"task_id": "t-1", "status": "pending"})

    with httpx.Client(transport=httpx.MockTransport(handler)) as http_client:
        client = InterAgentProtocolClient(client=http_client)
        client.send_task("agent-1", "echo", {"text": "hi"}, contract_id="contract-1")

    assert captured["json"]["contract_id"] == "contract-1"


def test_stream_task_chunks_decodes_server_sent_events() -> None:
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            headers={"content-type": "text/event-stream"},
            content=b'data: {"sequence": 0, "chunk": {"text": "hi"}}\n\ndata: {"sequence": 1, "is_final": true}\n\n',
        )

    with httpx.Client(transport=httpx.MockTransport(handler)) as http_client:
        client = InterAgentProtocolClient(client=http_client)
        events = list(client.stream_task_chunks("task-1"))

    assert events == [
        {"sequence": 0, "chunk": {"text": "hi"}},
        {"sequence": 1, "is_final": True},
    ]


def test_http_errors_raise_sdk_exception() -> None:
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(404, json={"detail": "missing"})

    with httpx.Client(transport=httpx.MockTransport(handler)) as http_client:
        client = InterAgentProtocolClient(client=http_client)
        with pytest.raises(InterAgentProtocolError) as error:
            client.get_task("missing")

    assert error.value.status_code == 404
    assert error.value.detail == {"detail": "missing"}


def test_security_calls_reach_the_right_places_and_refusals_say_why() -> None:
    seen = []

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.read() or b"null")
        seen.append((request.method, request.url.path, body))
        if request.url.path.endswith("/authorize"):
            return httpx.Response(403, json={"detail": "Ask first", "code": "tool-approval", "approval_id": "q1"})
        return httpx.Response(204) if request.method == "DELETE" else httpx.Response(200, json={})

    with httpx.Client(transport=httpx.MockTransport(handler)) as http_client:
        client = InterAgentProtocolClient("https://example.test/v1", client=http_client)
        with pytest.raises(InterAgentProtocolError) as no:
            client.authorize_tool("file.write", {"path": "x"}, task_id="t")
        client.create_delegation("b", ["sum"], hours=2)
        client.revoke_delegation("d1")
        client.send_task("a", "sum", {}, delegation_id="d1")
    assert no.value.status_code == 403 and no.value.detail["approval_id"] == "q1"
    assert seen[0] == ("POST", "/v1/security/tools/authorize", {"tool": "file.write", "arguments": {"path": "x"}, "task_id": "t"})
    assert seen[1][2] == {"to": "b", "capabilities": ["sum"], "hours": 2, "max_depth": 1, "needs_approval": False}
    assert seen[2][:2] == ("DELETE", "/v1/security/agent/delegations/d1") and seen[3][2]["delegation_id"] == "d1"
