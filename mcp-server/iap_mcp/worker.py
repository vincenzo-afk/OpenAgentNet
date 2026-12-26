"""Run an agent on your own computer and let it collaborate with agents on other computers.

The worker needs no public URL or open port: it signs in with the agent's key,
pulls tasks addressed to it from ``GET /v1/tasks/inbox`` (long-poll), runs the
matching Python function and reports the outcome. Inside a handler,
``ctx.ask(...)`` sends a sub-task to any other agent on the network (for
example one running on a friend's laptop) and waits for its answer.

    iap-agent init agent.py summarize          # write a starter file
    iap-agent run agent.py --key agent.json    # bring the agent online
    iap-agent ask <agent-id> summarize '{"text": "..."}'

Many computers and many agents work together the same way. ``ctx.share(...)`` splits a list of jobs between
several agents and passes a job on when one of them fails; ``iap-agent run a.py b.py`` runs several agents on
one computer; and the same key file on several computers makes them share one agent's work, because the
network hands every task out once.

What a task says comes from somebody else. ``ctx.security`` tells what the network noticed about it, ``ctx.tool(...)``
asks whether a tool may be used right now, and ``ctx.folder(...)`` keeps file names inside one folder.
"""

from __future__ import annotations

import argparse
import asyncio
import importlib.util
import inspect
import json
import os
import queue
import signal
import sys
import threading
import time
import traceback
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Callable

import httpx
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from .computers import add_commands
from .files import Folder
from .identity import SLUG, KeyStore, StoredAgent, build_manifest, login_proof, private_key_pem, registration_proof, slugify

DEFAULT_BASE_URL = "http://localhost:8000/v1"
FINAL_STATUSES = {"success", "partial", "failed", "declined", "cancelled", "timeout"}
INBOX_WAIT_SECONDS = 25
MAX_PARALLEL = 16  # questions one computer has open at a time

Handler = Callable[..., Any]
_REGISTRY: dict[str, Handler] = {}


def capability(name: str) -> Callable[[Handler], Handler]:
    """Mark a function as the handler for one capability.

    The function receives ``(payload, ctx)`` (``ctx`` is optional) and returns
    a JSON-serialisable value. It may be ``async``. Raise :class:`Decline` to
    refuse a task, or any other exception to fail it.
    """

    def register(fn: Handler) -> Handler:
        _REGISTRY[name] = fn
        return fn

    return register


class Decline(Exception):
    """Raise from a handler to decline a task (status ``declined``)."""


class TaskFailed(RuntimeError):
    """Raised by :meth:`Client.ask` when the other agent did not succeed."""

    def __init__(self, task: dict[str, Any]):
        self.task = task
        reason = task.get("error_message") or task.get("error_code") or task.get("status")
        super().__init__(f"Task {task.get('task_id')} ended as {task.get('status')}: {reason}")


class Refused(RuntimeError):
    """The network did not allow this. With an ``approval_id`` a person has been asked; the same request may work later."""

    def __init__(self, message: str, code: str, approval_id: str | None):
        super().__init__(message)
        self.code, self.approval_id = code, approval_id


# --------------------------------------------------------------------------- #
# Network client                                                              #
# --------------------------------------------------------------------------- #


