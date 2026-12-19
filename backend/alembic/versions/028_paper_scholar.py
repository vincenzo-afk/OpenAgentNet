"""Semantic Scholar counts and references on research papers.

Revision ID: 028
Revises: 027
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "028"
down_revision: Union[str, None] = "027"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("research_papers", sa.Column("scholar", postgresql.JSONB(), nullable=True))
    op.create_index("ix_research_papers_scholar", "research_papers", ["scholar"], postgresql_using="gin",
                    postgresql_ops={"scholar": "jsonb_path_ops"})


def downgrade() -> None:
    op.drop_index("ix_research_papers_scholar", table_name="research_papers")
    op.drop_column("research_papers", "scholar")
