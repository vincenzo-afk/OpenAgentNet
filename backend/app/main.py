from __future__ import annotations

import hmac
import uuid
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.responses import PlainTextResponse
from fastapi.middleware.cors import CORSMiddleware

from app.api.mcp import router as mcp_router
from app.api.v1.agents import router as agents_router
from app.api.v1.catalogue import router as catalogue_router
from app.api.v1.computers import router as computers_router
from app.api.v1.friends import router as friends_router
from app.api.v1.meshes import router as meshes_router
from app.api.v1.arena import router as arena_router
from app.api.v1.free import router as free_router
from app.api.v1.profiles import operator_router as profiles_operator_router
from app.api.v1.profiles import router as profiles_router
from app.api.v1.intel import router as intel_router
from app.api.v1.common import router as common_router
from app.api.v1.internal import RunWorkflowsAfterwards
from app.api.v1.internal import router as internal_router
from app.api.v1.security import answer as security_answer
from app.api.v1.security import open_router as security_open_router
from app.api.v1.security import router as security_router
from app.api.v1.public import router as public_router
from app.api.v1.discovery import router as discovery_router
from app.api.v1.federation import router as federation_router
from app.api.v1.marketplace import router as marketplace_router
from app.api.v1.privacy import router as privacy_router
from app.api.v1.memory import router as memory_router
from app.api.v1.messages import router as messages_router
from app.api.v1.messages import task_router as tasks_router
from app.api.v1.negotiations import router as negotiations_router
from app.api.v1.routing import router as routing_router
from app.api.v1.trust import router as trust_router
from app.api.v1.teams import router as teams_router
from app.api.v1.workflows import router as workflows_router
from app.core.config import get_settings
from app.core.database import close_connections
from app.core.nats_client import disconnect_nats
from app.core.observability import configure_json_logging, configure_tracing, metrics, observe_http
from app.core.rate_limit import PayloadSizeMiddleware, RateLimitMiddleware, SecurityHeadersMiddleware
from app.core.workers import start_background_workers
from app.security.events import request_id as security_request_id
from app.security.policy import platform_policy
from app.security.rules import NotAllowed
from app.security.workspaces import NotFound

settings = get_settings()
configure_tracing()
configure_json_logging()


@asynccontextmanager
async def lifespan(app: FastAPI):
    platform_policy()  # a policy file that is not valid stops the start instead of opening something
    await start_background_workers()
    yield
    await close_connections()
    await disconnect_nats()


app = FastAPI(
    title="InterAgent Protocol",
    description="The protocol and infrastructure layer for AI agent networks",
    version="0.1.0",
    docs_url="/docs",
    redoc_url="/redoc",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    # Callers send tokens in headers; no cookie is ever used, so browsers need not attach any.
    allow_credentials=False,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
    allow_headers=["Authorization", "Content-Type", "X-Clerk-Token", "X-Edit-Token", "X-Request-ID"],
)

# Payload size enforcement (must be added after CORS)
app.add_middleware(PayloadSizeMiddleware)

# Rate limiting middleware (must be added after CORS and payload size)
app.add_middleware(RateLimitMiddleware)


@app.middleware("http")
async def observability_middleware(request: Request, call_next):
    security_request_id.set((request.headers.get("X-Request-ID") or str(uuid.uuid4()))[:100])  # so an event can be found again
    return await observe_http(request, call_next)


app.add_middleware(RunWorkflowsAfterwards)

# Added last, so it is outermost and covers refusals from the layers above too.
app.add_middleware(SecurityHeadersMiddleware)

prefix = settings.api_v1_prefix

app.include_router(agents_router, prefix=prefix)
app.include_router(computers_router, prefix=prefix)
app.include_router(friends_router, prefix=prefix)
app.include_router(meshes_router, prefix=prefix)
app.include_router(catalogue_router, prefix=prefix)
app.include_router(free_router, prefix=prefix)
app.include_router(arena_router, prefix=prefix)
app.include_router(intel_router, prefix=prefix)
app.include_router(profiles_router, prefix=prefix)
app.include_router(profiles_operator_router, prefix=prefix)
app.include_router(discovery_router, prefix=prefix)
app.include_router(federation_router, prefix=prefix)
app.include_router(messages_router, prefix=prefix)
app.include_router(tasks_router, prefix=prefix)
app.include_router(trust_router, prefix=prefix)
app.include_router(teams_router, prefix=prefix)
app.include_router(negotiations_router, prefix=prefix)
app.include_router(routing_router, prefix=prefix)
app.include_router(workflows_router, prefix=prefix)
app.include_router(memory_router, prefix=prefix)
app.include_router(marketplace_router, prefix=prefix)
app.include_router(privacy_router, prefix=prefix)
app.include_router(common_router, prefix=prefix)
app.include_router(security_open_router, prefix=prefix)
app.include_router(security_router, prefix=prefix)
app.add_exception_handler(NotAllowed, security_answer)
app.add_exception_handler(NotFound, security_answer)
app.include_router(public_router, prefix=prefix)
app.include_router(internal_router, prefix=prefix)
app.include_router(mcp_router, prefix=prefix)
app.include_router(mcp_router, include_in_schema=False)  # the short address: /mcp


@app.get("/metrics", include_in_schema=False, response_class=PlainTextResponse)
async def metrics_endpoint(request: Request):
    token = get_settings().metrics_token
    if token and not hmac.compare_digest(request.headers.get("Authorization", "").encode(), f"Bearer {token}".encode()):
        return PlainTextResponse("metrics need a token\n", status_code=401)
    return PlainTextResponse(metrics.render(), media_type="text/plain; version=0.0.4")


@app.get("/")
async def root():
    return {
        "name": "InterAgent Protocol",
        "version": "0.1.0",
        "docs": "/docs",
        "api": "/v1",
    }
