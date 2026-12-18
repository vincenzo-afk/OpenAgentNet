"""Ecosystem intelligence: research papers, releases, metric history, prompts and hackathons.

Each module keeps its own schema but links back to the universal catalogue
(``catalogue_resources``) by slug or foreign key. Dates are never merged: a
row keeps the source's publication/release date separately from the date
OpenAgentNet discovered it and the date it was last checked.
"""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import BigInteger, CheckConstraint, Computed, DateTime, ForeignKey, Index, Integer, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import ARRAY, JSONB, TSVECTOR, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base
from app.models.catalogue import utcnow


class ResearchPaper(Base):
    __tablename__ = "research_papers"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    slug: Mapped[str] = mapped_column(Text, nullable=False, unique=True)  # "arxiv-2401.01234"
    arxiv_id: Mapped[str | None] = mapped_column(Text, unique=True)
    doi: Mapped[str | None] = mapped_column(Text)
    title: Mapped[str] = mapped_column(Text, nullable=False)
    abstract: Mapped[str] = mapped_column(Text, nullable=False, default="")
    authors: Mapped[list[str]] = mapped_column(ARRAY(Text), nullable=False, default=list)
    affiliations: Mapped[list[str]] = mapped_column(ARRAY(Text), nullable=False, default=list)
    source_categories: Mapped[list[str]] = mapped_column(ARRAY(Text), nullable=False, default=list)  # e.g. cs.CL
    topics: Mapped[list[str]] = mapped_column(ARRAY(Text), nullable=False, default=list)  # our topic slugs
    paper_type: Mapped[str] = mapped_column(Text, nullable=False, default="preprint")
    venue: Mapped[str | None] = mapped_column(Text)
    url: Mapped[str] = mapped_column(Text, nullable=False)
    pdf_url: Mapped[str | None] = mapped_column(Text)
    code_urls: Mapped[list[str]] = mapped_column(ARRAY(Text), nullable=False, default=list)  # stated by the authors
    project_url: Mapped[str | None] = mapped_column(Text)
    citation_count: Mapped[int | None] = mapped_column(Integer)
    citation_source: Mapped[str | None] = mapped_column(Text)
    # Semantic Scholar: influential citation count, reference count and the references themselves.
    scholar: Mapped[dict | None] = mapped_column(JSONB)
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))  # first version (submission)
    source_updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))  # latest version
    discovered_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    last_checked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    source: Mapped[str] = mapped_column(Text, nullable=False, default="arxiv")
    search_text: Mapped[str] = mapped_column(Text, nullable=False, default="")
    search_vector = mapped_column(TSVECTOR, Computed("to_tsvector('english'::regconfig, search_text)", persisted=True))

    __table_args__ = (
        Index("ix_papers_published", "published_at"),
        Index("ix_papers_topics", "topics", postgresql_using="gin"),
        Index("ix_papers_authors", "authors", postgresql_using="gin"),
        Index("ix_papers_search", "search_vector", postgresql_using="gin"),
    )


class ResourceRelease(Base):
    """A published release (GitHub Release, registry version) of a catalogue resource."""

    __tablename__ = "catalogue_releases"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    resource_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("catalogue_resources.id", ondelete="CASCADE"), nullable=False
    )
    tag: Mapped[str] = mapped_column(Text, nullable=False)
    title: Mapped[str | None] = mapped_column(Text)
    notes: Mapped[str | None] = mapped_column(Text)  # release notes as published, truncated
    url: Mapped[str | None] = mapped_column(Text)
    kind: Mapped[str] = mapped_column(Text, nullable=False, default="release")  # release | prerelease
    source: Mapped[str] = mapped_column(Text, nullable=False)  # github | pypi | npm
    # Signals read from the notes' own wording, never inferred from code changes.
    flags: Mapped[list[str]] = mapped_column(ARRAY(Text), nullable=False, default=list)
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    discovered_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)

    __table_args__ = (
        UniqueConstraint("resource_id", "source", "tag", name="uq_catalogue_release"),
        CheckConstraint("kind IN ('release','prerelease')", name="ck_catalogue_release_kind"),
        Index("ix_catalogue_release_time", "published_at"),
        Index("ix_catalogue_release_resource", "resource_id", "published_at"),
    )


