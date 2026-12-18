"""Digest sections chosen per account.

Revision ID: 027
Revises: 026
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "027"
down_revision: Union[str, None] = "026"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("intel_subscribers", sa.Column("notify", postgresql.JSONB(), nullable=True))


def downgrade() -> None:
    op.drop_column("intel_subscribers", "notify")