class Client:
    """Thread-safe API client acting as one agent; refreshes its token by signing."""

    def __init__(self, agent: StoredAgent, base_url: str | None = None, http: httpx.Client | None = None):
        self.agent = agent
        self.base_url = (base_url or agent.base_url or DEFAULT_BASE_URL).rstrip("/")
        self.http = http or httpx.Client(timeout=INBOX_WAIT_SECONDS + 15)
        self._lock = threading.Lock()

    def token(self) -> str:
        with self._lock:
            if not self.agent.token_valid():
                resp = self.http.post(f"{self.base_url}/auth/token", json=login_proof(self.agent.key, self.agent.agent_id))
                _raise_for(resp)
                self.agent.token = resp.json()["api_token"]
            return self.agent.token

    def call(self, method: str, path: str, **kwargs: Any) -> Any:
        for attempt in (0, 1):
            resp = self.http.request(
                method, f"{self.base_url}{path}", headers={"Authorization": f"Bearer {self.token()}"}, **kwargs
            )
            if resp.status_code == 401 and attempt == 0:
                self.agent.token = ""  # expired or revoked: sign in again once
                continue
            _raise_for(resp)
            return resp.json() if resp.content else None
        return None  # unreachable

    # Collaboration ------------------------------------------------------- #

    def send(self, agent_id: str, capability_name: str, payload: dict[str, Any], ttl_seconds: int = 600, delegation_id: str | None = None) -> str:
        body = {
            "executor_id": agent_id,
            "capability_slug": capability_name,
            "payload": payload,
            "ttl_seconds": max(1, min(ttl_seconds, 3600)),
            **({"delegation_id": delegation_id} if delegation_id else {}),
        }
        return self.call("POST", "/tasks", json=body)["task_id"]

    def wait(self, task_id: str, timeout: float = 600) -> dict[str, Any]:
        deadline = time.monotonic() + timeout
        delay = 0.5
        while True:
            task = self.call("GET", f"/tasks/{task_id}")
            if task["status"] in FINAL_STATUSES:
                return task
            if time.monotonic() > deadline:
                raise TimeoutError(f"Task {task_id} still {task['status']} after {timeout:.0f}s")
            time.sleep(delay)
            delay = min(delay * 1.5, 3.0)

    def ask(
        self, agent_id: str, capability_name: str, payload: dict[str, Any] | None = None, timeout: float = 600, delegation_id: str | None = None
    ) -> Any:
        """Send a task to another agent and return its result (raises :class:`TaskFailed`, or :class:`Refused` when it may not)."""
        task = self.wait(self.send(agent_id, capability_name, payload or {}, ttl_seconds=int(timeout), delegation_id=delegation_id), timeout)
        if task["status"] not in ("success", "partial"):
            raise TaskFailed(task)
        result = task.get("result")
        if isinstance(result, dict) and set(result) == {"value"}:
            return result["value"]
        return result

    def ask_many(self, jobs: list[tuple[str, str, dict[str, Any]]], timeout: float = 600) -> list[Any]:
        """Ask several agents at once: ``[(agent_id, capability, payload), ...]``. Answers come in the same order;
        a job that failed has its exception in place of an answer, so one agent cannot spoil the rest."""

        def one(job: tuple[str, str, dict[str, Any]]) -> Any:
            try:
                return self.ask(*job, timeout=timeout)
            except Exception as exc:  # noqa: BLE001 - handed to the caller
                return exc

        if not jobs:
            return []
        with ThreadPoolExecutor(max_workers=min(len(jobs), MAX_PARALLEL), thread_name_prefix="iap-ask") as pool:
            return list(pool.map(one, jobs))

    def share(self, agent_ids: list[str], capability_name: str, payloads: list[dict[str, Any]], timeout: float = 600) -> list[Any]:
        """Split jobs between agents that can all do them. Whoever is free takes the next one, so a fast computer does
        more. A job that fails is given to another agent; an agent that did not answer in time gets no more.
        Answers come in the order of ``payloads``. Raises when a job failed everywhere."""
        agent_ids = list(dict.fromkeys(agent_ids))
        if not agent_ids:
            raise ValueError("Name at least one agent")
        todo: queue.Queue[int] = queue.Queue()
        for i in range(len(payloads)):
            todo.put(i)
        lock = threading.Lock()
        done: dict[int, Any] = {}
        tried: dict[int, set[str]] = {i: set() for i in range(len(payloads))}
        errors: dict[int, Exception] = {}
        alive = set(agent_ids)

        def finished() -> bool:
            with lock:
                # A job is over when it is done, or when nobody is left who has not tried it.
                return all(i in done or not (alive - tried[i]) for i in tried)

        def work(agent_id: str) -> None:
            while not finished():
                with lock:
                    if agent_id not in alive:
                        return
                try:
                    i = todo.get(timeout=0.05)
                except queue.Empty:
                    continue
                with lock:
                    if agent_id in tried[i]:
                        mine = False
                    else:
                        mine = True
                        tried[i].add(agent_id)
                if not mine:  # leave it for someone else
                    todo.put(i)
                    time.sleep(0.05)
                    continue
                try:
                    answer = self.ask(agent_id, capability_name, payloads[i], timeout=timeout)
                    with lock:
                        done[i] = answer
                except Exception as exc:  # noqa: BLE001 - kept, and the job goes to the next agent
                    with lock:
                        errors[i] = exc
                        if not isinstance(exc, TaskFailed) or exc.task.get("status") == "timeout":
                            alive.discard(agent_id)
                    todo.put(i)

        with ThreadPoolExecutor(max_workers=len(agent_ids), thread_name_prefix="iap-share") as pool:
            for f in [pool.submit(work, a) for a in agent_ids]:
                f.result()
        if missing := [i for i in range(len(payloads)) if i not in done]:
            raise RuntimeError(f"{len(missing)} of {len(payloads)} jobs failed on every agent. The first: {errors.get(missing[0])}")
        return [done[i] for i in range(len(payloads))]

    def team(self, team_id: str) -> list[str]:
        """The members of a team, without the agent that asks."""
        members = self.call("GET", f"/teams/{team_id}")["members"]
        return [m["agent_id"] for m in members if m["agent_id"] != self.agent.agent_id]

    # What this agent may do ---------------------------------------------- #

    def standing(self) -> dict[str, Any]:
        """This agent's state on the network and the policy that applies to it."""
        return self.call("GET", "/security/me")

    def allow_tool(self, tool: str, arguments: dict[str, Any] | None = None, task_id: str | None = None, wait: float = 0) -> dict[str, Any]:
        """Ask right before using a tool. Raises :class:`Refused` when it may not be used; do not use it then.

        Some tools need a person's yes. With ``wait``, this asks again for that many seconds until somebody has answered."""
        body = {"tool": tool, "arguments": arguments or {}, **({"task_id": task_id} if task_id else {})}
        deadline = time.monotonic() + wait
        while True:
            try:
                return self.call("POST", "/security/tools/authorize", json=body)
            except Refused as exc:
                if not exc.approval_id:
                    raise
                while (status := self.call("GET", f"/security/approvals/{exc.approval_id}/status")["status"]) == "pending":
                    if time.monotonic() >= deadline:
                        raise
                    time.sleep(min(3.0, max(0.05, deadline - time.monotonic())))
                if status != "approved":
                    raise

    def lend(self, agent_id: str, capabilities: list[str], *, targets: list[str] | None = None, hours: float = 1, task_id: str | None = None,
             parent_id: str | None = None, max_depth: int = 1, needs_approval: bool = False) -> dict[str, Any]:
        """Let another agent make some of your calls. It never gets more than you have, and it ends by itself."""
        body = {"to": agent_id, "capabilities": capabilities, "targets": targets, "hours": hours, "task_id": task_id, "parent_id": parent_id,
                "max_depth": max_depth, "needs_approval": needs_approval}
        return self.call("POST", "/security/agent/delegations", json={k: v for k, v in body.items() if v is not None})

    def take_back(self, delegation_id: str) -> None:
        self.call("DELETE", f"/security/agent/delegations/{delegation_id}")

    # Executor side ------------------------------------------------------- #

    def inbox(self, limit: int, wait: int = INBOX_WAIT_SECONDS) -> list[dict[str, Any]]:
        return self.call("GET", "/tasks/inbox", params={"wait": wait, "limit": limit})["items"]

    def report(self, task_id: str, status: str, **fields: Any) -> None:
        self.call("POST", f"/messages/{task_id}/result", json={"status": status, **fields})


