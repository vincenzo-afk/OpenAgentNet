"""One command on each of your computers, one click in the browser, and they work together.

    iap-agent connect                 # joins this computer and waits for jobs
    iap-agent computers               # which of your computers are here
    iap-agent tell <computer> "..."   # give one of them a job

``connect`` makes a key that stays on this computer and opens the website. Whoever is signed in there says yes, and the page
hands a pass back to this program on an address only this computer can reach. Only your own computers and those of friends
and meshes you said yes to on the website may send jobs, and before each one the person at this computer is asked. The AI app that is installed here does the work, with the
permissions it has when nobody is there to answer it.
"""

from __future__ import annotations

import hashlib
import os
import platform
import re
import secrets
import shutil
import subprocess
import sys
import threading
import time
import webbrowser
from datetime import UTC, datetime
from html import escape
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Callable
from urllib.parse import parse_qs, urlencode, urlsplit

import httpx
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from .identity import KeyStore, StoredAgent, build_manifest, private_key_pem, public_key_string, registration_proof, slugify

LIVE = "https://interagentprotocol.vercel.app/v1"
CAPABILITIES = [{"name": "hello", "description": "Says which computer this is"}, {"name": "do-task", "description": "Does a job written in plain words"}]
MOST_WORDS, MOST_BACK = 20_000, 60_000
CONTROL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f-\x9f\u202a-\u202e\u2066-\u2069]")  # could hide part of a job in the terminal


def network() -> str:
    return (os.environ.get("IAP_BASE_URL") or LIVE).rstrip("/")


def website(base: str) -> str:
    said = os.environ.get("IAP_HUB_URL", "").rstrip("/").removesuffix("/hub")
    return said or base.removesuffix("/v1").replace("localhost:8000", "localhost:3000")


def this_computer() -> str:
    return re.sub(r"\.(local|lan|home)$", "", platform.node(), flags=re.I)[:40] or "computer"


# Saying yes in the browser ------------------------------------------------------------------------------------------


class _Back(BaseHTTPRequestHandler):
    """Takes the one answer the website sends back."""

    timeout = 10  # browsers open connections ahead of time and say nothing on them

    def do_GET(self) -> None:  # noqa: N802 - the name the library calls
        given = parse_qs(urlsplit(self.path).query)
        good = secrets.compare_digest(given.get("state", [""])[0].encode(), self.server.state.encode())  # type: ignore[attr-defined]
        if good and given.get("pass"):
            self.server.given = given["pass"][0]  # type: ignore[attr-defined]
        text = f"{escape(self.server.computer)} is connected. You can close this page." if good else "This page does not belong to the command that is running."  # type: ignore[attr-defined]
        page = ("<!doctype html><meta charset=utf-8><meta name=referrer content=no-referrer><title>InterAgent Protocol</title><body style='background:#000;color:#fff;"
                f"font:600 1.4rem system-ui;display:grid;place-items:center;height:90vh;text-align:center'>{text}").encode()
        self.send_response(303 if good else 400)
        if good:  # on to the page that shows this computer as soon as it is in
            self.send_header("Location", f"{self.server.site}/mesh?" + urlencode({"connected": self.server.computer}))  # type: ignore[attr-defined]
        for k, v in (("Content-Type", "text/html; charset=utf-8"), ("Content-Length", str(len(page))), ("Cache-Control", "no-store"),
                     ("Content-Security-Policy", "default-src 'none'; style-src 'unsafe-inline'")):
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(page)

    def log_message(self, *_: Any) -> None:
        """The pass is in the address, so nothing is written down."""


def code_of(public_key: str) -> str:
    """Six signs of this computer's key. The page shows the same ones, so you see that it is about this computer."""
    code = hashlib.sha256(public_key.encode()).hexdigest()[:6].upper()
    return f"{code[:3]} {code[3:]}"


