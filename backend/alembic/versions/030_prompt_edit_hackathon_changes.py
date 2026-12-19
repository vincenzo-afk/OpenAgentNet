"""Author edit tokens for submitted prompts and a change log for hackathons.

Revision ID: 030
Revises: 029
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "030"
down_revision: Union[str, None] = "029"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("prompts", sa.Column("edit_token_hash", sa.Text(), nullable=True))
    op.add_column("hackathons", sa.Column("changes", postgresql.JSONB(), nullable=False,
                                          server_default=sa.text("'[]'::jsonb")))


def downgrade() -> None:
    op.drop_column("hackathons", "changes")
    op.drop_column("prompts", "edit_token_hash")