class MetricSnapshot(Base):
    """One measurement of a public signal (stars, downloads...) at a point in time, for trends."""

    __tablename__ = "catalogue_metric_snapshots"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    resource_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("catalogue_resources.id", ondelete="CASCADE"), nullable=False
    )
    metric: Mapped[str] = mapped_column(Text, nullable=False)  # github_stars | github_forks | hf_downloads ...
    value: Mapped[int] = mapped_column(BigInteger, nullable=False)
    day: Mapped[str] = mapped_column(Text, nullable=False)  # YYYY-MM-DD, one snapshot per metric per day
    taken_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)

    __table_args__ = (
        UniqueConstraint("resource_id", "metric", "day", name="uq_metric_snapshot_day"),
        Index("ix_metric_snapshot_metric_time", "metric", "taken_at"),
    )


class Prompt(Base):
    __tablename__ = "prompts"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    slug: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    title: Mapped[str] = mapped_column(Text, nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False, default="")
    content: Mapped[str] = mapped_column(Text, nullable=False)
    category: Mapped[str] = mapped_column(Text, nullable=False)
    tags: Mapped[list[str]] = mapped_column(ARRAY(Text), nullable=False, default=list)
    variables: Mapped[list[str]] = mapped_column(ARRAY(Text), nullable=False, default=list)
    output_format: Mapped[str | None] = mapped_column(Text)
    # What the author says it was written for. Not a compatibility claim by OpenAgentNet.
    stated_models: Mapped[list[str]] = mapped_column(ARRAY(Text), nullable=False, default=list)
    language: Mapped[str] = mapped_column(Text, nullable=False, default="en")
    complexity: Mapped[str] = mapped_column(Text, nullable=False, default="basic")
    example_input: Mapped[str | None] = mapped_column(Text)
    example_output: Mapped[str | None] = mapped_column(Text)
    usage: Mapped[str | None] = mapped_column(Text)
    limitations: Mapped[str | None] = mapped_column(Text)
    license: Mapped[str] = mapped_column(Text, nullable=False, default="CC0-1.0")
    author: Mapped[str] = mapped_column(Text, nullable=False)
    source_url: Mapped[str | None] = mapped_column(Text)
    forked_from: Mapped[str | None] = mapped_column(Text)
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    edit_token_hash: Mapped[str | None] = mapped_column(Text)  # sha256 of the author's edit token
    status: Mapped[str] = mapped_column(Text, nullable=False, default="pending")
    reports: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    helpful: Mapped[int] = mapped_column(Integer, nullable=False, default=0)  # anonymous votes, one per browser
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    search_text: Mapped[str] = mapped_column(Text, nullable=False, default="")
    search_vector = mapped_column(TSVECTOR, Computed("to_tsvector('english'::regconfig, search_text)", persisted=True))

    __table_args__ = (
        CheckConstraint("status IN ('pending','published','rejected','withdrawn')", name="ck_prompt_status"),
        CheckConstraint("complexity IN ('basic','intermediate','advanced')", name="ck_prompt_complexity"),
        Index("ix_prompts_category", "category", "status"),
        Index("ix_prompts_search", "search_vector", postgresql_using="gin"),
    )


class PromptVersion(Base):
    __tablename__ = "prompt_versions"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    prompt_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("prompts.id", ondelete="CASCADE"),
                                                 nullable=False)
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    note: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)

    __table_args__ = (UniqueConstraint("prompt_id", "version", name="uq_prompt_version"),)