def ask_in_browser(site: str, public_key: str, computer: str, *, wait: float = 900, show: Callable[[str], Any] = webbrowser.open, say: Callable[[str], None] = print) -> str:
    server = ThreadingHTTPServer(("127.0.0.1", 0), _Back)
    server.state, server.given, server.computer, server.timeout = secrets.token_urlsafe(24), None, computer, 1  # type: ignore[attr-defined]
    server.site = site  # type: ignore[attr-defined]
    address = f"{site}/pair#" + urlencode({"port": server.server_port, "state": server.state, "key": public_key, "name": computer})  # type: ignore[attr-defined]
    say(f"\nClick Connect on the page that opens in your browser. It shows this code: {code_of(public_key)}\nIf none opens, open this on this computer:\n\n  {address}\n")
    try:
        show(address)
    except Exception:  # noqa: BLE001 - the address is on the screen as well
        pass
    try:
        until = time.monotonic() + wait
        while server.given is None:  # type: ignore[attr-defined]
            if time.monotonic() > until:
                raise SystemExit("Nobody clicked Connect. Run the command again when you are ready.")
            server.handle_request()
        return server.given  # type: ignore[attr-defined]
    finally:
        server.server_close()


def join(base: str, computer: str, **more: Any) -> StoredAgent:
    key, slug = Ed25519PrivateKey.generate(), f"{slugify(computer) or 'computer'}-{secrets.token_hex(3)}"
    allowed = ask_in_browser(website(base), public_key_string(key), computer, **more)
    manifest = build_manifest(key, name=slug, display_name=computer, description=f"{computer}, a computer that does jobs for its owner.", endpoint="inbox:",
                              capabilities=CAPABILITIES, tags=["computer"])
    r = httpx.post(f"{base}/agents/register", json={"identity": manifest, "proof": registration_proof(key, manifest)}, headers={"Authorization": f"Bearer {allowed}"}, timeout=60)
    if r.status_code >= 400:
        raise SystemExit(f"This computer could not join: {_detail(r)}")
    made = r.json()
    agent = StoredAgent(agent_id=made["agent_id"], did=made["did"], name=slug, display_name=computer, base_url=base, private_key_pem=private_key_pem(key), token=made["api_token"],
                        created_at=datetime.now(UTC).isoformat())
    KeyStore().save(agent)
    return agent


def _detail(r: httpx.Response) -> str:
    try:
        return str(r.json().get("detail"))
    except (ValueError, AttributeError):
        return f"the network answered {r.status_code}"


# Doing jobs ---------------------------------------------------------------------------------------------------------


def ai_apps() -> dict[str, list[str]]:
    """The AI apps installed here -> how to start them for one job. The job goes in as text, never as part of a command."""
    found: dict[str, list[str]] = {}
    grok = shutil.which("grok") or next((str(p) for p in (Path.home() / ".grok/bin/grok", Path.home() / ".grok/bin/grok.exe") if p.exists()), None)
    if grok and not grok.lower().endswith((".cmd", ".bat")):  # Windows would read parts of the job as commands
        found["grok"] = [grok, "--single={job}"]
    for name, rest in (("claude", ["-p"]), ("codex", ["exec", "--skip-git-repo-check", "-"]), ("gemini", [])):
        if path := shutil.which(name):
            found[name] = [path, *rest]
    return found


def run_job(command: list[str], job: str, folder: Path, timeout: float = 3000) -> str:
    folder.mkdir(parents=True, exist_ok=True)
    inside = any("{job}" in part for part in command)
    env = {k: v for k, v in os.environ.items() if k not in ("IAP_API_KEY", "OAN_API_KEY")}
    done = subprocess.run([p.replace("{job}", job) for p in command], input=None if inside else job, stdin=subprocess.DEVNULL if inside else None, capture_output=True,  # noqa: S603
                          text=True, encoding="utf-8", errors="replace", cwd=folder, timeout=timeout, env=env)
    if done.returncode:
        raise RuntimeError((done.stderr or done.stdout or "The AI app stopped without saying why").strip()[-1500:])
    return done.stdout.strip()[:MOST_BACK]


def everyone(client: Any) -> list[dict[str, Any]]:
    """The owner's computers, then those of friends, which say whose they are."""
    said = client.call("GET", "/computers")
    return [*said["items"], *said.get("friends", [])]


def called(c: dict[str, Any]) -> str:
    return f"{c['name']} of {c['owner_name']} (@{c['owner']})" if c.get("owner") else c["name"]