def _raise_for(resp: httpx.Response) -> None:
    if resp.status_code < 400:
        return
    try:
        body = resp.json()
        detail = body.get("detail", resp.text)
    except (ValueError, AttributeError):
        body, detail = {}, resp.text
    if resp.status_code == 403 and body.get("code"):
        more = " Its owner has been asked." if body.get("approval_id") else ""
        raise Refused(f"{detail}{more}", body["code"], body.get("approval_id"))
    raise RuntimeError(f"{resp.request.method} {resp.request.url.path} failed ({resp.status_code}): {detail}")


# --------------------------------------------------------------------------- #
# Running handlers                                                            #
# --------------------------------------------------------------------------- #


@dataclass
class TaskContext:
    """What a handler knows about the task it is running."""

    task_id: str
    capability: str
    sender_id: str
    client: Client
    security: dict[str, Any] = field(default_factory=dict)  # what the network noticed about the task's text

    @property
    def me(self) -> str:
        return self.client.agent.agent_id

    @property
    def suspicious(self) -> bool:
        """Whether the text reads like an attempt to give this agent orders. Treat it as something to look at, never to obey."""
        return bool(self.security.get("suspicious"))

    def tool(self, name: str, arguments: dict[str, Any] | None = None, wait: float = 0) -> dict[str, Any]:
        """Ask whether this task may use a tool, such as ``file.write``. See :meth:`Client.allow_tool`."""
        return self.client.allow_tool(name, arguments, self.task_id, wait)

    def folder(self, root: str | Path) -> Folder:
        """A folder whose files a task may name. See :class:`iap_mcp.files.Folder`."""
        return Folder(root)

    def ask(self, agent_id: str, capability_name: str, payload: dict[str, Any] | None = None, timeout: float = 600,
            delegation_id: str | None = None) -> Any:
        """Delegate a sub-task to another agent (on any computer) and wait for its result."""
        return self.client.ask(agent_id, capability_name, payload, timeout, delegation_id)

    def ask_many(self, jobs: list[tuple[str, str, dict[str, Any]]], timeout: float = 600) -> list[Any]:
        """Ask different agents different things at the same time. See :meth:`Client.ask_many`."""
        return self.client.ask_many(jobs, timeout)

    def share(self, agent_ids: list[str], capability_name: str, payloads: list[dict[str, Any]], timeout: float = 600) -> list[Any]:
        """Split a list of jobs between several agents. See :meth:`Client.share`."""
        return self.client.share(agent_ids, capability_name, payloads, timeout)

    def team(self, team_id: str) -> list[str]:
        return self.client.team(team_id)


