"""Published benchmark results for the Model Arena.

Revision ID: 034
Revises: 033
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision: str = "034"
down_revision: Union[str, None] = "033"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "arena_records",
        sa.Column("id", sa.Text(), primary_key=True),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("source", sa.Text(), nullable=False),
        sa.Column("track", sa.Text()),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("score", sa.Float()),
        sa.Column("doc", JSONB(), nullable=False),
        sa.Column("seen_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("gone_at", sa.DateTime(timezone=True)),
    )
    op.create_index("ix_arena_records_source", "arena_records", ["source", "gone_at"])
    op.create_index("ix_arena_records_track", "arena_records", ["track", "score"])
    op.create_table(
        "arena_runs",
        sa.Column("source", sa.Text(), primary_key=True),
        sa.Column("at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("ok_at", sa.DateTime(timezone=True)),
        sa.Column("count", sa.Integer()),
        sa.Column("error", sa.Text()),
    )


def downgrade() -> None:
    op.drop_table("arena_runs")
    op.drop_table("arena_records")
