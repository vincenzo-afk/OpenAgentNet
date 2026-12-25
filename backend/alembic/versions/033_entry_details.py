"""Longer text for what people publish.

Revision ID: 033
Revises: 032
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "033"
down_revision: Union[str, None] = "032"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("profile_entries", sa.Column("details", sa.Text(), nullable=False, server_default=""))


def downgrade() -> None:
    op.drop_column("profile_entries", "details")