class Hackathon(Base):
    __tablename__ = "hackathons"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    slug: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    name: Mapped[str] = mapped_column(Text, nullable=False)
    organizer: Mapped[str] = mapped_column(Text, nullable=False)
    organizer_type: Mapped[str | None] = mapped_column(Text)  # company | university | government | community
    description: Mapped[str] = mapped_column(Text, nullable=False, default="")
    url: Mapped[str] = mapped_column(Text, nullable=False)
    registration_url: Mapped[str | None] = mapped_column(Text)
    format: Mapped[str] = mapped_column(Text, nullable=False, default="online")
    city: Mapped[str | None] = mapped_column(Text)
    country: Mapped[str | None] = mapped_column(Text)
    starts_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    ends_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    registration_deadline: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    submission_deadline: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    themes: Mapped[list[str]] = mapped_column(ARRAY(Text), nullable=False, default=list)
    technologies: Mapped[list[str]] = mapped_column(ARRAY(Text), nullable=False, default=list)
    prize: Mapped[str | None] = mapped_column(Text)  # as the organiser states it
    prize_usd: Mapped[int | None] = mapped_column(BigInteger)
    eligibility: Mapped[str | None] = mapped_column(Text)
    team_size: Mapped[str | None] = mapped_column(Text)
    students: Mapped[bool | None] = mapped_column()
    individuals: Mapped[bool | None] = mapped_column()
    beginner_friendly: Mapped[bool | None] = mapped_column()
    free: Mapped[bool | None] = mapped_column()
    details: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)  # tracks, judging, rules...
    cancelled: Mapped[bool] = mapped_column(nullable=False, default=False)
    changes: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)  # [{at, field, old, new}]
    status: Mapped[str] = mapped_column(Text, nullable=False, default="pending")  # moderation status
    source: Mapped[str] = mapped_column(Text, nullable=False, default="community")
    source_id: Mapped[str | None] = mapped_column(Text)
    discovered_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    last_checked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    __table_args__ = (
        CheckConstraint("format IN ('online','offline','hybrid')", name="ck_hackathon_format"),
        CheckConstraint("status IN ('pending','published','rejected')", name="ck_hackathon_status"),
        UniqueConstraint("source", "source_id", name="uq_hackathon_source"),
        Index("ix_hackathons_dates", "status", "ends_at"),
    )


class Subscriber(Base):
    """An email-only account: no password. The secret is a token sent by email (stored hashed)."""

    __tablename__ = "intel_subscribers"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    email: Mapped[str] = mapped_column(Text, nullable=False, unique=True)  # lower-cased
    token_hash: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    follows: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)  # kind -> [values]
    frequency: Mapped[str] = mapped_column(Text, nullable=False, default="weekly")  # daily | weekly | off
    notify: Mapped[list | None] = mapped_column(JSONB)  # digest sections; None means the defaults
    last_sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class ModelPrice(Base):
    """One observation of a hosted model's list price, as an aggregator publishes it."""

    __tablename__ = "model_prices"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    source: Mapped[str] = mapped_column(Text, nullable=False)  # openrouter
    model_id: Mapped[str] = mapped_column(Text, nullable=False)  # e.g. "openai/gpt-4o"
    name: Mapped[str] = mapped_column(Text, nullable=False)
    hf_id: Mapped[str | None] = mapped_column(Text)
    prompt_usd_per_mtok: Mapped[float | None] = mapped_column()  # US$ per million input tokens
    completion_usd_per_mtok: Mapped[float | None] = mapped_column()
    context_length: Mapped[int | None] = mapped_column(BigInteger)
    available: Mapped[bool] = mapped_column(nullable=False, default=True)  # False: no longer listed
    taken_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    __table_args__ = (Index("ix_model_prices_model", "source", "model_id", "taken_at"),)


class Announcement(Base):
    """An entry from a publisher's own blog or news feed (RSS/Atom). Title and link only."""

    __tablename__ = "announcements"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    publisher: Mapped[str] = mapped_column(Text, nullable=False)
    feed_url: Mapped[str] = mapped_column(Text, nullable=False)
    title: Mapped[str] = mapped_column(Text, nullable=False)
    url: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    discovered_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class PushSubscription(Base):
    """A browser's Web Push endpoint, tied to an email account."""

    __tablename__ = "push_subscriptions"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    subscriber_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("intel_subscribers.id", ondelete="CASCADE"), nullable=False)
    endpoint: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    p256dh: Mapped[str] = mapped_column(Text, nullable=False)
    auth: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
