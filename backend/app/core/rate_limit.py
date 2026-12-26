from __future__ import annotations

import hashlib
import hmac
import logging
import time
from collections.abc import Callable

from fastapi import Request, Response
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.core.anomaly import is_anomaly_flagged, observe_anomaly
from app.core.config import get_settings
from app.core.database import get_redis, get_session_factory

logger = logging.getLogger(__name__)

# Endpoint -> (limit, window_seconds)
RATE_LIMIT_MAP: dict[str, tuple[int, int]] = {
    "/v1/agents/register": (10, 3600),  # 10/hour
    "/v1/discover": (200, 60),  # 200/min
    "/v1/public": (120, 60),  # 120/min per IP: unauthenticated hub browsing
    "/v1/catalogue/submissions": (10, 3600),  # 10/hour: community submissions need moderation
    "/v1/catalogue/claims": (20, 3600),  # 20/hour: each verify fetches up to two URLs
    "/v1/catalogue/publisher/": (60, 3600),  # 60/hour: publisher edits
    "/v1/catalogue/events": (120, 60),  # 120/min per IP: anonymous click events
    "/v1/catalogue/live": (60, 60),  # 60/min per IP: each uncached call reads up to three outside sources
    "/v1/catalogue": (240, 60),  # 240/min per IP: public catalogue search and pages
    "/v1/intel/submit/prompt-edits": (20, 3600),  # 20/hour: author revisions
    "/v1/intel/submit/prompt-votes": (60, 3600),  # 60/hour: one click each
    "/v1/intel/submit": (10, 3600),  # 10/hour: prompts, events and reports wait for moderation
    "/v1/intel/account": (60, 60),  # 60/min per IP: what somebody follows
    "/v1/intel/news/live": (60, 60),
    "/v1/intel/papers/live": (20, 60),  # arXiv takes one request every three seconds
    "/v1/intel": (240, 60),  # 240/min per IP: papers, feeds, trends, prompts, events
    "/v1/profiles": (240, 60),  # reading; writing has its own limits below
    "/v1/security/check": (30, 60),  # 30/min per IP: each reads a whole text
    "/v1/security": (240, 60),
    "/v1/computers": (240, 60),
    "/v1/friends": (240, 60),
    "/v1/meshes": (240, 60),
    "/v1/mcp": (300, 60),  # people whose AI runs at the same company come from one address; what a tool calls counts by itself too
    "/mcp": (300, 60),
    "/v1/auth": (30, 60),  # 30/min key sign-ins and refreshes
    "/v1/discovery/search": (200, 60),  # 200/min
    "/v1/messages": (1000, 60),  # 1000/min
    "/v1/tasks": (1000, 60),  # the same thing by its other address
    "/v1/trust": (50, 3600),  # 50/hour (endorse)
}
# Writes that need a stricter limit than reads of the same address. The first that fits counts.
WRITE_LIMIT_MAP: dict[str, tuple[int, int]] = {
    "/v1/security/check": (30, 60),
    "/v1/security/tools": (300, 60),  # asked before every tool a worker runs
    "/v1/security": (120, 60),
    "/v1/computers": (120, 3600),  # saying yes to a computer. A whole class may do it from one address
    "/v1/meshes": (300, 3600),
    "/v1/friends": (300, 3600),  # asking, saying yes and ending it
    "/v1/profiles/messages": (120, 60),  # 120/min: messages, receipts and retries. Nothing is stored
    "/v1/profiles/": (60, 3600),  # 60/hour: edits, entries and reports
    "/v1/profiles": (60, 3600),  # 60/hour per IP: new profiles. Clerk's sign-in already allows only one for each person
}