class Desk:
    """What this computer does with the jobs it gets."""

    def __init__(self, client: Any, app: str | None, always: bool = False, folder: Path | None = None, read: Callable[[str], str] = input) -> None:
        self.client, self.app, self.always, self.read = client, app, always, read
        self.folder = folder or Path.home() / "InterAgent-Protocol"
        self.asking = threading.Lock()
        self.known: dict[str, dict[str, Any]] = {}

    def look(self) -> list[dict[str, Any]]:
        items = everyone(self.client)
        self.known = {c["agent_id"]: c for c in items}
        return items

    def known_only(self, ctx: Any) -> dict[str, Any]:
        """The network lets only the owner's and friends' computers through. This looks once more, for a friend every time."""
        from .worker import Decline

        if self.known.get(ctx.sender_id, {"owner": "?"}).get("owner"):
            self.look()
        if ctx.sender_id not in self.known:
            raise Decline("This computer works only for its owner, the owner's friends and their mesh.")
        return self.known[ctx.sender_id]

    def hello(self, _payload: dict[str, Any], ctx: Any) -> dict[str, Any]:
        self.known_only(ctx)
        mac = platform.mac_ver()[0]
        return {"computer": this_computer(), "system": f"macOS {mac}" if mac else f"{platform.system()} {platform.release()}", "ai_app": self.app}

    def do_task(self, payload: dict[str, Any], ctx: Any) -> dict[str, Any]:
        from .worker import Decline

        sender, job = self.known_only(ctx), str(payload.get("task") or payload.get("text") or "").strip()
        if not job or len(job) > MOST_WORDS:
            raise Decline(f"Write the job in 'task', in 1 to {MOST_WORDS} characters.")
        if self.app is None:
            raise Decline("No AI app was found on this computer. Install Grok, Claude Code, Codex or Gemini there, then run the command again.")
        with self.asking:
            friend = sender.get("owner")
            print(f"\n{CONTROL.sub('?', called(sender))} asks:\n  " + CONTROL.sub("?", job).replace("\n", "\n  "), flush=True)
            if friend or not self.always:
                if friend:
                    print(f"\nThis is from {CONTROL.sub('?', str(sender.get('owner_name')))}, not from you. {self.app} can use what you can use on this computer, and its answer goes back to them.", flush=True)
                try:
                    said = self.read(f"Let {self.app} do this? {'[y]es' if friend else '[y]es, [a]lways until I stop'}, [n]o: ").strip().lower()
                except EOFError:
                    said = ""
                if said not in (("y", "yes") if friend else ("y", "yes", "a", "always")):
                    raise Decline("The person at that computer did not say yes.")
                self.always = self.always or said.startswith("a")
        print(f"{self.app} is working...", flush=True)
        return {"answer": run_job(ai_apps()[self.app], job, self.folder / "friends" / re.sub(r"[^a-z0-9-]", "", friend) if friend else self.folder), "computer": this_computer(), "ai_app": self.app}


# Commands -----------------------------------------------------------------------------------------------------------


def mine(base: str) -> StoredAgent | None:
    """The saved sign-in of this computer: the newest one ``connect`` made."""
    return next((a for a in KeyStore().all() if a.base_url == base and re.search(r"-[0-9a-f]{6}$", a.name) and a.display_name), None)


def _client(base: str) -> Any:
    from .worker import Client

    agent = mine(base)
    if agent is None:
        raise SystemExit("Connect this computer first: iap-agent connect")
    return Client(agent, base)


