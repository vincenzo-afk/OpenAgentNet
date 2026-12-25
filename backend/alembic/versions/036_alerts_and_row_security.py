"""Emails about approvals and incidents, and private tables closed to every other database account.

Revision ID: 036
Revises: 035
"""

from typing import Sequence, Union

from alembic import op

revision: str = "036"
down_revision: Union[str, None] = "035"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

# What is about somebody, or decides what somebody may do. The catalogue, papers and scores are public anyway.
PRIVATE = (
    "access_grants", "agent_security", "api_keys", "approval_requests", "audit_events", "delegation_grants", "intel_subscribers", "memory_objects", "memory_permissions",
    "memory_versions", "negotiation_rounds", "negotiations", "policy_versions", "profiles", "push_subscriptions", "revoked_tokens", "security_alerts", "security_chains",
    "security_events", "security_incidents", "task_contracts", "task_privacy_proofs", "task_stream_chunks", "tasks", "workspace_members", "workspaces",
)


def upgrade() -> None:
    op.execute("""CREATE TABLE security_alerts (
    handle TEXT NOT NULL,
    email TEXT NOT NULL,
    approvals BOOLEAN NOT NULL,
    incidents BOOLEAN NOT NULL,
    code_hash TEXT,
    tries INTEGER NOT NULL,
    asked_at TIMESTAMP WITH TIME ZONE,
    confirmed_at TIMESTAMP WITH TIME ZONE,
    sent_at TIMESTAMP WITH TIME ZONE NOT NULL,
    PRIMARY KEY (handle),
    FOREIGN KEY(handle) REFERENCES profiles (handle) ON DELETE CASCADE
)""")
    # The account that owns the tables is the server's and is not held back. Another one sees no row, even after a GRANT,
    # unless it was made a member of the server's.
    for table in PRIVATE:
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"""DO $$ BEGIN
    EXECUTE format('CREATE POLICY only_the_server ON {table} USING (pg_has_role(current_user, %L, ''MEMBER''))', current_user);
END $$""")


def downgrade() -> None:
    for table in PRIVATE:
        op.execute(f"DROP POLICY only_the_server ON {table}")
        op.execute(f"ALTER TABLE {table} DISABLE ROW LEVEL SECURITY")
    op.execute("DROP TABLE security_alerts")