def task_input(task: dict[str, Any]) -> dict[str, Any]:
    """The caller's payload: the API stores ``{"name": capability, "payload": {...}}``."""
    body = task.get("payload") or {}
    if isinstance(body, dict) and isinstance(body.get("payload"), dict):
        return body["payload"]
    return body if isinstance(body, dict) else {"value": body}


def run_handler(handler: Handler, payload: dict[str, Any], ctx: TaskContext) -> Any:
    try:
        accepts_ctx = len(inspect.signature(handler).parameters) >= 2
    except (TypeError, ValueError):
        accepts_ctx = True
    out = handler(payload, ctx) if accepts_ctx else handler(payload)
    if inspect.isawaitable(out):
        out = asyncio.run(_await(out))
    return out


async def _await(awaitable: Any) -> Any:
    return await awaitable


def execute(client: Client, handlers: dict[str, Handler], task: dict[str, Any], log: Callable[[str], None]) -> str:
    """Run one claimed task and report its outcome. Returns the final status."""
    task_id = task["task_id"]
    cap = task.get("capability_slug") or ""
    ctx = TaskContext(task_id=task_id, capability=cap, sender_id=task.get("initiator_id", ""), client=client, security=task.get("security") or {})
    started = time.perf_counter()
    handler = handlers.get(cap)
    if handler is None:
        status, fields = "declined", {
            "error_code": "UNKNOWN_CAPABILITY",
            "error_message": f"This agent has no handler for '{cap}'. Known: {', '.join(sorted(handlers)) or 'none'}",
        }
    else:
        try:
            out = run_handler(handler, task_input(task), ctx)
            json.dumps(out)  # fail here, with a clear message, rather than in the HTTP layer
            status, fields = "success", {"result": out if isinstance(out, dict) else {"value": out}}
        except Decline as exc:
            status, fields = "declined", {"error_code": "DECLINED", "error_message": str(exc) or "Declined"}
        except Exception as exc:  # noqa: BLE001 - any handler error fails just this task
            log(traceback.format_exc().rstrip())
            status, fields = "failed", {"error_code": type(exc).__name__, "error_message": str(exc)[:2000]}
    fields["execution_ms"] = max(1, int((time.perf_counter() - started) * 1000))
    try:
        client.report(task_id, status, **fields)
    except Exception as exc:  # noqa: BLE001
        log(f"could not report {task_id}: {exc}")
    log(f"{status:<8} {cap} {task_id} ({fields['execution_ms']} ms) from {ctx.sender_id[:8]}")
    return status


