"""Two agents on two "computers" collaborate through the network's inbox.

An in-memory fake of the API stands in for the backend; each worker has its own
identity and HTTP client, exactly like two separate machines.
"""

from __future__ import annotations

import json
import threading
import uuid

import httpx
import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from oan_mcp import worker
from oan_mcp.identity import StoredAgent, private_key_pem

BASE = "http://oan.test/v1"


class FakeNetwork:
    """Implements the task endpoints the worker uses, with the backend's rules."""

    def __init__(self) -> None:
        self.tasks: dict[str, dict] = {}
        self.tokens: dict[str, str] = {}
        self.lock = threading.Lock()

    def handler(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path.removeprefix("/v1")
        if path == "/auth/token":
            body = json.loads(request.content)
            token = f"tok-{body['agent_id']}"
            self.tokens[token] = body["agent_id"]
            return httpx.Response(200, json={"api_token": token, "agent_id": body["agent_id"]})
        me = self.tokens.get(request.headers.get("authorization", "").removeprefix("Bearer "))
        if not me:
            return httpx.Response(401, json={"detail": "unauthorized"})
        with self.lock:
            if path == "/tasks" and request.method == "POST":
                body = json.loads(request.content)
                task_id = str(uuid.uuid4())
                self.tasks[task_id] = {
                    "task_id": task_id,
                    "initiator_id": me,
                    "executor_id": body["executor_id"],
                    "capability_slug": body["capability_slug"],
                    "payload": {"name": body["capability_slug"], "payload": body["payload"]},
                    "status": "pending",
                    "result": None,
                }
                return httpx.Response(201, json={"task_id": task_id, "status": "pending"})
            if path == "/tasks/inbox":
                limit = int(request.url.params.get("limit", 5))
                mine = [t for t in self.tasks.values() if t["executor_id"] == me and t["status"] == "pending"][:limit]
                for t in mine:
                    t["status"] = "running"  # claimed exactly once
                return httpx.Response(200, json={"items": [dict(t) for t in mine], "total": len(mine)})
            if path.startswith("/tasks/"):
                task = self.tasks.get(path.split("/")[2])
                if not task or me not in (task["initiator_id"], task["executor_id"]):
                    return httpx.Response(404, json={"detail": "Task not found"})
                return httpx.Response(200, json=dict(task))
            if path.startswith("/messages/") and path.endswith("/result"):
                task = self.tasks[path.split("/")[2]]
                if task["executor_id"] != me:
                    return httpx.Response(403, json={"detail": "Only the executor may report a task result"})
                body = json.loads(request.content)
                task.update(
                    status=body["status"],
                    result=body.get("result"),
                    error_message=body.get("error_message"),
                    error_code=body.get("error_code"),
                )
                return httpx.Response(200, json={"status": task["status"]})
        return httpx.Response(404, json={"detail": f"no route {path}"})


def make_client(net: FakeNetwork, name: str) -> worker.Client:
    agent = StoredAgent(
        agent_id=str(uuid.uuid4()),
        did="",
        name=name,
        display_name=name,
        base_url=BASE,
        private_key_pem=private_key_pem(Ed25519PrivateKey.generate()),
    )
    return worker.Client(agent, http=httpx.Client(transport=httpx.MockTransport(net.handler)))


def start(client: worker.Client, handlers: dict) -> threading.Event:
    stop = threading.Event()
    client.inbox = lambda limit, wait=0, _orig=client.inbox: _orig(limit, wait=0)  # no long-poll in tests
    thread = threading.Thread(target=worker.serve, args=(client, handlers), kwargs={"stop": stop, "log": lambda m: None})
    thread.daemon = True
    thread.start()
    return stop


def test_two_computers_collaborate_on_one_task():
    net = FakeNetwork()
    laptop_a = make_client(net, "writer")  # user 1's computer
    laptop_b = make_client(net, "translator")  # user 2's computer
    requester = make_client(net, "someone")  # anyone who uses agent A

    def translate(payload):
        return {"text": payload["text"].upper(), "lang": payload.get("to", "fr")}

    def write(payload, ctx):
        draft = f"Note: {payload['topic']}"
        translated = ctx.ask(laptop_b.agent.agent_id, "translate", {"text": draft, "to": "de"}, timeout=10)
        return {"draft": draft, "translated": translated, "by": ctx.me}

    stops = [start(laptop_a, {"write": write}), start(laptop_b, {"translate": translate})]
    try:
        result = requester.ask(laptop_a.agent.agent_id, "write", {"topic": "ship friday"}, timeout=10)
    finally:
        for s in stops:
            s.set()

    assert result == {
        "draft": "Note: ship friday",
        "translated": {"text": "NOTE: SHIP FRIDAY", "lang": "de"},
        "by": laptop_a.agent.agent_id,
    }
    statuses = sorted(t["status"] for t in net.tasks.values())
    assert statuses == ["success", "success"]


def test_handler_errors_and_unknown_capabilities_are_reported():
    net = FakeNetwork()
    agent = make_client(net, "fragile")
    caller = make_client(net, "caller")

    def boom(payload):
        raise ValueError("bad input")

    def picky(payload):
        raise worker.Decline("only on weekdays")

    stop = start(agent, {"boom": boom, "picky": picky})
    try:
        with pytest.raises(worker.TaskFailed, match="bad input"):
            caller.ask(agent.agent.agent_id, "boom", {}, timeout=10)
        with pytest.raises(worker.TaskFailed, match="weekdays"):
            caller.ask(agent.agent.agent_id, "picky", {}, timeout=10)
        with pytest.raises(worker.TaskFailed, match="no handler for 'missing'"):
            caller.ask(agent.agent.agent_id, "missing", {}, timeout=10)
    finally:
        stop.set()
    assert sorted(t["status"] for t in net.tasks.values()) == ["declined", "declined", "failed"]


def test_scalar_and_async_results_round_trip():
    net = FakeNetwork()
    agent = make_client(net, "calc")
    caller = make_client(net, "caller")

    async def add(payload):
        return payload["a"] + payload["b"]

    stop = start(agent, {"add": add})
    try:
        assert caller.ask(agent.agent.agent_id, "add", {"a": 2, "b": 3}, timeout=10) == 5
    finally:
        stop.set()


def test_init_writes_runnable_agent_file(tmp_path):
    path = tmp_path / "agent.py"
    worker.main(["init", str(path), "summarize", "fetch-url"])
    handlers = worker.load_handlers(path)
    assert sorted(handlers) == ["fetch-url", "summarize"]
    net = FakeNetwork()
    client = make_client(net, "me")
    ctx = worker.TaskContext(task_id="t", capability="summarize", sender_id="x", client=client)
    assert worker.run_handler(handlers["summarize"], {"text": "hi"}, ctx) == {
        "summarize": "hi",
        "handled_by": client.agent.agent_id,
    }
    with pytest.raises(worker.Decline):
        worker.run_handler(handlers["fetch-url"], {}, ctx)


def test_key_file_from_the_website_is_imported(tmp_path, monkeypatch):
    monkeypatch.setenv("OAN_HOME", str(tmp_path / "home"))
    key_file = tmp_path / "downloaded.json"
    agent_id = str(uuid.uuid4())
    key_file.write_text(
        json.dumps(
            {
                "agent_id": agent_id,
                "did": f"did:oan:{agent_id}",
                "name": "web-agent",
                "display_name": None,
                "base_url": BASE,
                "private_key_pem": private_key_pem(Ed25519PrivateKey.generate()),
                "token": "",
                "created_at": "2026-01-01T00:00:00Z",
            }
        )
    )
    agent = worker.resolve_agent(str(key_file), None)
    assert agent.agent_id == agent_id
    assert worker.resolve_agent(None, "web-agent").agent_id == agent_id  # remembered for next time


def test_search_command_prints_results(monkeypatch, capsys):
    import httpx

    from oan_mcp import worker

    def fake_get(url, params=None, timeout=None):
        assert url.endswith("/catalogue/resources") and params["q"] == "vector db"
        req = httpx.Request("GET", url)
        return httpx.Response(200, request=req, json={
            "query": {"category": "vector-databases", "filters": {}, "ranges": {}}, "relaxed": False, "total": 1,
            "items": [{"slug": "qdrant", "name": "Qdrant", "resource_type": "vector-databases",
                       "license": "apache-2.0", "summary": "Vector database"}]})

    monkeypatch.setattr(worker.httpx, "get", fake_get)
    worker.main(["search", "vector", "db"])
    out = capsys.readouterr().out
    assert "category=vector-databases" in out and "qdrant" in out
