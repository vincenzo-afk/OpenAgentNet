"""Shared request counts for servers that run in several copies without Redis.

Revision ID: 037
Revises: 036
"""

from typing import Sequence, Union

from alembic import op

revision: str = "037"
down_revision: Union[str, None] = "036"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute("""CREATE TABLE request_counts (
    key TEXT NOT NULL,
    count INTEGER NOT NULL,
    ends_at TIMESTAMP WITH TIME ZONE NOT NULL,
    PRIMARY KEY (key)
)""")
    op.execute("CREATE INDEX ix_request_counts_ends_at ON request_counts (ends_at)")
    op.execute("ALTER TABLE request_counts ENABLE ROW LEVEL SECURITY")
    op.execute("""DO $$ BEGIN
    EXECUTE format('CREATE POLICY only_the_server ON request_counts USING (pg_has_role(current_user, %L, ''MEMBER''))', current_user);
END $$""")


def downgrade() -> None:
    op.execute("DROP TABLE request_counts")