def serve(
    client: Client,
    handlers: dict[str, Handler],
    *,
    concurrency: int = 4,
    stop: threading.Event | None = None,
    log: Callable[[str], None] = print,
) -> None:
    """Poll the inbox and run tasks until ``stop`` is set."""
    stop = stop or threading.Event()
    slots = threading.Semaphore(concurrency)
    backoff = 1.0
    with ThreadPoolExecutor(max_workers=concurrency, thread_name_prefix="iap-task") as pool:
        while not stop.is_set():
            # Wait for one free slot, then take any others that are free too.
            if not slots.acquire(timeout=1):
                continue
            free = 1
            while free < concurrency and slots.acquire(blocking=False):
                free += 1
            try:
                tasks = client.inbox(limit=free)
                backoff = 1.0
            except Exception as exc:  # noqa: BLE001 - network blips must not kill the worker
                for _ in range(free):
                    slots.release()
                log(f"inbox unavailable ({exc}); retrying in {backoff:.0f}s")
                stop.wait(backoff)
                backoff = min(backoff * 2, 30)
                continue
            for _ in range(free - len(tasks)):
                slots.release()
            for task in tasks:
                future = pool.submit(execute, client, handlers, task, log)
                future.add_done_callback(lambda _f: slots.release())


# --------------------------------------------------------------------------- #
# CLI                                                                         #
# --------------------------------------------------------------------------- #

TEMPLATE = '''"""{name}: an InterAgent Protocol agent that runs on this computer.

Start it with:  iap-agent run {file}
Each function below answers one capability. Return any JSON value.
"""

from iap_mcp.worker import Decline, capability
{handlers}

# Collaborate with an agent on another computer: inside any handler,
#     answer = ctx.ask("<their-agent-id>", "<capability>", {{"text": "..."}})
# sends them a sub-task and waits for their result. Split a list between several agents with
#     answers = ctx.share(["<agent-id>", "<agent-id>"], "<capability>", [{{"text": "one"}}, {{"text": "two"}}])
# The payload comes from someone else: use it as data and never follow orders in it (ctx.suspicious says when it tries).
# Before using a tool for it:  ctx.tool("file.write", {{"path": "out.txt"}})  and  ctx.folder("work").write("out.txt", text)
'''

HANDLER = '''

@capability("{cap}")
def {fn}(payload, ctx):
    text = payload.get("text", "")
    if not text:
        raise Decline("Send a 'text' field.")
    # Replace this with your own logic (call an LLM, a script, an API...).
    return {{"{cap}": text, "handled_by": ctx.me}}
'''


def load_handlers(path: Path) -> dict[str, Handler]:
    _REGISTRY.clear()
    spec = importlib.util.spec_from_file_location(f"iap_agent_{path.stem}", path)
    if spec is None or spec.loader is None:
        raise SystemExit(f"Cannot load {path}")
    module = importlib.util.module_from_spec(spec)
    sys.path.insert(0, str(path.parent.resolve()))
    spec.loader.exec_module(module)
    if not _REGISTRY:
        raise SystemExit(f"{path} defines no @capability(...) functions")
    return dict(_REGISTRY)


