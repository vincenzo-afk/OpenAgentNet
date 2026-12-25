"""The public half of the key a profile receives messages with.

Revision ID: 032
Revises: 031
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "032"
down_revision: Union[str, None] = "031"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("profiles", sa.Column("chat_key", sa.Text()))


def downgrade() -> None:
    op.drop_column("profiles", "chat_key")
