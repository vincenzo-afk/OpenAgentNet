"""Optional meaning-based search for the catalogue: one 768-dimension embedding per resource.

Revision ID: 022
Revises: 021
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from pgvector.sqlalchemy import Vector

revision: str = "022"
down_revision: Union[str, None] = "021"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")
    op.add_column("catalogue_resources", sa.Column("embedding", Vector(768), nullable=True))
    op.add_column("catalogue_resources", sa.Column("embedding_hash", sa.Text(), nullable=True))
    op.create_index(
        "ix_catalogue_embedding_hnsw",
        "catalogue_resources",
        ["embedding"],
        postgresql_using="hnsw",
        postgresql_ops={"embedding": "vector_cosine_ops"},
    )


def downgrade() -> None:
    op.drop_index("ix_catalogue_embedding_hnsw", table_name="catalogue_resources")
    op.drop_column("catalogue_resources", "embedding_hash")
    op.drop_column("catalogue_resources", "embedding")