def connect(args: Any) -> None:
    from .worker import Client, serve

    base, agent = network(), None
    if not args.new and (agent := mine(base)):
        try:
            Client(agent, base).call("GET", "/computers")
        except RuntimeError as exc:
            if not re.search(r"\((401|404)\)", str(exc)):
                raise
            agent = None  # its owner took it off, so it joins again
    agent = agent or join(base, args.name or this_computer())
    client, apps = Client(agent, base), ai_apps()
    if args.app and args.app not in apps:
        raise SystemExit(f"{args.app} is not installed here. Found: {', '.join(apps) or 'none'}")
    desk = Desk(client, args.app or next(iter(apps), None))
    others = [c for c in desk.look() if not c["this"]]
    own, friends = [c for c in others if not c.get("owner")], [c for c in others if c.get("owner")]
    print(f"\n{agent.display_name} is connected.\n  AI app: {desk.app or 'none found'}\n  Yours: {_list(own)}\n  Others: {_list(friends)}\n  Give jobs: {website(base)}/mesh")
    if args.once:
        return
    print("Waiting for jobs. Leave this window open; Ctrl+C stops it.", flush=True)
    stop, here = threading.Event(), {c["agent_id"] for c in others if c["online"]}

    def watch() -> None:
        while not stop.wait(45):
            try:
                now = {c["agent_id"]: called(c) for c in desk.look() if c["online"] and not c["this"]}
            except Exception:  # noqa: BLE001 - the network may be away for a moment
                continue
            for new in now.keys() - here:
                print(f"{CONTROL.sub('?', now[new])} is here too.", flush=True)
            here.clear()
            here.update(now)

    threading.Thread(target=watch, daemon=True).start()
    try:
        threading.Thread(target=serve, args=(client, {"hello": desk.hello, "do-task": desk.do_task}), kwargs={"concurrency": 2, "stop": stop, "log": lambda m: print(m, flush=True)},
                         daemon=True).start()
        while True:
            time.sleep(0.5)
    except KeyboardInterrupt:
        stop.set()
        print("\nStopped. Run the command again to come back; no click is needed then.", flush=True)
        sys.stdout.flush()
        os._exit(0)  # a question may still be open on the screen


def _list(some: list[dict[str, Any]]) -> str:
    return CONTROL.sub("?", ", ".join(called(c) + ("" if c["online"] else " (away)") for c in some)) or "none yet"


def show(_args: Any) -> None:
    for c in everyone(_client(network())):
        print(f"{'*' if c['online'] else ' '} {CONTROL.sub('?', called(c))}{' (this one)' if c['this'] else ''}  {c['agent_id']}  {', '.join(c['can'])}")


def pick(items: list[dict[str, Any]], name: str) -> dict[str, Any]:
    others = [c for c in items if not c["this"]]
    want = name.lower()
    exact = [c for c in others if want in (c["agent_id"], c["name"].lower())]
    found = [c for c in exact if not c.get("owner")] or exact or [c for c in others if want.lstrip("@") in called(c).lower()]
    online = [c for c in found if c["online"]] or found
    if len(online) != 1:
        raise SystemExit(f"{'Which one' if online else 'No computer like that'}? You have: {', '.join(called(c) + ' ' + c['agent_id'] for c in others) or 'no other computers yet'}")
    return online[0]


def tell(args: Any) -> None:
    client = _client(network())
    to = pick(everyone(client), args.computer)
    if not to["online"]:
        raise SystemExit(f"{to['name']} is away. Run the connect command there.")
    job = " ".join(args.job)
    print(f"Sent to {to['name']}. Waiting for its answer...", file=sys.stderr, flush=True)
    out = client.ask(to["agent_id"], "do-task" if job else "hello", {"task": job} if job else {}, timeout=args.timeout)
    print(out["answer"] if "answer" in out else ", ".join(f"{k}: {v}" for k, v in out.items()))


def add_commands(sub: Any) -> None:
    p = sub.add_parser("connect", help="connect this computer with your others: one click in the browser")
    p.add_argument("--name", help="what to call this computer")
    p.add_argument("--app", choices=("grok", "claude", "codex", "gemini"), help="the AI app that does the jobs here")
    p.add_argument("--new", action="store_true", help="join again, for example for another person")
    p.add_argument("--once", action="store_true", help="join and stop, without waiting for jobs")
    p.set_defaults(fn=connect)
    p = sub.add_parser("computers", help="show your computers and those of your friends")
    p.set_defaults(fn=show)
    p = sub.add_parser("tell", help="give a job to one of your computers, or to a friend's")
    p.add_argument("computer", help="its name, or part of it, or your friend's name")
    p.add_argument("job", nargs="*", help="what to do, in plain words. Without it the computer says hello")
    p.add_argument("--timeout", type=float, default=900)
    p.set_defaults(fn=tell)