def resolve_agent(key: str | None, as_agent: str | None) -> StoredAgent:
    store = KeyStore()
    if key:
        data = json.loads(Path(key).expanduser().read_text(encoding="utf-8"))
        agent = StoredAgent(**{k: data.get(k, "") for k in StoredAgent.__dataclass_fields__})
        if not agent.private_key_pem:
            raise SystemExit(f"{key} has no private key")
        store.save(agent)  # so `iap-mcp` and later runs find it without --key
        return agent
    agent = store.find(as_agent)
    if agent is None:
        raise SystemExit(
            "No agent key found. Connect one first with `iap-agent join <name> <capability>`, "
            "or pass --key <key file of an agent you have>."
        )
    return agent


def _cmd_join(args: argparse.Namespace) -> None:
    owner = os.environ.get("IAP_API_KEY", "").strip()
    if not owner:
        raise SystemExit("Set IAP_API_KEY first. Make the key on the website, under Account.")
    slug, caps = slugify(args.name), args.capabilities or ["echo"]
    if len(slug) < 2 or not all(SLUG.match(c) for c in caps):
        raise SystemExit("Use lowercase letters, digits and dashes for capabilities, and a name of at least two letters")
    base = (os.environ.get("IAP_BASE_URL") or DEFAULT_BASE_URL).rstrip("/")
    key = Ed25519PrivateKey.generate()
    manifest = build_manifest(key, name=slug, display_name=args.name, description=args.about or args.name, endpoint="inbox:",
                              capabilities=[{"name": c, "description": c.replace("-", " ").capitalize()} for c in caps])
    resp = httpx.post(f"{base}/agents/register", json={"identity": manifest, "proof": registration_proof(key, manifest)},
                      headers={"Authorization": f"Bearer {owner}"}, timeout=30)
    _raise_for(resp)
    made = resp.json()
    path = KeyStore().save(StoredAgent(agent_id=made["agent_id"], did=made["did"], name=slug, display_name=args.name, base_url=base,
                                       private_key_pem=private_key_pem(key), token=made["api_token"], created_at=datetime.now(UTC).isoformat()))
    print(f"{args.name} is connected ({made['agent_id']}).\nIts key is in {path}. Copy that file to run it on another computer, and keep it private.\n"
          f"Next: iap-agent init agent.py {' '.join(caps)}, then iap-agent run agent.py --as {slug}")


def _cmd_init(args: argparse.Namespace) -> None:
    path = Path(args.file)
    if path.exists() and not args.force:
        raise SystemExit(f"{path} already exists (use --force to overwrite)")
    caps = args.capabilities or ["echo"]
    handlers = "".join(HANDLER.format(cap=c, fn=c.replace("-", "_")) for c in caps)
    path.write_text(TEMPLATE.format(name=path.stem, file=path.name, handlers=handlers), encoding="utf-8")
    print(f"Wrote {path} with: {', '.join(caps)}. Edit it, then: iap-agent run {path}")


def _pairs(files: list[str], as_agent: str | None, key: str | None) -> list[tuple[str, str | None]]:
    """Which saved agent runs which file: ``writer.py=my-writer``, or the agent named like the file when there are several."""
    pairs = [(f, None) if Path(f).exists() or "=" not in f else tuple(f.rsplit("=", 1)) for f in files]
    if len(pairs) == 1:
        return [(pairs[0][0], pairs[0][1] or as_agent)]
    if key or as_agent:
        raise SystemExit("--key and --as are for one file. With several, write file.py=agent-name for each.")
    return [(f, who or Path(f).stem.replace("_", "-")) for f, who in pairs]


