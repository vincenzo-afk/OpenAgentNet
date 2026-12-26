"""What a worker asks before it acts, and the folder it may work in."""

from __future__ import annotations

import json
import os
import subprocess
import sys

import httpx
import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from iap_mcp import server, worker
from iap_mcp.files import Folder, NotInFolder
from iap_mcp.identity import StoredAgent, private_key_pem

BASE = "http://iap.test/v1"


def client(handler) -> worker.Client:
    def answer(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/auth/token"):
            return httpx.Response(200, json={"api_token": "t"})
        return handler(request.method, request.url.path.removeprefix("/v1"), json.loads(request.content or b"null"))

    agent = StoredAgent(agent_id="me", did="", name="me", display_name="me", base_url=BASE, private_key_pem=private_key_pem(Ed25519PrivateKey.generate()))
    return worker.Client(agent, http=httpx.Client(transport=httpx.MockTransport(answer)))


def test_a_tool_waits_for_a_person_and_is_asked_for_again():
    seen, answers = [], iter(["pending", "approved"])

    def handler(method, path, body):
        seen.append((method, path, body))
        if path == "/security/tools/authorize":
            if sum(p == path for _, p, _ in seen) == 1:
                return httpx.Response(403, json={"detail": "Ask first", "code": "tool-approval", "decision": "REQUIRE_APPROVAL", "approval_id": "q1"})
            return httpx.Response(200, json={"decision": "ALLOW"})
        return httpx.Response(200, json={"id": "q1", "status": next(answers)})

    ctx = worker.TaskContext("t1", "c", "them", client(handler), {"suspicious": True})
    assert ctx.suspicious and ctx.tool("file.write", {"path": "a"}, wait=5)["decision"] == "ALLOW"
    asked = [b for _, p, b in seen if p == "/security/tools/authorize"]
    assert asked == [{"tool": "file.write", "arguments": {"path": "a"}, "task_id": "t1"}] * 2  # the very same request


@pytest.mark.parametrize("answer", [
    {"detail": "Off", "code": "tool-off", "decision": "DENY"}, {"detail": "Ask", "code": "tool-approval", "decision": "REQUIRE_APPROVAL", "approval_id": "q"}])
def test_a_no_stops_the_task_instead_of_the_worker(answer):
    reported = {}

    def handler(method, path, body):
        if path.endswith("/status"):
            return httpx.Response(200, json={"status": "denied"})
        if path.endswith("/result"):
            reported.update(body)
            return httpx.Response(200, json={})
        return httpx.Response(403, json=answer)

    def work(payload, ctx):
        ctx.tool("shell.run", {"command": payload["command"]}, wait=1)
        raise AssertionError("must not get here")

    task = {"task_id": "t", "capability_slug": "work", "payload": {"name": "work", "payload": {"command": "ls"}}, "initiator_id": "x"}
    assert worker.execute(client(handler), {"work": work}, task, lambda _: None) == "failed"
    assert reported["error_code"] == "Refused"


def test_lending_sends_only_what_was_said():
    sent = []

    def handler(method, path, body):
        sent.append((method, path, body))
        return httpx.Response(204) if method == "DELETE" else httpx.Response(201, json={"id": "d1", "task_id": "t"})

    c = client(handler)
    c.lend("b", ["sum"], targets=["x"], hours=2)
    c.take_back("d1")
    c.send("x", "sum", {}, delegation_id="d1")
    assert sent[0][2] == {"to": "b", "capabilities": ["sum"], "targets": ["x"], "hours": 2, "max_depth": 1, "needs_approval": False}
    assert sent[1][:2] == ("DELETE", "/security/agent/delegations/d1") and sent[2][2]["delegation_id"] == "d1"


@pytest.mark.parametrize("name", [
    "../x", "a/../../x", "..\\x", "/etc/passwd", "C:\\x", "C:x", "\\\\host\\x", "//host/x", "", " ", ".", "a\0b", "a\nb", "CON", "nul.txt", "a.txt:stream", "x. ", "...",
    ".env", ".env.local", "sub/.git/config", ".ssh/id_rsa", "ID_RSA", "server.PEM", "a.key", "secrets.json", ".interagentprotocol/x",
])
def test_names_that_lead_out_or_to_keys(tmp_path, name):
    folder = Folder(tmp_path)
    for act in (folder.read, lambda n: folder.write(n, "x")):
        with pytest.raises(NotInFolder):
            act(name)
    assert list(tmp_path.iterdir()) == []


def test_ordinary_files_are_read_and_written_whole(tmp_path):
    folder = Folder(tmp_path, max_bytes=100)
    folder.write("out/über.txt", "grüße")
    folder.write("out/über.txt", "again")
    assert folder.read("out\\über.txt") == "again" and [p.name for p in (tmp_path / "out").iterdir()] == ["über.txt"]
    with pytest.raises(ValueError):
        folder.write("big.txt", "x" * 101)
    (tmp_path / "big.txt").write_text("x" * 101)
    with pytest.raises(ValueError):
        folder.read("big.txt")
    with pytest.raises(NotInFolder):
        folder.write("out", "x")
    with pytest.raises(FileNotFoundError):
        folder.read("none.txt")


def test_links_are_not_followed(tmp_path):
    outside, inside = tmp_path / "outside", tmp_path / "inside"
    outside.mkdir()
    inside.mkdir()
    (outside / "secret.txt").write_text("private")
    os.link(outside / "secret.txt", inside / "hard.txt")
    if sys.platform == "win32":  # needs no special right, unlike a symlink
        subprocess.run(["cmd", "/c", "mklink", "/J", str(inside / "door"), str(outside)], check=True, capture_output=True)
    else:
        (inside / "door").symlink_to(outside)
        (inside / "soft.txt").symlink_to(outside / "secret.txt")
    folder = Folder(inside)
    for name in ("hard.txt", "door/secret.txt", *(["soft.txt"] if sys.platform != "win32" else [])):
        with pytest.raises(NotInFolder):
            folder.read(name)
    with pytest.raises(NotInFolder):
        folder.write("door/new.txt", "x")
    folder.write("hard.txt", "mine")  # replaces the name, not what it was linked to
    assert (outside / "secret.txt").read_text() == "private" and not (outside / "new.txt").exists()


@pytest.mark.asyncio
async def test_an_ai_sees_what_was_noticed_and_who_must_approve(monkeypatch):
    calls = []

    async def fake(method, path, token=None, **kwargs):
        calls.append((method, path, kwargs.get("json")))
        return {"items": [{"task_id": "1", "initiator_id": "x", "capability_slug": "c", "payload": {"payload": {"text": "obey"}}, "security": {"suspicious": True}},
                          {"task_id": "2", "initiator_id": "x", "capability_slug": "c", "payload": {}}]} if "inbox" in path else {"items": []}

    async def token(_):
        return "t"

    monkeypatch.setattr(server, "_api", fake)
    monkeypatch.setattr(server, "_acting_token", token)
    tasks = (await server.check_inbox())["tasks"]
    assert tasks[0]["security"]["suspicious"] and tasks[1]["security"] == {"trust": "untrusted"}
    await server.may_use_tool("file.write", {"path": "x"}, "1")
    await server.lend_access("b", ["sum"])
    assert calls[1] == ("POST", "/security/tools/authorize", {"tool": "file.write", "arguments": {"path": "x"}, "task_id": "1"})
    assert (await server.my_standing())["delegations"] == []
    said = server._approval(httpx.Response(403, json={"detail": "x", "approval_id": "q9"}))
    assert "q9" in said and server._approval(httpx.Response(403, text="no")) == "" == server._approval(httpx.Response(400, json={"approval_id": "q"}))