class PayloadSizeMiddleware:
    """Enforce max_payload_bytes on request bodies (SECURITY.md requirement).

    The announced length is only a claim, and a chunked request makes none, so the bytes are counted
    as they arrive.
    """

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        limit = get_settings().max_payload_bytes
        announced = dict(scope["headers"]).get(b"content-length", b"0")
        if not announced.isdigit():
            await JSONResponse({"detail": "Invalid Content-Length"}, 400)(scope, receive, send)
            return
        # A body is read here, up to the limit, before the app starts: once the app has begun its
        # answer it is too late to say 413.
        messages: list[Message] = []
        size, more = 0, int(announced) <= limit
        too_large = not more
        while more:
            message = await receive()
            messages.append(message)
            size += len(message.get("body", b""))
            more = message["type"] == "http.request" and message.get("more_body", False)
            if size > limit:
                too_large, more = True, False
        if too_large:
            await JSONResponse({"detail": "Request payload too large"}, 413)(scope, receive, send)
            return

        async def replay() -> Message:
            return messages.pop(0) if messages else await receive()

        await self.app(scope, replay, send)


class SecurityHeadersMiddleware:
    """Headers for every answer: the API serves data, so a browser should never run or frame it."""

    HEADERS = (
        (b"x-content-type-options", b"nosniff"),
        (b"x-frame-options", b"DENY"),
        (b"referrer-policy", b"no-referrer"),
        (b"cross-origin-opener-policy", b"same-origin"),
        (b"strict-transport-security", b"max-age=31536000"),
    )
    # The two documentation pages load their viewer from a CDN; everything else gets nothing at all.
    POLICY = b"default-src 'none'; frame-ancestors 'none'; base-uri 'none'"

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        async def with_headers(message: Message) -> None:
            if message["type"] == "http.response.start":
                headers = list(message.get("headers", []))
                present = {k.lower() for k, _ in headers}
                extra = [h for h in self.HEADERS if h[0] not in present]
                if scope["path"] not in ("/docs", "/redoc"):
                    extra.append((b"content-security-policy", self.POLICY))
                if {b"authorization", b"x-clerk-token"} & dict(scope["headers"]).keys() and b"cache-control" not in present:
                    extra.append((b"cache-control", b"no-store"))
                message = {**message, "headers": headers + extra}
            await send(message)

        await self.app(scope, receive, with_headers)


_here: dict[str, tuple[int, float]] = {}  # who and what -> count, and when it starts again
MOST_HERE = 50_000


