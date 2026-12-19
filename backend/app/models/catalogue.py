"""Universal AI resource catalogue.

Catalogue resources are anything AI-related that people want to find: models,
MCP servers, tools, coding agents, workflows... They are deliberately separate
from *network agents* (``agents`` table), which hold identities and exchange
signed tasks. A resource may point at a network agent, but most never will.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from pgvector.sqlalchemy import Vector
from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    Computed,
    DateTime,
    ForeignKey,
    Index,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB, TSVECTOR, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


def utcnow() -> datetime:
    return datetime.now(UTC)


EMBEDDING_DIM = 768


class CatalogueResource(Base):
    __tablename__ = "catalogue_resources"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    # Canonical identity: stable, URL-safe and unique (e.g. "hf/meta-llama/llama-3.1-8b").
    slug: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    name: Mapped[str] = mapped_column(Text, nullable=False)
    resource_type: Mapped[str] = mapped_column(Text, nullable=False)  # primary category slug
    categories: Mapped[list[str]] = mapped_column(ARRAY(Text), nullable=False, default=list)
    subcategories: Mapped[list[str]] = mapped_column(ARRAY(Text), nullable=False, default=list)
    summary: Mapped[str] = mapped_column(Text, nullable=False, default="")
    description: Mapped[str | None] = mapped_column(Text)
    publisher: Mapped[str | None] = mapped_column(Text)

    website_url: Mapped[str | None] = mapped_column(Text)
    repo_url: Mapped[str | None] = mapped_column(Text)
    docs_url: Mapped[str | None] = mapped_column(Text)
    api_url: Mapped[str | None] = mapped_column(Text)
    download_url: Mapped[str | None] = mapped_column(Text)
    package: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)  # {"pypi": "x", "npm": "y"}
    install: Mapped[str | None] = mapped_column(Text)

    version: Mapped[str | None] = mapped_column(Text)
    license: Mapped[str | None] = mapped_column(Text)  # SPDX id or the licence's own name
    license_class: Mapped[str] = mapped_column(Text, nullable=False, default="unknown")
    pricing: Mapped[str] = mapped_column(Text, nullable=False, default="unknown")
    maintenance_status: Mapped[str] = mapped_column(Text, nullable=False, default="unknown")
    tags: Mapped[list[str]] = mapped_column(ARRAY(Text), nullable=False, default=list)
    attributes: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)  # typed per category

    # Provenance: where the listing came from and how far it has been checked.
    information_status: Mapped[str] = mapped_column(Text, nullable=False, default="unverified")
    source: Mapped[str] = mapped_column(Text, nullable=False, default="editorial")
    source_id: Mapped[str | None] = mapped_column(Text)
    source_url: Mapped[str | None] = mapped_column(Text)
    verification: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    network_agent_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("agents.id", ondelete="SET NULL")
    )
    popularity: Mapped[int] = mapped_column(BigInteger, default=0, nullable=False)  # source signal, e.g. downloads
    released_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False
    )
    last_checked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    hidden: Mapped[bool] = mapped_column(default=False, nullable=False)

    search_text: Mapped[str] = mapped_column(Text, nullable=False, default="")
    # Optional meaning-based search (see app/catalogue/semantic.py); NULL until `python -m app.catalogue embed`.
    embedding: Mapped[list[float] | None] = mapped_column(Vector(EMBEDDING_DIM), nullable=True, deferred=True)
    embedding_hash: Mapped[str | None] = mapped_column(Text, nullable=True)
    search_vector = mapped_column(
        TSVECTOR, Computed("to_tsvector('english'::regconfig, search_text)", persisted=True)
    )

    __table_args__ = (
        CheckConstraint(
            "license_class IN ('open-source','open-weight','source-available','proprietary','unknown')",
            name="ck_catalogue_license_class",
        ),
        CheckConstraint(
            "pricing IN ('free','freemium','paid','usage-based','unknown')", name="ck_catalogue_pricing"
        ),
        CheckConstraint(
            "information_status IN ('official','extracted','community','verified','unverified')",
            name="ck_catalogue_information_status",
        ),
        UniqueConstraint("source", "source_id", name="uq_catalogue_source_id"),
        Index("ix_catalogue_categories", "categories", postgresql_using="gin"),
        Index("ix_catalogue_attributes", "attributes", postgresql_using="gin"),
        Index("ix_catalogue_search", "search_vector", postgresql_using="gin"),
        Index("ix_catalogue_name_trgm", "name", postgresql_using="gin", postgresql_ops={"name": "gin_trgm_ops"}),
        Index("ix_catalogue_type_updated", "resource_type", "updated_at"),
        Index("ix_catalogue_repo", "repo_url"),
    )


class CatalogueRelation(Base):
    """Evidence-backed link between two resources (``uses_model``, ``runs_on``...)."""

    __tablename__ = "catalogue_relations"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    from_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("catalogue_resources.id", ondelete="CASCADE"), nullable=False
    )
    to_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("catalogue_resources.id", ondelete="CASCADE"), nullable=False
    )
    relation: Mapped[str] = mapped_column(Text, nullable=False)
    evidence_url: Mapped[str | None] = mapped_column(Text)
    source: Mapped[str] = mapped_column(Text, nullable=False, default="editorial")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)

    __table_args__ = (
        UniqueConstraint("from_id", "to_id", "relation", name="uq_catalogue_relation"),
        CheckConstraint("from_id <> to_id", name="ck_catalogue_relation_not_self"),
        Index("ix_catalogue_relation_to", "to_id"),
    )


class CatalogueSourceRecord(Base):
    """What one external source said about a resource, kept for attribution and conflicts."""

    __tablename__ = "catalogue_source_records"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    resource_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("catalogue_resources.id", ondelete="CASCADE"), nullable=False
    )
    source: Mapped[str] = mapped_column(Text, nullable=False)
    source_id: Mapped[str] = mapped_column(Text, nullable=False)
    source_url: Mapped[str | None] = mapped_column(Text)
    fields: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    content_hash: Mapped[str] = mapped_column(Text, nullable=False)
    fetched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)

    __table_args__ = (UniqueConstraint("resource_id", "source", "source_id", name="uq_catalogue_source_record"),)


class CatalogueSubmission(Base):
    """Community submissions and corrections, held for moderation."""

    __tablename__ = "catalogue_submissions"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    kind: Mapped[str] = mapped_column(Text, nullable=False)  # new | correction | duplicate | claim
    resource_slug: Mapped[str | None] = mapped_column(Text)
    payload: Mapped[dict] = mapped_column(JSONB, nullable=False)
    note: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(Text, nullable=False, default="pending")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    __table_args__ = (
        CheckConstraint("kind IN ('new','correction','duplicate','claim','collection')", name="ck_catalogue_submission_kind"),
        CheckConstraint("status IN ('pending','accepted','rejected')", name="ck_catalogue_submission_status"),
        Index("ix_catalogue_submission_status", "status", "created_at"),
    )


class CatalogueVersion(Base):
    """Each version a source has reported for a listing, so changes stay visible."""

    __tablename__ = "catalogue_versions"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    resource_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("catalogue_resources.id", ondelete="CASCADE"), nullable=False
    )
    version: Mapped[str] = mapped_column(Text, nullable=False)
    source: Mapped[str] = mapped_column(Text, nullable=False)
    seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)

    __table_args__ = (
        UniqueConstraint("resource_id", "version", name="uq_catalogue_version"),
        Index("ix_catalogue_version_resource", "resource_id", "seen_at"),
    )


class CatalogueSearchEvent(Base):
    """Anonymous search and click events for catalogue quality metrics (no IP or user identifiers)."""

    __tablename__ = "catalogue_search_events"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    kind: Mapped[str] = mapped_column(Text, nullable=False)  # search | click
    query: Mapped[str | None] = mapped_column(Text)
    category: Mapped[str | None] = mapped_column(Text)
    total: Mapped[int | None] = mapped_column(BigInteger)
    slug: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)

    __table_args__ = (
        CheckConstraint("kind IN ('search','click')", name="ck_catalogue_search_event_kind"),
        Index("ix_catalogue_search_event_time", "created_at"),
    )


class CatalogueCollection(Base):
    """Community collections, published once a moderator accepts them."""

    __tablename__ = "catalogue_collections"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    slug: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    title: Mapped[str] = mapped_column(Text, nullable=False)
    summary: Mapped[str] = mapped_column(Text, nullable=False, default="")
    resource_slugs: Mapped[list[str]] = mapped_column(ARRAY(Text), nullable=False, default=list)
    curator: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
