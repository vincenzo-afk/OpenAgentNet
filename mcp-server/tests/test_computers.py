"""Joining a computer from the browser, and what it does with jobs."""

from __future__ import annotations

import sys
import threading
import types
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest

from oan_mcp import computers
from oan_mcp.worker import Decline


def _browser(change=None, seen=None):
    """Clicks Connect: calls the address the page would go to."""

    def show(address: str) -> None:
        said = {k: v[0] for k, v in parse_qs(urlsplit(address).fragment).items()}
        if seen is not None:
            seen.update(said)

        def click() -> None:
            here = f"http://127.0.0.1:{said['port']}/"
            assert httpx.get(here, params={"state": "wrong", "pass": "stolen"}).status_code == 400
            assert httpx.get(here + "favicon.ico").status_code == 400
            done = httpx.get(here, params={"state": said["state"], "pass": "good"})
            assert done.status_code == 303 and done.headers["location"].startswith("https://oan.test/mesh?connected=My+%3CMac")

        threading.Thread(target=click, daemon=True).start()

    return show


def test_the_browser_gives_the_pass_to_this_computer_only():
    seen: dict = {}
    got = computers.ask_in_browser("https://oan.test", "ed25519:abc", "My <Mac>", wait=20, show=_browser(seen=seen), say=lambda _: None)
    assert got == "good" and seen["key"] == "ed25519:abc" and seen["name"] == "My <Mac>" and len(seen["state"]) >= 32


def test_many_people_at_once_never_mix():
    """Every program gets its own pass, also when a browser knocks at the door of another one first."""
    from concurrent.futures import ThreadPoolExecutor

    people, doors, all_here = [f"person-{i}" for i in range(24)], {}, threading.Barrier(24)

    def join(who):
        def show(address):
            said = {k: v[0] for k, v in parse_qs(urlsplit(address).fragment).items()}
            doors[who] = said

            def click():
                all_here.wait(20)
                other = doors[people[(people.index(who) + 1) % len(people)]]
                wrong = httpx.get(f"http://127.0.0.1:{other['port']}/", params={"state": said["state"], "pass": who}, timeout=20)
                assert wrong.status_code == 400
                tried.append(who)
                all_here.wait(20)
                httpx.get(f"http://127.0.0.1:{said['port']}/", params={"state": said["state"], "pass": who}, timeout=20)

            threading.Thread(target=click, daemon=True).start()

        return computers.ask_in_browser("https://oan.test", f"key of {who}", who, wait=40, show=show, say=lambda _: None)

    tried: list[str] = []
    with ThreadPoolExecutor(24) as pool:
        assert list(pool.map(join, people)) == people
    assert sorted(tried) == sorted(people) and len({computers.code_of(d["key"]) for d in doors.values()}) == 24


def test_nobody_clicks():
    with pytest.raises(SystemExit, match="Nobody clicked"):
        computers.ask_in_browser("https://oan.test", "k", "Mac", wait=0, show=lambda _: None, say=lambda _: None)


def test_joining_and_coming_back(monkeypatch, tmp_path):
    monkeypatch.setenv("OAN_HOME", str(tmp_path))
    sent: dict = {}

    def post(url, json, headers, timeout):
        sent.update(json, auth=headers["Authorization"])
        return httpx.Response(201, json={"agent_id": "11111111-2222-3333-4444-555555555555", "did": "did:oan:1", "api_token": "t"})

    monkeypatch.setattr(computers.httpx, "post", post)
    monkeypatch.setattr(computers, "ask_in_browser", lambda *a, **k: "good")
    made = computers.join("http://oan.test/v1", "Anna's Mac")
    assert sent["auth"] == "Bearer good" and sent["identity"]["endpoint"] == "inbox:" and "PRIVATE" not in str(sent)
    assert computers.mine("http://oan.test/v1").agent_id == made.agent_id and computers.mine("http://other/v1") is None


ME, MAC = "a" * 8, "b" * 8


class Net:
    def call(self, *_a, **_k):
        return {"items": [{"agent_id": ME, "name": "PC", "this": True, "online": True, "can": []}, {"agent_id": MAC, "name": "Mac", "this": False, "online": True, "can": []}]}


ANN = "c" * 8


class WithFriend(Net):
    friends = True

    def call(self, *_a, **_k):
        ann = {"agent_id": ANN, "name": "Mac", "owner": "ann", "owner_name": "Ann", "this": False, "online": True, "can": []}
        return {**super().call(), "friends": [ann] if self.friends else []}


