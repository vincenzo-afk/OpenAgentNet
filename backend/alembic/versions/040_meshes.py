"""Meshes: people who joined by one link, whose computers may all ask each other.

Revision ID: 040
Revises: 039
"""

from typing import Sequence, Union

from alembic import op

revision: str = "040"
down_revision: Union[str, None] = "039"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute("""CREATE TABLE meshes (
    id UUID NOT NULL,
    name TEXT NOT NULL,
    owner TEXT NOT NULL,
    code TEXT NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE NOT NULL,
    PRIMARY KEY (id),
    FOREIGN KEY(owner) REFERENCES profiles (handle) ON DELETE CASCADE,
    UNIQUE (code)
)""")
    op.execute("CREATE INDEX ix_meshes_owner ON meshes (owner)")
    op.execute("""CREATE TABLE mesh_members (
    mesh_id UUID NOT NULL,
    handle TEXT NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE NOT NULL,
    PRIMARY KEY (mesh_id, handle),
    FOREIGN KEY(mesh_id) REFERENCES meshes (id) ON DELETE CASCADE,
    FOREIGN KEY(handle) REFERENCES profiles (handle) ON DELETE CASCADE
)""")
    op.execute("CREATE INDEX ix_mesh_members_handle ON mesh_members (handle)")
    for table in ("meshes", "mesh_members"):
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"""DO $$ BEGIN
    EXECUTE format('CREATE POLICY only_the_server ON {table} USING (pg_has_role(current_user, %L, ''MEMBER''))', current_user);
END $$""")


def downgrade() -> None:
    op.execute("DROP TABLE mesh_members")
    op.execute("DROP TABLE meshes")
