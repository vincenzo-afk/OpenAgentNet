"""Ownership, workspaces, policies, delegations, approvals, incidents and the security record.

Existing agents stay open and normal. An agent gets an owner only where that was already proven, by a network
agent linked to a profile.

Revision ID: 035
Revises: 034
"""
from typing import Sequence, Union

from alembic import op

revision: str = "035"
down_revision: Union[str, None] = "034"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

TABLES = (
    """CREATE TABLE workspaces (
    id UUID NOT NULL,
    name TEXT NOT NULL,
    owner_handle TEXT NOT NULL,
    policy JSONB NOT NULL,
    policy_version INTEGER NOT NULL,
    isolated BOOLEAN NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE NOT NULL,
    PRIMARY KEY (id),
    CONSTRAINT uq_workspaces_owner_name UNIQUE (owner_handle, name),
    FOREIGN KEY(owner_handle) REFERENCES profiles (handle) ON DELETE CASCADE
)""",
    """CREATE TABLE workspace_members (
    workspace_id UUID NOT NULL,
    handle TEXT NOT NULL,
    role TEXT NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE NOT NULL,
    PRIMARY KEY (workspace_id, handle),
    CONSTRAINT check_workspace_role CHECK (role IN ('owner', 'admin', 'operator', 'collaborator', 'observer')),
    FOREIGN KEY(workspace_id) REFERENCES workspaces (id) ON DELETE CASCADE,
    FOREIGN KEY(handle) REFERENCES profiles (handle) ON DELETE CASCADE
)""",
    """CREATE INDEX ix_workspace_members_handle ON workspace_members (handle)""",
    """CREATE TABLE policy_versions (
    workspace_id UUID NOT NULL,
    version INTEGER NOT NULL,
    document JSONB NOT NULL,
    changed_by TEXT NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE NOT NULL,
    PRIMARY KEY (workspace_id, version),
    FOREIGN KEY(workspace_id) REFERENCES workspaces (id) ON DELETE CASCADE
)""",
    """CREATE TABLE agent_security (
    agent_id UUID NOT NULL,
    owner_handle TEXT,
    workspace_id UUID,
    access TEXT NOT NULL,
    capabilities JSONB,
    discoverable BOOLEAN NOT NULL,
    state TEXT NOT NULL,
    state_by TEXT,
    state_reason TEXT,
    state_at TIMESTAMP WITH TIME ZONE,
    tokens_after TIMESTAMP WITH TIME ZONE,
    updated_at TIMESTAMP WITH TIME ZONE NOT NULL,
    PRIMARY KEY (agent_id),
    CONSTRAINT check_agent_access CHECK (access IN ('open', 'approved', 'workspace')),
    CONSTRAINT check_agent_state CHECK (state IN ('NORMAL', 'UNDER_REVIEW', 'RESTRICTED', 'QUARANTINED', 'BLOCKED', 'SUSPENDED')),
    FOREIGN KEY(agent_id) REFERENCES agents (id) ON DELETE CASCADE,
    FOREIGN KEY(owner_handle) REFERENCES profiles (handle) ON DELETE SET NULL,
    FOREIGN KEY(workspace_id) REFERENCES workspaces (id) ON DELETE SET NULL
)""",
    """CREATE INDEX ix_agent_security_owner ON agent_security (owner_handle)""",
    """CREATE INDEX ix_agent_security_workspace ON agent_security (workspace_id)""",
    """CREATE TABLE revoked_tokens (
    jti TEXT NOT NULL,
    expires_at TIMESTAMP WITH TIME ZONE NOT NULL,
    PRIMARY KEY (jti)
)""",
    """CREATE INDEX ix_revoked_tokens_expires_at ON revoked_tokens (expires_at)""",
    """CREATE TABLE access_grants (
    id UUID NOT NULL,
    agent_id UUID NOT NULL,
    grantee_id UUID NOT NULL,
    capabilities JSONB,
    granted_by TEXT NOT NULL,
    expires_at TIMESTAMP WITH TIME ZONE,
    revoked_at TIMESTAMP WITH TIME ZONE,
    created_at TIMESTAMP WITH TIME ZONE NOT NULL,
    PRIMARY KEY (id),
    FOREIGN KEY(agent_id) REFERENCES agents (id) ON DELETE CASCADE,
    FOREIGN KEY(grantee_id) REFERENCES agents (id) ON DELETE CASCADE
)""",
    """CREATE INDEX ix_access_grants_pair ON access_grants (agent_id, grantee_id)""",
    """CREATE TABLE delegation_grants (
    id UUID NOT NULL,
    parent_id UUID,
    root_id UUID NOT NULL,
    from_id UUID NOT NULL,
    to_id UUID NOT NULL,
    task_id UUID,
    capabilities JSONB NOT NULL,
    targets JSONB,
    depth INTEGER NOT NULL,
    max_depth INTEGER NOT NULL,
    needs_approval BOOLEAN NOT NULL,
    expires_at TIMESTAMP WITH TIME ZONE NOT NULL,
    revoked_at TIMESTAMP WITH TIME ZONE,
    signature TEXT NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE NOT NULL,
    PRIMARY KEY (id),
    FOREIGN KEY(parent_id) REFERENCES delegation_grants (id) ON DELETE CASCADE,
    FOREIGN KEY(root_id) REFERENCES agents (id) ON DELETE CASCADE,
    FOREIGN KEY(from_id) REFERENCES agents (id) ON DELETE CASCADE,
    FOREIGN KEY(to_id) REFERENCES agents (id) ON DELETE CASCADE
)""",
    """CREATE INDEX ix_delegation_grants_from ON delegation_grants (from_id)""",
    """CREATE INDEX ix_delegation_grants_parent ON delegation_grants (parent_id)""",
    """CREATE INDEX ix_delegation_grants_to ON delegation_grants (to_id)""",
    """CREATE TABLE approval_requests (
    id UUID NOT NULL,
    handle TEXT NOT NULL,
    workspace_id UUID,
    agent_id UUID NOT NULL,
    target_id UUID,
    operation TEXT NOT NULL,
    subject TEXT NOT NULL,
    digest TEXT NOT NULL,
    reason TEXT NOT NULL,
    status TEXT NOT NULL,
    decided_by TEXT,
    decided_at TIMESTAMP WITH TIME ZONE,
    used_at TIMESTAMP WITH TIME ZONE,
    expires_at TIMESTAMP WITH TIME ZONE NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE NOT NULL,
    PRIMARY KEY (id),
    CONSTRAINT check_approval_status CHECK (status IN ('pending', 'approved', 'denied')),
    FOREIGN KEY(handle) REFERENCES profiles (handle) ON DELETE CASCADE,
    FOREIGN KEY(workspace_id) REFERENCES workspaces (id) ON DELETE CASCADE,
    FOREIGN KEY(agent_id) REFERENCES agents (id) ON DELETE CASCADE,
    FOREIGN KEY(target_id) REFERENCES agents (id) ON DELETE CASCADE
)""",
    """CREATE INDEX ix_approval_requests_agent ON approval_requests (agent_id, digest)""",
    """CREATE INDEX ix_approval_requests_handle ON approval_requests (handle, status)""",
    """CREATE TABLE security_events (
    id UUID NOT NULL,
    chain TEXT NOT NULL,
    seq BIGINT NOT NULL,
    at TIMESTAMP WITH TIME ZONE NOT NULL,
    actor_type TEXT NOT NULL,
    actor TEXT NOT NULL,
    handle TEXT,
    workspace_id TEXT,
    target TEXT,
    target_handle TEXT,
    operation TEXT NOT NULL,
    subject TEXT NOT NULL,
    decision TEXT NOT NULL,
    risk TEXT NOT NULL,
    code TEXT NOT NULL,
    reason TEXT NOT NULL,
    policy_version TEXT NOT NULL,
    request_id TEXT,
    task_id TEXT,
    delegation_id TEXT,
    detail JSONB NOT NULL,
    prev_hash TEXT NOT NULL,
    hash TEXT NOT NULL,
    PRIMARY KEY (id),
    CONSTRAINT uq_security_events_chain UNIQUE (chain, seq)
)""",
    """CREATE INDEX ix_security_events_actor ON security_events (actor, at)""",
    """CREATE INDEX ix_security_events_at ON security_events (at)""",
    """CREATE INDEX ix_security_events_handle ON security_events (handle, at)""",
    """CREATE INDEX ix_security_events_target_handle ON security_events (target_handle, at)""",
    """CREATE INDEX ix_security_events_workspace ON security_events (workspace_id, at)""",
    """CREATE TABLE security_chains (
    chain TEXT NOT NULL,
    seq BIGINT NOT NULL,
    hash TEXT NOT NULL,
    first_seq BIGINT NOT NULL,
    first_prev TEXT NOT NULL,
    PRIMARY KEY (chain)
)""",
    """CREATE TABLE security_incidents (
    id UUID NOT NULL,
    title TEXT NOT NULL,
    severity TEXT NOT NULL,
    status TEXT NOT NULL,
    agent_id UUID,
    handle TEXT,
    workspace_id UUID,
    timeline JSONB NOT NULL,
    resolution TEXT,
    created_at TIMESTAMP WITH TIME ZONE NOT NULL,
    resolved_at TIMESTAMP WITH TIME ZONE,
    PRIMARY KEY (id),
    CONSTRAINT check_incident_status CHECK (status IN ('open', 'appealed', 'resolved')),
    FOREIGN KEY(agent_id) REFERENCES agents (id) ON DELETE SET NULL,
    FOREIGN KEY(workspace_id) REFERENCES workspaces (id) ON DELETE SET NULL
)""",
    """CREATE INDEX ix_security_incidents_agent ON security_incidents (agent_id)""",
    """CREATE INDEX ix_security_incidents_handle ON security_incidents (handle, created_at)""",
    """CREATE TABLE memory_versions (
    memory_id UUID NOT NULL,
    version INTEGER NOT NULL,
    data JSONB NOT NULL,
    origin TEXT NOT NULL,
    trust TEXT NOT NULL,
    source_agent_id UUID,
    created_at TIMESTAMP WITH TIME ZONE NOT NULL,
    PRIMARY KEY (memory_id, version),
    FOREIGN KEY(memory_id) REFERENCES memory_objects (id) ON DELETE CASCADE
)""",
)
ADDED = (
    "ALTER TABLE profiles ADD COLUMN suspended BOOLEAN NOT NULL DEFAULT false",
    "ALTER TABLE tasks ADD COLUMN security JSONB",
    "ALTER TABLE memory_objects ADD COLUMN origin TEXT NOT NULL DEFAULT 'agent', ADD COLUMN trust TEXT NOT NULL DEFAULT 'own',"
    " ADD COLUMN source_agent_id UUID, ADD COLUMN verified_by TEXT,"
    " ADD CONSTRAINT check_memory_trust CHECK (trust IN ('own', 'unverified', 'pending', 'verified', 'rejected'))",
    # Ownership that was proven before this version is kept. "open" is what every agent was until now.
    "INSERT INTO agent_security (agent_id, owner_handle, access, discoverable, state, updated_at)"
    " SELECT agent_id, handle, 'open', true, 'NORMAL', now() FROM profile_entries WHERE agent_id IS NOT NULL",
    # The record is only added to. Removing old rows needs the switch that app/security/events.py sets.
    """CREATE FUNCTION security_events_fixed() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP = 'DELETE' AND current_setting('oan.retention', true) = 'on' THEN
        RETURN OLD;
    END IF;
    RAISE EXCEPTION 'security events cannot be changed';
END $$""",
    "CREATE TRIGGER security_events_fixed BEFORE UPDATE OR DELETE ON security_events FOR EACH ROW EXECUTE FUNCTION security_events_fixed()",
)


def upgrade() -> None:
    for statement in (*TABLES, *ADDED):
        op.execute(statement)


def downgrade() -> None:
    op.execute("ALTER TABLE memory_objects DROP CONSTRAINT check_memory_trust, DROP COLUMN origin, DROP COLUMN trust,"
               " DROP COLUMN source_agent_id, DROP COLUMN verified_by")
    op.execute("ALTER TABLE tasks DROP COLUMN security")
    op.execute("ALTER TABLE profiles DROP COLUMN suspended")
    for table in ("memory_versions", "security_incidents", "security_chains", "security_events", "approval_requests", "delegation_grants",
                  "access_grants", "revoked_tokens", "agent_security", "policy_versions", "workspace_members", "workspaces"):
        op.execute(f"DROP TABLE {table}")
    op.execute("DROP FUNCTION security_events_fixed()")