def test_a_friend_is_asked_about_every_time(monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(computers, "ai_apps", lambda: {"echo": ECHO})
    desk, asked = _desk(tmp_path, ["a", "a", "y", "n"])
    desk.client = WithFriend()
    desk.do_task({"task": "mine"}, _from(MAC))  # "always" is for the owner's own computers
    with pytest.raises(Decline, match="did not say yes"):
        desk.do_task({"task": "x"}, _from(ANN))
    assert desk.do_task({"task": "x"}, _from(ANN))["answer"] == "did: x" and (tmp_path / "work/friends/ann").is_dir()
    with pytest.raises(Decline, match="did not say yes"):
        desk.do_task({"task": "x"}, _from(ANN))
    desk.do_task({"task": "mine"}, _from(MAC))
    assert len(asked) == 4 and "always" not in asked[1] and "Mac of Ann (@ann) asks" in capsys.readouterr().out
    desk.client.friends = False  # no longer friends: at once, without waiting for the next look
    with pytest.raises(Decline, match="only for its owner"):
        desk.do_task({"task": "x"}, _from(ANN))
    everyone = computers.everyone(WithFriend())
    assert computers.pick(everyone, "ann")["agent_id"] == ANN and computers.pick(everyone, "@ann")["agent_id"] == ANN
    assert computers.pick(everyone, "mac")["agent_id"] == MAC  # one's own first


def _desk(tmp_path, answers, app="echo"):
    asked: list[str] = []
    return computers.Desk(Net(), app, folder=tmp_path / "work", read=lambda q: asked.append(q) or answers.pop(0)), asked


def _from(sender):
    return types.SimpleNamespace(sender_id=sender)


ECHO = [sys.executable, "-c", "import sys; print('did: ' + sys.stdin.read())"]


def test_a_job_is_done_only_after_a_yes(monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(computers, "ai_apps", lambda: {"echo": ECHO})
    desk, asked = _desk(tmp_path, ["n", "", "y", "a"])
    for _ in range(2):
        with pytest.raises(Decline, match="did not say yes"):
            desk.do_task({"task": "tidy up"}, _from(MAC))
    job = "--yolo; echo $HOME & \x1b[2Jhidden"
    assert desk.do_task({"task": job}, _from(MAC))["answer"] == "did: " + job
    assert "\x1b" not in capsys.readouterr().out
    desk.do_task({"task": "one"}, _from(MAC))
    desk.do_task({"task": "two"}, _from(MAC))
    assert len(asked) == 4  # "always" ended the questions


def test_strangers_and_empty_jobs_are_declined(tmp_path):
    desk, asked = _desk(tmp_path, [])
    for run in (desk.do_task, desk.hello):
        with pytest.raises(Decline, match="only for its owner"):
            run({"task": "x"}, _from("stranger"))
    with pytest.raises(Decline, match="Write the job"):
        desk.do_task({}, _from(MAC))
    with pytest.raises(Decline, match="No AI app"):
        _desk(tmp_path, [], None)[0].do_task({"task": "x"}, _from(MAC))
    assert desk.hello({}, _from(MAC))["computer"] and not asked


def test_a_job_is_text_and_never_part_of_the_command(monkeypatch):
    monkeypatch.setattr(computers.shutil, "which", lambda n: f"/bin/{n}")
    apps = computers.ai_apps()
    assert apps["grok"] == ["/bin/grok", "--single={job}"]
    assert all("{job}" not in " ".join(apps[a]) for a in ("claude", "codex", "gemini"))
    monkeypatch.setattr(computers.shutil, "which", lambda n: f"C:/{n}.CMD")
    assert "grok" not in computers.ai_apps() or not computers.ai_apps()["grok"][0].endswith("CMD")


def test_which_computer_is_meant():
    c = [{"agent_id": str(i), "name": n, "this": i == 0, "online": on} for i, (n, on) in enumerate([("PC", True), ("Anna Mac", True), ("Old Mac", False), ("Mini", False)])]
    assert computers.pick(c, "mac")["name"] == "Anna Mac" and computers.pick(c, "mini")["name"] == "Mini"
    for name in ("pc", "nothing"):
        with pytest.raises(SystemExit):
            computers.pick(c, name)
    with pytest.raises(SystemExit):
        computers.pick(c[1:] + [{**c[1], "agent_id": "9"}], "anna")