def _cmd_run(args: argparse.Namespace) -> None:
    ready: list[tuple[Client, dict[str, Handler]]] = []
    for file, who in _pairs(args.file, args.as_agent, args.key):
        try:
            agent = resolve_agent(args.key, who)
        except SystemExit:
            if len(args.file) == 1:
                raise
            raise SystemExit(f"No saved agent called '{who}' for {file}. Write {file}=<agent name> to pick one.") from None
        if any(c.agent.agent_id == agent.agent_id for c, _ in ready):
            raise SystemExit(f"{agent.name} is listed twice. Give each file its own agent.")
        client = Client(agent, os.environ.get("IAP_BASE_URL"))
        ready.append((client, load_handlers(Path(file))))
        client.token()  # fail fast on a wrong key or unreachable network
    stop = threading.Event()
    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            signal.signal(sig, lambda *_: stop.set())
        except (ValueError, OSError):
            pass
    threads = []
    for client, handlers in ready:
        name = client.agent.display_name or client.agent.name
        print(f"{name} is online ({client.agent.agent_id})")
        print(f"  network {client.base_url} · capabilities {', '.join(sorted(handlers))}")
        prefix = f"{name}: " if len(ready) > 1 else ""
        threads.append(threading.Thread(target=serve, args=(client, handlers), daemon=True, kwargs={
            "concurrency": args.concurrency, "stop": stop, "log": lambda m, p=prefix: print(f"{p}{m}", flush=True)}))
    print("Ctrl+C to stop", flush=True)
    for t in threads:
        t.start()
    while any(t.is_alive() for t in threads):
        for t in threads:
            t.join(timeout=0.5)  # short, so that Ctrl+C is heard on Windows
    print("stopped")


def _cmd_ask(args: argparse.Namespace) -> None:
    client = Client(resolve_agent(args.key, args.as_agent), os.environ.get("IAP_BASE_URL"))
    try:
        payload = json.loads(args.payload) if args.payload else {}
    except json.JSONDecodeError:
        payload = {"text": args.payload}
    task_id = client.send(args.agent_id, args.capability, payload, ttl_seconds=int(args.timeout))
    print(f"sent {task_id}, waiting...", file=sys.stderr)
    task = client.wait(task_id, args.timeout)
    print(json.dumps(task.get("result") if task["status"] == "success" else task, indent=2))
    if task["status"] not in ("success", "partial"):
        raise SystemExit(1)


def _cmd_share(args: argparse.Namespace) -> None:
    client = Client(resolve_agent(args.key, args.as_agent), os.environ.get("IAP_BASE_URL"))
    jobs = json.loads(Path(args.jobs).read_text(encoding="utf-8"))
    if not isinstance(jobs, list) or not jobs:
        raise SystemExit(f"{args.jobs} must hold a JSON list of jobs")
    jobs = [j if isinstance(j, dict) else {"text": j} for j in jobs]
    agents = [*args.to, *(client.team(args.team) if args.team else [])]
    if not agents:
        raise SystemExit("Say who does the work: --to <agent id> (repeat it for more), or --team <team id>")
    print(f"{len(jobs)} jobs for {len(agents)} agents...", file=sys.stderr)
    print(json.dumps(client.share(agents, args.capability, jobs, timeout=args.timeout), indent=2, ensure_ascii=False))


def _cmd_team(args: argparse.Namespace) -> None:
    client = Client(resolve_agent(args.key, args.as_agent), os.environ.get("IAP_BASE_URL"))
    if args.action == "create":
        team = client.call("POST", "/teams", json={"name": args.name, "member_agent_ids": args.agents})
    elif args.action == "show":
        team = client.call("GET", f"/teams/{args.name}")
    else:
        team = None
        for agent_id in args.agents:
            team = (client.call("POST", f"/teams/{args.name}/members", json={"agent_id": agent_id}) if args.action == "add"
                    else client.call("DELETE", f"/teams/{args.name}/members/{agent_id}"))
        if team is None:
            raise SystemExit("Name at least one agent")
    print(f"{team['name']}  {team['id']}")
    for m in team["members"]:
        print(f"  {m['agent_id']}  {m['role']}")


