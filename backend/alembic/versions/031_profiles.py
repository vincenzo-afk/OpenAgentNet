"""Public profiles and what people publish on them.

Revision ID: 031
Revises: 030
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "031"
down_revision: Union[str, None] = "030"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_LIST = {"nullable": False, "server_default": sa.text("'[]'::jsonb")}
_WHEN = {"nullable": False, "server_default": sa.text("now()")}


def upgrade() -> None:
    op.create_table(
        "profiles",
        sa.Column("handle", sa.Text(), primary_key=True),
        sa.Column("key_hash", sa.Text(), nullable=False, unique=True),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("bio", sa.Text(), nullable=False, server_default=""),
        sa.Column("links", postgresql.JSONB(), **_LIST),
        sa.Column("interests", postgresql.JSONB(), **_LIST),
        sa.Column("hidden", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("reports", postgresql.JSONB(), **_LIST),
        sa.Column("created_at", sa.DateTime(timezone=True), **_WHEN),
    )
    op.create_index("ix_profiles_created", "profiles", ["created_at"])
    op.create_table(
        "profile_entries",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("handle", sa.Text(), sa.ForeignKey("profiles.handle", ondelete="CASCADE"), nullable=False),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("summary", sa.Text(), nullable=False),
        sa.Column("url", sa.Text()),
        sa.Column("repo", sa.Text()),
        sa.Column("tags", postgresql.JSONB(), **_LIST),
        sa.Column("agent_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("agents.id", ondelete="CASCADE"), unique=True),
        sa.Column("created_at", sa.DateTime(timezone=True), **_WHEN),
    )
    op.create_index("ix_profile_entries_handle", "profile_entries", ["handle", "created_at"])
    op.create_index("ix_profile_entries_created", "profile_entries", ["created_at"])


def downgrade() -> None:
    op.drop_table("profile_entries")
    op.drop_table("profiles")
