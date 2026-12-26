"""Friends: two people who both said yes, so their computers may ask each other.

Revision ID: 039
Revises: 038
"""

from typing import Sequence, Union

from alembic import op

revision: str = "039"
down_revision: Union[str, None] = "038"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute("""CREATE TABLE friends (
    asker TEXT NOT NULL,
    other TEXT NOT NULL,
    accepted_at TIMESTAMP WITH TIME ZONE,
    created_at TIMESTAMP WITH TIME ZONE NOT NULL,
    PRIMARY KEY (asker, other),
    CONSTRAINT check_friends_two CHECK (asker <> other),
    FOREIGN KEY(asker) REFERENCES profiles (handle) ON DELETE CASCADE,
    FOREIGN KEY(other) REFERENCES profiles (handle) ON DELETE CASCADE
)""")
    op.execute("CREATE INDEX ix_friends_other ON friends (other)")
    op.execute("CREATE UNIQUE INDEX uq_friends_pair ON friends (LEAST(asker, other), GREATEST(asker, other))")
    op.execute("ALTER TABLE friends ENABLE ROW LEVEL SECURITY")
    op.execute("""DO $$ BEGIN
    EXECUTE format('CREATE POLICY only_the_server ON friends USING (pg_has_role(current_user, %L, ''MEMBER''))', current_user);
END $$""")


def downgrade() -> None:
    op.execute("DROP TABLE friends")
