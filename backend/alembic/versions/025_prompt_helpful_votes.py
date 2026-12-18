"""Anonymous 'helpful' votes on prompts.

Revision ID: 025
Revises: 024
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "025"
down_revision: Union[str, None] = "024"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("prompts", sa.Column("helpful", sa.Integer(), nullable=False, server_default="0"))


def downgrade() -> None:
    op.drop_column("prompts", "helpful")
