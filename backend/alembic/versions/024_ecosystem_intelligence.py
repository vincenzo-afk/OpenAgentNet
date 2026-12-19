"""Ecosystem intelligence: papers, releases, metric snapshots, prompts, hackathons.

Revision ID: 024
Revises: 023
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "024"
down_revision: Union[str, None] = "023"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

UUID = postgresql.UUID(as_uuid=True)
TS = sa.DateTime(timezone=True)
ARR = postgresql.ARRAY(sa.Text())
TSV = sa.Computed("to_tsvector('english'::regconfig, search_text)", persisted=True)


def _id() -> sa.Column:
    return sa.Column("id", UUID, primary_key=True)


def upgrade() -> None:
    op.create_table(
        "research_papers",
        _id(),
        sa.Column("slug", sa.Text(), nullable=False, unique=True),
        sa.Column("arxiv_id", sa.Text(), unique=True),
        sa.Column("doi", sa.Text()),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("abstract", sa.Text(), nullable=False, server_default=""),
        sa.Column("authors", ARR, nullable=False, server_default="{}"),
        sa.Column("affiliations", ARR, nullable=False, server_default="{}"),
        sa.Column("source_categories", ARR, nullable=False, server_default="{}"),
        sa.Column("topics", ARR, nullable=False, server_default="{}"),
        sa.Column("paper_type", sa.Text(), nullable=False, server_default="preprint"),
        sa.Column("venue", sa.Text()),
        sa.Column("url", sa.Text(), nullable=False),
        sa.Column("pdf_url", sa.Text()),
        sa.Column("code_urls", ARR, nullable=False, server_default="{}"),
        sa.Column("project_url", sa.Text()),
        sa.Column("citation_count", sa.Integer()),
        sa.Column("citation_source", sa.Text()),
        sa.Column("published_at", TS),
        sa.Column("source_updated_at", TS),
        sa.Column("discovered_at", TS, nullable=False, server_default=sa.func.now()),
        sa.Column("last_checked_at", TS),
        sa.Column("source", sa.Text(), nullable=False, server_default="arxiv"),
        sa.Column("search_text", sa.Text(), nullable=False, server_default=""),
        sa.Column("search_vector", postgresql.TSVECTOR(), TSV),
    )
    op.create_index("ix_papers_published", "research_papers", ["published_at"])
    op.create_index("ix_papers_topics", "research_papers", ["topics"], postgresql_using="gin")
    op.create_index("ix_papers_authors", "research_papers", ["authors"], postgresql_using="gin")
    op.create_index("ix_papers_search", "research_papers", ["search_vector"], postgresql_using="gin")

    op.create_table(
        "catalogue_releases",
        _id(),
        sa.Column("resource_id", UUID, sa.ForeignKey("catalogue_resources.id", ondelete="CASCADE"), nullable=False),
        sa.Column("tag", sa.Text(), nullable=False),
        sa.Column("title", sa.Text()),
        sa.Column("notes", sa.Text()),
        sa.Column("url", sa.Text()),
        sa.Column("kind", sa.Text(), nullable=False, server_default="release"),
        sa.Column("source", sa.Text(), nullable=False),
        sa.Column("flags", ARR, nullable=False, server_default="{}"),
        sa.Column("published_at", TS),
        sa.Column("discovered_at", TS, nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("resource_id", "source", "tag", name="uq_catalogue_release"),
        sa.CheckConstraint("kind IN ('release','prerelease')", name="ck_catalogue_release_kind"),
    )
    op.create_index("ix_catalogue_release_time", "catalogue_releases", ["published_at"])
    op.create_index("ix_catalogue_release_resource", "catalogue_releases", ["resource_id", "published_at"])

    op.create_table(
        "catalogue_metric_snapshots",
        _id(),
        sa.Column("resource_id", UUID, sa.ForeignKey("catalogue_resources.id", ondelete="CASCADE"), nullable=False),
        sa.Column("metric", sa.Text(), nullable=False),
        sa.Column("value", sa.BigInteger(), nullable=False),
        sa.Column("day", sa.Text(), nullable=False),
        sa.Column("taken_at", TS, nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("resource_id", "metric", "day", name="uq_metric_snapshot_day"),
    )
    op.create_index("ix_metric_snapshot_metric_time", "catalogue_metric_snapshots", ["metric", "taken_at"])

    op.create_table(
        "prompts",
        _id(),
        sa.Column("slug", sa.Text(), nullable=False, unique=True),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("description", sa.Text(), nullable=False, server_default=""),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("category", sa.Text(), nullable=False),
        sa.Column("tags", ARR, nullable=False, server_default="{}"),
        sa.Column("variables", ARR, nullable=False, server_default="{}"),
        sa.Column("output_format", sa.Text()),
        sa.Column("stated_models", ARR, nullable=False, server_default="{}"),
        sa.Column("language", sa.Text(), nullable=False, server_default="en"),
        sa.Column("complexity", sa.Text(), nullable=False, server_default="basic"),
        sa.Column("example_input", sa.Text()),
        sa.Column("example_output", sa.Text()),
        sa.Column("usage", sa.Text()),
        sa.Column("limitations", sa.Text()),
        sa.Column("license", sa.Text(), nullable=False, server_default="CC0-1.0"),
        sa.Column("author", sa.Text(), nullable=False),
        sa.Column("source_url", sa.Text()),
        sa.Column("forked_from", sa.Text()),
        sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("status", sa.Text(), nullable=False, server_default="pending"),
        sa.Column("reports", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("created_at", TS, nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", TS, nullable=False, server_default=sa.func.now()),
        sa.Column("search_text", sa.Text(), nullable=False, server_default=""),
        sa.Column("search_vector", postgresql.TSVECTOR(), TSV),
        sa.CheckConstraint("status IN ('pending','published','rejected','withdrawn')", name="ck_prompt_status"),
        sa.CheckConstraint("complexity IN ('basic','intermediate','advanced')", name="ck_prompt_complexity"),
    )
    op.create_index("ix_prompts_category", "prompts", ["category", "status"])
    op.create_index("ix_prompts_search", "prompts", ["search_vector"], postgresql_using="gin")
    op.create_table(
        "prompt_versions",
        _id(),
        sa.Column("prompt_id", UUID, sa.ForeignKey("prompts.id", ondelete="CASCADE"), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("note", sa.Text()),
        sa.Column("created_at", TS, nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("prompt_id", "version", name="uq_prompt_version"),
    )

    op.create_table(
        "hackathons",
        _id(),
        sa.Column("slug", sa.Text(), nullable=False, unique=True),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("organizer", sa.Text(), nullable=False),
        sa.Column("organizer_type", sa.Text()),
        sa.Column("description", sa.Text(), nullable=False, server_default=""),
        sa.Column("url", sa.Text(), nullable=False),
        sa.Column("registration_url", sa.Text()),
        sa.Column("format", sa.Text(), nullable=False, server_default="online"),
        sa.Column("city", sa.Text()),
        sa.Column("country", sa.Text()),
        sa.Column("starts_at", TS),
        sa.Column("ends_at", TS),
        sa.Column("registration_deadline", TS),
        sa.Column("submission_deadline", TS),
        sa.Column("themes", ARR, nullable=False, server_default="{}"),
        sa.Column("technologies", ARR, nullable=False, server_default="{}"),
        sa.Column("prize", sa.Text()),
        sa.Column("prize_usd", sa.BigInteger()),
        sa.Column("eligibility", sa.Text()),
        sa.Column("team_size", sa.Text()),
        sa.Column("students", sa.Boolean()),
        sa.Column("individuals", sa.Boolean()),
        sa.Column("beginner_friendly", sa.Boolean()),
        sa.Column("free", sa.Boolean()),
        sa.Column("details", postgresql.JSONB(), nullable=False, server_default="{}"),
        sa.Column("cancelled", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("status", sa.Text(), nullable=False, server_default="pending"),
        sa.Column("source", sa.Text(), nullable=False, server_default="community"),
        sa.Column("source_id", sa.Text()),
        sa.Column("discovered_at", TS, nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", TS, nullable=False, server_default=sa.func.now()),
        sa.Column("last_checked_at", TS),
        sa.CheckConstraint("format IN ('online','offline','hybrid')", name="ck_hackathon_format"),
        sa.CheckConstraint("status IN ('pending','published','rejected')", name="ck_hackathon_status"),
        sa.UniqueConstraint("source", "source_id", name="uq_hackathon_source"),
    )
    op.create_index("ix_hackathons_dates", "hackathons", ["status", "ends_at"])


def downgrade() -> None:
    op.drop_table("hackathons")
    op.drop_table("prompt_versions")
    op.drop_table("prompts")
    op.drop_table("catalogue_metric_snapshots")
    op.drop_table("catalogue_releases")
    op.drop_table("research_papers")