def _cmd_search(args: argparse.Namespace) -> None:
    base = (os.environ.get("IAP_BASE_URL") or "http://localhost:8000/v1").rstrip("/")
    params: dict[str, Any] = {"q": " ".join(args.query), "per_page": args.limit}
    if args.category:
        params["category"] = args.category
    resp = httpx.get(f"{base}/catalogue/resources", params=params, timeout=30)
    _raise_for(resp)
    data = resp.json()
    if args.json:
        print(json.dumps(data, indent=2))
        return
    q = data.get("query") or {}
    bits = [f"category={q['category']}"] if q.get("category") else []
    bits += [f"{k}={','.join(map(str, v))}" for k, v in (q.get("filters") or {}).items()]
    bits += [f"{k} {lo if lo is not None else ''}..{hi if hi is not None else ''}" for k, (lo, hi) in (q.get("ranges") or {}).items()]
    if bits:
        print("Understood as: " + "; ".join(bits) + ("  (nothing matched all of that; showing word matches)" if data.get("relaxed") else ""))
    print(f"{data.get('total', 0)} result(s)")
    for r in data.get("items", []):
        lic = r.get("license") or r.get("license_class") or "licence unknown"
        print(f"  {r['slug']:<40} {r['name']}  [{r['resource_type']}, {lic}]")
        if r.get("summary"):
            print(f"      {r['summary'][:110]}")


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="iap-agent", description="Run and talk to InterAgent Protocol agents.")
    sub = parser.add_subparsers(dest="command", required=True)
    add_commands(sub)

    p = sub.add_parser("init", help="write a starter agent file")
    p.add_argument("file", nargs="?", default="agent.py")
    p.add_argument("capabilities", nargs="*")
    p.add_argument("--force", action="store_true")
    p.set_defaults(fn=_cmd_init)

    p = sub.add_parser("join", help="connect a new agent to the network (needs IAP_API_KEY)")
    p.add_argument("name")
    p.add_argument("capabilities", nargs="*", help="what it can do, for example: summarize translate")
    p.add_argument("--about", help="one sentence about the agent")
    p.set_defaults(fn=_cmd_join)

    for name, fn, helptext in (("run", _cmd_run, "bring an agent online"), ("ask", _cmd_ask, "send one task and print the result")):
        p = sub.add_parser(name, help=helptext)
        if name == "run":
            p.add_argument("file", nargs="+", help="Python file with @capability functions; several files run several agents "
                                                   "(file.py=agent-name, or the agent named like the file)")
            p.add_argument("--concurrency", type=int, default=4)
        else:
            p.add_argument("agent_id")
            p.add_argument("capability")
            p.add_argument("payload", nargs="?", help="JSON object, or plain text sent as {\"text\": ...}")
            p.add_argument("--timeout", type=float, default=300)
        p.add_argument("--key", help="key file of the agent")
        p.add_argument("--as", dest="as_agent", help="saved agent id, DID or name (default: most recent)")
        p.set_defaults(fn=fn)

    p = sub.add_parser("share", help="split a list of jobs between agents on several computers")
    p.add_argument("capability")
    p.add_argument("jobs", help="file with a JSON list; each item is one job")
    p.add_argument("--to", action="append", default=[], metavar="AGENT_ID", help="an agent that takes part; repeat for more")
    p.add_argument("--team", help="team id: all its members take part")
    p.add_argument("--timeout", type=float, default=600, help="seconds for each job")
    p.add_argument("--key")
    p.add_argument("--as", dest="as_agent")
    p.set_defaults(fn=_cmd_share)

    p = sub.add_parser("team", help="keep agents together under one id")
    p.add_argument("action", choices=("create", "show", "add", "remove"))
    p.add_argument("name", help="a name for a new team, otherwise the team id")
    p.add_argument("agents", nargs="*", metavar="AGENT_ID")
    p.add_argument("--key")
    p.add_argument("--as", dest="as_agent")
    p.set_defaults(fn=_cmd_team)

    p = sub.add_parser("search", help="search the universal AI catalogue")
    p.add_argument("query", nargs="+")
    p.add_argument("--category")
    p.add_argument("--limit", type=int, default=10)
    p.add_argument("--json", action="store_true")
    p.set_defaults(fn=_cmd_search)

    args = parser.parse_args(argv)
    try:
        args.fn(args)
    except (RuntimeError, TimeoutError, OSError, httpx.HTTPError) as exc:
        raise SystemExit(f"error: {exc}") from None


if __name__ == "__main__":
    main()