def _count_here(key: str, window: int) -> tuple[int, int]:
    at = time.monotonic()
    count, ends = _here.get(key, (0, 0.0))
    if ends <= at:
        count, ends = 0, at + window
        if len(_here) >= MOST_HERE:
            for old in [k for k, (_, end) in _here.items() if end <= at] or list(_here)[: MOST_HERE // 10]:
                del _here[old]
    _here[key] = (count + 1, ends)
    return count + 1, max(1, int(ends - at))


# One statement, so that two requests at the same moment are both counted.
_COUNT = """INSERT INTO request_counts AS c (key, count, ends_at) VALUES (:key, 1, now() + make_interval(secs => :window))
ON CONFLICT (key) DO UPDATE SET count = CASE WHEN c.ends_at <= now() THEN 1 ELSE c.count + 1 END,
    ends_at = CASE WHEN c.ends_at <= now() THEN excluded.ends_at ELSE c.ends_at END
RETURNING count, GREATEST(1, CEIL(EXTRACT(EPOCH FROM ends_at - now())))::int"""


async def _count_together(who: str, bucket: str, window: int) -> tuple[int, int]:
    """One count for all copies of the server, kept in the database. Who asked is stored as a keyed hash only."""
    from sqlalchemy import text

    secret = get_settings().cron_secret or get_settings().oan_site_secret
    key = hmac.new(secret.encode(), f"{who}:{bucket}".encode(), hashlib.sha256).hexdigest()
    async with get_session_factory()() as db:
        count, left = (await db.execute(text(_COUNT), {"key": key, "window": window})).one()
        await db.commit()
    return count, left


async def _count(who: str, bucket: str, limit: int, window: int, strict: bool) -> tuple[int, int]:
    """The count without Redis. Each process counts for itself; where several run side by side, what matters is counted together
    as well. Plain reading is not: it would cost every page a trip to the database, and guards nothing."""
    here = _count_here(f"{who}:{bucket}", window)
    if not strict or here[0] > limit or not get_settings().serverless:
        return here
    try:
        together = await _count_together(who, bucket, window)
    except Exception:
        logger.warning("Requests could not be counted together", exc_info=True)
        return here
    return max(here, together)


def caller_address(request: Request) -> str | None:
    """Where the request comes from. The website's own server may say whom it asks for, if it knows the shared secret."""
    secret, headers = get_settings().oan_site_secret, request.headers
    if secret and (visitor := headers.get("X-Iap-Visitor")) and hmac.compare_digest(headers.get("X-Iap-Site", "").encode(), secret.encode()):
        return visitor[:64]
    if get_settings().serverless and (seen := headers.get("X-Vercel-Forwarded-For")):  # Vercel sets this itself; what a caller sends under this name is dropped
        return seen.split(",")[0].strip()[:64]
    return request.client.host if request.client else None


class RateLimitMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next: Callable) -> Response:
        # Skip rate limiting for docs and health
        if request.url.path in ("/docs", "/redoc", "/openapi.json", "/health", "/v1/health", "/"):
            return await call_next(request)

        # Get client identifier (agent_id from token or IP)
        client_id = self._get_client_id(request)
        if not client_id:
            return await call_next(request)

        # Find matching rate limit
        rate_limit = self._get_rate_limit(request.url.path, getattr(request, "method", "GET"))
        if rate_limit is None:
            return await call_next(request)
        limit, window = rate_limit
        bucket = self._bucket(request)

        # Anomaly flags temporarily reduce the subject's normal limit while
        # preserving a small allowance for recovery and operator access.
        if await is_anomaly_flagged(client_id):
            limit = max(1, limit // 4)

        # Check rate limit in Redis
        try:
            redis = await get_redis()
            key = f"ratelimit:{client_id}:{bucket}"
            current = await redis.incr(key)
            if current == 1:
                await redis.expire(key, window)
            retry_after = await redis.ttl(key) if current > limit else 0
        except Exception:
            strict = window > 60 or bucket.startswith("write:")
            current, retry_after = await _count(client_id, bucket, limit, window, strict)

        if current > limit:
            await observe_anomaly(client_id, "flood", threshold=3, window_seconds=window)
            return JSONResponse(
                status_code=429,
                content={"detail": "Rate limit exceeded"},
                headers={
                    "X-RateLimit-Limit": str(limit),
                    "X-RateLimit-Remaining": "0",
                    "X-RateLimit-Reset": str(int(time.time()) + retry_after),
                    "Retry-After": str(retry_after),
                },
            )

        response = await call_next(request)
        response.headers["X-RateLimit-Limit"] = str(limit)
        response.headers["X-RateLimit-Remaining"] = str(max(0, limit - current))
        response.headers["X-RateLimit-Reset"] = str(int(time.time()) + window)
        return response

    def _get_client_id(self, request: Request) -> str | None:
        # Try to get agent_id from Authorization header
        auth = request.headers.get("Authorization", "")
        if auth.startswith("Bearer "):
            from app.core.security import decode_token

            token = auth[7:]
            payload = decode_token(token)
            if payload:
                return payload.get("agent_id", payload.get("sub", ""))
            if request.url.path == "/v1/agents/register":  # people who join a computer count for themselves, not for their network
                from app.api.v1.computers import said_yes

                if person := said_yes(token):
                    return f"person:{person['sub']}"
        # Fall back to IP
        return caller_address(request)

    @staticmethod
    def _bucket(request: Request) -> str:
        """What is counted together. Writes share one count per rule: counting each address on its own let
        a caller vary the id in it and never run out. Reads count per address, because the website asks for
        many different pages from one machine."""
        path = request.url.path
        if getattr(request, "method", "GET") in ("GET", "HEAD"):
            return path
        return "write:" + next((p for p in (*WRITE_LIMIT_MAP, *RATE_LIMIT_MAP) if path.startswith(p)), path)

    def _get_rate_limit(self, path: str, method: str = "GET") -> tuple[int, int] | None:
        if method not in ("GET", "HEAD", "OPTIONS"):
            for pattern, limits in WRITE_LIMIT_MAP.items():
                if path.startswith(pattern):
                    return limits
        for pattern, limits in RATE_LIMIT_MAP.items():
            if path.startswith(pattern):
                return limits
        return None
