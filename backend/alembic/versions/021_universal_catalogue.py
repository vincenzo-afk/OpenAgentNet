"""Universal AI resource catalogue: resources, relations, source records, submissions.

Revision ID: 021
Revises: 020
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "021"
down_revision: Union[str, None] = "020"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

UUID = postgresql.UUID(as_uuid=True)
JSONB = postgresql.JSONB
TEXT_ARRAY = postgresql.ARRAY(sa.Text)
TS = sa.DateTime(timezone=True)


def upgrade() -> None:
    # Trigram matching gives typo-tolerant name search ("lama" -> "llama").
    op.execute("CREATE EXTENSION IF NOT EXISTS pg_trgm")

    op.create_table(
        "catalogue_resources",
        sa.Column("id", UUID, primary_key=True),
        sa.Column("slug", sa.Text, nullable=False, unique=True),
        sa.Column("name", sa.Text, nullable=False),
        sa.Column("resource_type", sa.Text, nullable=False),
        sa.Column("categories", TEXT_ARRAY, nullable=False, server_default="{}"),
        sa.Column("subcategories", TEXT_ARRAY, nullable=False, server_default="{}"),
        sa.Column("summary", sa.Text, nullable=False, server_default=""),
        sa.Column("description", sa.Text),
        sa.Column("publisher", sa.Text),
        sa.Column("website_url", sa.Text),
        sa.Column("repo_url", sa.Text),
        sa.Column("docs_url", sa.Text),
        sa.Column("api_url", sa.Text),
        sa.Column("download_url", sa.Text),
        sa.Column("package", JSONB, nullable=False, server_default="{}"),
        sa.Column("install", sa.Text),
        sa.Column("version", sa.Text),
        sa.Column("license", sa.Text),
        sa.Column("license_class", sa.Text, nullable=False, server_default="unknown"),
        sa.Column("pricing", sa.Text, nullable=False, server_default="unknown"),
        sa.Column("maintenance_status", sa.Text, nullable=False, server_default="unknown"),
        sa.Column("tags", TEXT_ARRAY, nullable=False, server_default="{}"),
        sa.Column("attributes", JSONB, nullable=False, server_default="{}"),
        sa.Column("information_status", sa.Text, nullable=False, server_default="unverified"),
        sa.Column("source", sa.Text, nullable=False, server_default="editorial"),
        sa.Column("source_id", sa.Text),
        sa.Column("source_url", sa.Text),
        sa.Column("verification", JSONB, nullable=False, server_default="{}"),
        sa.Column("network_agent_id", UUID, sa.ForeignKey("agents.id", ondelete="SET NULL")),
        sa.Column("popularity", sa.BigInteger, nullable=False, server_default="0"),
        sa.Column("released_at", TS),
        sa.Column("created_at", TS, nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", TS, nullable=False, server_default=sa.func.now()),
        sa.Column("last_checked_at", TS),
        sa.Column("hidden", sa.Boolean, nullable=False, server_default=sa.false()),
        sa.Column("search_text", sa.Text, nullable=False, server_default=""),
        sa.Column(
            "search_vector",
            postgresql.TSVECTOR,
            sa.Computed("to_tsvector('english'::regconfig, search_text)", persisted=True),
        ),
        sa.CheckConstraint(
            "license_class IN ('open-source','open-weight','source-available','proprietary','unknown')",
            name="ck_catalogue_license_class",
        ),
        sa.CheckConstraint(
            "pricing IN ('free','freemium','paid','usage-based','unknown')", name="ck_catalogue_pricing"
        ),
        sa.CheckConstraint(
            "information_status IN ('official','extracted','community','verified','unverified')",
            name="ck_catalogue_information_status",
        ),
        sa.UniqueConstraint("source", "source_id", name="uq_catalogue_source_id"),
    )
    op.create_index("ix_catalogue_categories", "catalogue_resources", ["categories"], postgresql_using="gin")
    op.create_index("ix_catalogue_attributes", "catalogue_resources", ["attributes"], postgresql_using="gin")
    op.create_index("ix_catalogue_search", "catalogue_resources", ["search_vector"], postgresql_using="gin")
    op.execute("CREATE INDEX ix_catalogue_name_trgm ON catalogue_resources USING gin (name gin_trgm_ops)")
    op.create_index("ix_catalogue_type_updated", "catalogue_resources", ["resource_type", "updated_at"])
    op.create_index("ix_catalogue_repo", "catalogue_resources", ["repo_url"])

    op.create_table(
        "catalogue_relations",
        sa.Column("id", UUID, primary_key=True),
        sa.Column("from_id", UUID, sa.ForeignKey("catalogue_resources.id", ondelete="CASCADE"), nullable=False),
        sa.Column("to_id", UUID, sa.ForeignKey("catalogue_resources.id", ondelete="CASCADE"), nullable=False),
        sa.Column("relation", sa.Text, nullable=False),
        sa.Column("evidence_url", sa.Text),
        sa.Column("source", sa.Text, nullable=False, server_default="editorial"),
        sa.Column("created_at", TS, nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("from_id", "to_id", "relation", name="uq_catalogue_relation"),
        sa.CheckConstraint("from_id <> to_id", name="ck_catalogue_relation_not_self"),
    )
    op.create_index("ix_catalogue_relation_to", "catalogue_relations", ["to_id"])

    op.create_table(
        "catalogue_source_records",
        sa.Column("id", UUID, primary_key=True),
        sa.Column(
            "resource_id", UUID, sa.ForeignKey("catalogue_resources.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column("source", sa.Text, nullable=False),
        sa.Column("source_id", sa.Text, nullable=False),
        sa.Column("source_url", sa.Text),
        sa.Column("fields", JSONB, nullable=False, server_default="{}"),
        sa.Column("content_hash", sa.Text, nullable=False),
        sa.Column("fetched_at", TS, nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("resource_id", "source", "source_id", name="uq_catalogue_source_record"),
    )

    op.create_table(
        "catalogue_submissions",
        sa.Column("id", UUID, primary_key=True),
        sa.Column("kind", sa.Text, nullable=False),
        sa.Column("resource_slug", sa.Text),
        sa.Column("payload", JSONB, nullable=False),
        sa.Column("note", sa.Text),
        sa.Column("status", sa.Text, nullable=False, server_default="pending"),
        sa.Column("created_at", TS, nullable=False, server_default=sa.func.now()),
        sa.Column("reviewed_at", TS),
        sa.CheckConstraint("kind IN ('new','correction','duplicate','claim')", name="ck_catalogue_submission_kind"),
        sa.CheckConstraint("status IN ('pending','accepted','rejected')", name="ck_catalogue_submission_status"),
    )
    op.create_index("ix_catalogue_submission_status", "catalogue_submissions", ["status", "created_at"])


def downgrade() -> None:
    op.drop_table("catalogue_submissions")
    op.drop_table("catalogue_source_records")
    op.drop_table("catalogue_relations")
    op.drop_table("catalogue_resources")
