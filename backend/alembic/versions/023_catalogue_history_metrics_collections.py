"""Catalogue version history, anonymous search metrics, community collections.

Revision ID: 023
Revises: 022
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "023"
down_revision: Union[str, None] = "022"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

UUID = postgresql.UUID(as_uuid=True)
TS = sa.DateTime(timezone=True)


def upgrade() -> None:
    op.create_table(
        "catalogue_versions",
        sa.Column("id", UUID, primary_key=True),
        sa.Column("resource_id", UUID, sa.ForeignKey("catalogue_resources.id", ondelete="CASCADE"), nullable=False),
        sa.Column("version", sa.Text(), nullable=False),
        sa.Column("source", sa.Text(), nullable=False),
        sa.Column("seen_at", TS, nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("resource_id", "version", name="uq_catalogue_version"),
    )
    op.create_index("ix_catalogue_version_resource", "catalogue_versions", ["resource_id", "seen_at"])
    op.create_table(
        "catalogue_search_events",
        sa.Column("id", UUID, primary_key=True),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("query", sa.Text()),
        sa.Column("category", sa.Text()),
        sa.Column("total", sa.BigInteger()),
        sa.Column("slug", sa.Text()),
        sa.Column("created_at", TS, nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("kind IN ('search','click')", name="ck_catalogue_search_event_kind"),
    )
    op.create_index("ix_catalogue_search_event_time", "catalogue_search_events", ["created_at"])
    op.create_table(
        "catalogue_collections",
        sa.Column("id", UUID, primary_key=True),
        sa.Column("slug", sa.Text(), nullable=False, unique=True),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("summary", sa.Text(), nullable=False, server_default=""),
        sa.Column("resource_slugs", postgresql.ARRAY(sa.Text()), nullable=False, server_default="{}"),
        sa.Column("curator", sa.Text()),
        sa.Column("created_at", TS, nullable=False, server_default=sa.func.now()),
    )
    op.drop_constraint("ck_catalogue_submission_kind", "catalogue_submissions", type_="check")
    op.create_check_constraint(
        "ck_catalogue_submission_kind", "catalogue_submissions",
        "kind IN ('new','correction','duplicate','claim','collection')",
    )


def downgrade() -> None:
    op.execute("DELETE FROM catalogue_submissions WHERE kind = 'collection'")
    op.drop_constraint("ck_catalogue_submission_kind", "catalogue_submissions", type_="check")
    op.create_check_constraint(
        "ck_catalogue_submission_kind", "catalogue_submissions", "kind IN ('new','correction','duplicate','claim')"
    )
    op.drop_table("catalogue_collections")
    op.drop_index("ix_catalogue_search_event_time", table_name="catalogue_search_events")
    op.drop_table("catalogue_search_events")
    op.drop_index("ix_catalogue_version_resource", table_name="catalogue_versions")
    op.drop_table("catalogue_versions")
