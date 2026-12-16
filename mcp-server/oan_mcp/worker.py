"""Run an agent on your own computer and let it collaborate with agents on other computers.

The worker needs no public URL or open port: it signs in with the agent's key,
pulls tasks addressed to it from ``GET /v1/tasks/inbox`` (long-poll), runs the
matching Python function and reports the outcome. Inside a handler,
``ctx.ask(...)`` sends a sub-task to any other agent on the network (for
example one running on a friend's laptop) and waits for its answer.

    oan-agent init agent.py summarize          # write a starter file
    oan-agent run agent.py --key agent.json    # bring the agent online
    oan-agent ask <agent-id> summarize '{"text": "..."}'
"""

from __future__ import annotations

import argparse
import asyncio
import importlib.util
import inspect
import json
import os
import signal
import sys
import threading
import time
import traceback
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

import httpx

from .identity import KeyStore, StoredAgent, login_proof

DEFAULT_BASE_URL = "http://localhost:8000/v1"
FINAL_STATUSES = {"success", "partial", "failed", "declined", "cancelled", "timeout"}
INBOX_WAIT_SECONDS = 25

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
            return resp.json()
        return None  # unreachable

    # Collaboration ------------------------------------------------------- #

    def send(self, agent_id: str, capability_name: str, payload: dict[str, Any], ttl_seconds: int = 600) -> str:
        body = {
            "executor_id": agent_id,
            "capability_slug": capability_name,
            "payload": payload,
            "ttl_seconds": max(1, min(ttl_seconds, 3600)),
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
        self, agent_id: str, capability_name: str, payload: dict[str, Any] | None = None, timeout: float = 600
    ) -> Any:
        """Send a task to another agent and return its result (raises :class:`TaskFailed`)."""
        task = self.wait(self.send(agent_id, capability_name, payload or {}, ttl_seconds=int(timeout)), timeout)
        if task["status"] not in ("success", "partial"):
            raise TaskFailed(task)
        result = task.get("result")
        if isinstance(result, dict) and set(result) == {"value"}:
            return result["value"]
        return result

    # Executor side ------------------------------------------------------- #

    def inbox(self, limit: int, wait: int = INBOX_WAIT_SECONDS) -> list[dict[str, Any]]:
        return self.call("GET", "/tasks/inbox", params={"wait": wait, "limit": limit})["items"]

    def report(self, task_id: str, status: str, **fields: Any) -> None:
        self.call("POST", f"/messages/{task_id}/result", json={"status": status, **fields})


def _raise_for(resp: httpx.Response) -> None:
    if resp.status_code < 400:
        return
    try:
        detail = resp.json().get("detail", resp.text)
    except ValueError:
        detail = resp.text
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

    @property
    def me(self) -> str:
        return self.client.agent.agent_id

    def ask(self, agent_id: str, capability_name: str, payload: dict[str, Any] | None = None, timeout: float = 600) -> Any:
        """Delegate a sub-task to another agent (on any computer) and wait for its result."""
        return self.client.ask(agent_id, capability_name, payload, timeout)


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
    ctx = TaskContext(task_id=task_id, capability=cap, sender_id=task.get("initiator_id", ""), client=client)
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
    with ThreadPoolExecutor(max_workers=concurrency, thread_name_prefix="oan-task") as pool:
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

TEMPLATE = '''"""{name}: an OpenAgentNet agent that runs on this computer.

Start it with:  oan-agent run {file}
Each function below answers one capability. Return any JSON value.
"""

from oan_mcp.worker import Decline, capability
{handlers}

# Collaborate with an agent on another computer: inside any handler,
#     answer = ctx.ask("<their-agent-id>", "<capability>", {{"text": "..."}})
# sends them a sub-task and waits for their result.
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
    spec = importlib.util.spec_from_file_location(f"oan_agent_{path.stem}", path)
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
        store.save(agent)  # so `oan-mcp` and later runs find it without --key
        return agent
    agent = store.find(as_agent)
    if agent is None:
        raise SystemExit(
            "No agent key found. Pass --key <downloaded key file>, or publish one first "
            "(website /share, or the publish_agent MCP tool)."
        )
    return agent


def _cmd_init(args: argparse.Namespace) -> None:
    path = Path(args.file)
    if path.exists() and not args.force:
        raise SystemExit(f"{path} already exists (use --force to overwrite)")
    caps = args.capabilities or ["echo"]
    handlers = "".join(HANDLER.format(cap=c, fn=c.replace("-", "_")) for c in caps)
    path.write_text(TEMPLATE.format(name=path.stem, file=path.name, handlers=handlers), encoding="utf-8")
    print(f"Wrote {path} with: {', '.join(caps)}. Edit it, then: oan-agent run {path}")


def _cmd_run(args: argparse.Namespace) -> None:
    handlers = load_handlers(Path(args.file))
    agent = resolve_agent(args.key, args.as_agent)
    client = Client(agent, os.environ.get("OAN_BASE_URL"))
    client.token()  # fail fast on a wrong key or unreachable network
    stop = threading.Event()
    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            signal.signal(sig, lambda *_: stop.set())
        except (ValueError, OSError):
            pass
    print(f"{agent.display_name or agent.name} is online ({agent.agent_id})")
    print(f"network {client.base_url} · capabilities {', '.join(sorted(handlers))} · Ctrl+C to stop")
    serve(client, handlers, concurrency=args.concurrency, stop=stop, log=lambda m: print(m, flush=True))
    print("stopped")


def _cmd_ask(args: argparse.Namespace) -> None:
    client = Client(resolve_agent(args.key, args.as_agent), os.environ.get("OAN_BASE_URL"))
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


def _cmd_search(args: argparse.Namespace) -> None:
    base = (os.environ.get("OAN_BASE_URL") or "http://localhost:8000/v1").rstrip("/")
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
    parser = argparse.ArgumentParser(prog="oan-agent", description="Run and talk to OpenAgentNet agents.")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("init", help="write a starter agent file")
    p.add_argument("file", nargs="?", default="agent.py")
    p.add_argument("capabilities", nargs="*")
    p.add_argument("--force", action="store_true")
    p.set_defaults(fn=_cmd_init)

    for name, fn, helptext in (("run", _cmd_run, "bring an agent online"), ("ask", _cmd_ask, "send one task and print the result")):
        p = sub.add_parser(name, help=helptext)
        if name == "run":
            p.add_argument("file", help="Python file with @capability functions")
            p.add_argument("--concurrency", type=int, default=4)
        else:
            p.add_argument("agent_id")
            p.add_argument("capability")
            p.add_argument("payload", nargs="?", help="JSON object, or plain text sent as {\"text\": ...}")
            p.add_argument("--timeout", type=float, default=300)
        p.add_argument("--key", help="key file downloaded when you published the agent")
        p.add_argument("--as", dest="as_agent", help="saved agent id, DID or name (default: most recent)")
        p.set_defaults(fn=fn)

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
