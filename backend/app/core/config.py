from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from pydantic import AliasChoices, Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
    )

    # Database
    database_url: str = "postgresql+asyncpg://interagentprotocol:interagentprotocol@localhost:5432/interagentprotocol"
    # The same database without a pooler in front, where the host has one. Live chat without Redis listens there.
    database_url_unpooled: str = ""

    # Redis. Empty: none is used. Limits are then counted per process, and live chat works within one process.
    redis_url: str = "" if os.environ.get("VERCEL") else "redis://localhost:6379/0"
    redis_cluster_urls: str = ""

    # NATS
    nats_url: str = "nats://localhost:4222"
    nats_cluster_name: str = "interagentprotocol"

    # Federation
    region: str = "local"
    registry_id: str = "local-registry"
    federation_sync_interval_seconds: int = 30

    # Optional task routing model. When unset, routing uses trust and capability fit.
    routing_llm_base_url: str | None = None
    routing_llm_api_key: str | None = None
    routing_llm_model: str = "openagent-router"
    routing_llm_timeout_seconds: float = 5.0

    # Comma-separated trusted Python modules exposing register_trust_components(registry).
    trust_plugin_modules: str = ""

    # JWT. The keys themselves (PEM text) win over the files: hosts such as Vercel have settings but no disk.
    jwt_private_key_pem: str = ""
    jwt_public_key_pem: str = ""
    jwt_private_key_path: str = str(Path(__file__).resolve().parent.parent.parent / "keys" / "jwt_private.pem")
    jwt_public_key_path: str = str(Path(__file__).resolve().parent.parent.parent / "keys" / "jwt_public.pem")
    jwt_algorithm: str = "RS256"
    jwt_access_token_expire_minutes: int = 60
    jwt_refresh_token_expire_days: int = 7

    # Sign-in of people and of their AI agents, kept by Clerk (core/clerk.py). Without the secret key nobody can sign in.
    clerk_secret_key: str = ""
    clerk_publishable_key: str = Field("", validation_alias=AliasChoices("clerk_publishable_key", "next_public_clerk_publishable_key"))
    # Other addresses of the website whose sign-ins count, besides site_url and cors_origins.
    clerk_authorized_parties: list[str] = []
    # For a closed network of your own and for tests: agents may join without anybody being signed in.
    open_registration: bool = False

    # API
    api_v1_prefix: str = "/v1"
    otel_service_name: str = "interagentprotocol-api"
    otel_traces_exporter: str = ""
    otel_exporter_otlp_endpoint: str | None = None
    cors_origins: list[str] = ["http://localhost:3000"]

    # Trust score weights
    trust_weight_outcome: float = 0.40
    trust_weight_latency: float = 0.25
    trust_weight_dispute: float = 0.25
    trust_weight_age: float = 0.10

    # Rate limits (per minute)
    rate_limit_register: int = 10
    rate_limit_discover: int = 200
    rate_limit_messages: int = 1000
    rate_limit_endorse: int = 50

    # Agent heartbeat
    heartbeat_interval_seconds: int = 60
    heartbeat_miss_threshold: int = 3

    # Catalogue freshness: 0 disables the scheduled refresh (run `python -m app.catalogue refresh` instead)
    catalogue_refresh_interval_hours: float = 0
    catalogue_refresh_batch: int = 50
    # Meaning-based catalogue search: any OpenAI-compatible /embeddings endpoint returning 768 dimensions,
    # e.g. Ollama at http://localhost:11434/v1 with nomic-embed-text. Empty = keyword search only.
    catalogue_embedding_url: str = ""
    catalogue_embedding_model: str = "nomic-embed-text"
    catalogue_embedding_api_key: str = ""

    # Payload limits
    # Email for digests and alerts. The addresses come from Clerk when a mail goes out.
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: str = ""
    smtp_from: str = ""
    smtp_starttls: bool = True
    site_url: str = "http://localhost:3000"
    max_payload_bytes: int = 1_048_576  # 1MB
    validate_task_payloads: bool = False
    require_message_signatures: bool = False
    # Off: the server refuses to call agent endpoints on private or local addresses (see core/outbound.py).
    allow_private_endpoints: bool = False
    # The platform's security policy (YAML, see docs/SECURITY.md). Empty = the defaults. A file that is not valid stops the start.
    security_policy_file: str = ""
    # Security events older than this many days are removed; 0 keeps them for good.
    security_event_days: int = 0
    # When set, /metrics answers only to "Authorization: Bearer <token>".
    metrics_token: str = ""
    # On hosts that sleep between requests nothing runs by itself. Something outside then calls
    # /v1/internal/run-due every few minutes with "Authorization: Bearer <this>". Empty: that address does not exist.
    cron_secret: str = ""
    # Shared with the website's server (the same name there), so that limits count its visitors and not that server.
    oan_site_secret: str = ""
    # Set by itself on Vercel: no loops in the background, few database connections.
    serverless: bool = bool(os.environ.get("VERCEL"))

    @field_validator("database_url", "database_url_unpooled")
    @classmethod
    def _for_asyncpg(cls, url: str) -> str:
        """Hosts hand out postgres://…?sslmode=require&channel_binding=…; the driver used here has other words for that."""
        parts = urlsplit(url)
        if parts.scheme not in ("postgres", "postgresql"):
            return url
        query = dict(parse_qsl(parts.query))
        query.pop("channel_binding", None)
        if mode := query.pop("sslmode", None):
            query["ssl"] = mode
        return urlunsplit(parts._replace(scheme="postgresql+asyncpg", query=urlencode(query)))

    @property
    def direct_database_url(self) -> str:
        """Past a pooler, which gives every transaction another connection and so cannot be listened on."""
        return self.database_url_unpooled or self.database_url

    @property
    def jwt_private_key(self) -> str:
        if self.jwt_private_key_pem:
            return self.jwt_private_key_pem.replace("\\n", "\n")
        return Path(self.jwt_private_key_path).read_text()

    @property
    def jwt_public_key(self) -> str:
        if self.jwt_public_key_pem:
            return self.jwt_public_key_pem.replace("\\n", "\n")
        return Path(self.jwt_public_key_path).read_text()


@lru_cache
def get_settings() -> Settings:
    return Settings()
