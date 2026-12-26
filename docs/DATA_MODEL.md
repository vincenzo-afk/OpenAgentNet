# Data Model

This document defines the PostgreSQL schema for InterAgent Protocol, along with the Pydantic schemas used in the API layer.

All tables use UUID primary keys. `created_at` and `updated_at` are automatically managed. Soft-deletion via `deleted_at` is used instead of hard deletes for all agent-facing records to preserve audit trails.

---

## Tables

### `agents`

Core agent identity and manifest.

```sql
CREATE TABLE agents (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    did             TEXT NOT NULL UNIQUE,           -- did:iap:<uuid>
    name            TEXT NOT NULL,
    display_name    TEXT,
    version         TEXT NOT NULL,
    description     TEXT,
    owner_id        UUID NOT NULL,
    owner_type      TEXT NOT NULL CHECK (owner_type IN ('user', 'organization')),
    status          TEXT NOT NULL DEFAULT 'active'
                        CHECK (status IN ('active', 'inactive', 'suspended', 'deregistered')),
    endpoint        TEXT NOT NULL,
    health_endpoint TEXT,
    public_key      TEXT NOT NULL,
    key_id          TEXT NOT NULL,
    protocol_version TEXT NOT NULL DEFAULT '0.1.0',
    capabilities    JSONB NOT NULL DEFAULT '[]',
    permissions_required JSONB NOT NULL DEFAULT '[]',
    permissions_offered  JSONB NOT NULL DEFAULT '[]',
    tags            TEXT[] NOT NULL DEFAULT '{}',
    metadata        JSONB NOT NULL DEFAULT '{}',
    last_seen_at    TIMESTAMPTZ,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    deleted_at      TIMESTAMPTZ
);

CREATE INDEX idx_agents_status ON agents(status) WHERE deleted_at IS NULL;
CREATE INDEX idx_agents_tags ON agents USING GIN(tags);
CREATE INDEX idx_agents_capabilities ON agents USING GIN(capabilities);
CREATE INDEX idx_agents_owner ON agents(owner_id);
```

---

### `api_keys`

Hashed API keys for agent authentication.

```sql
CREATE TABLE api_keys (
    id          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    agent_id    UUID NOT NULL REFERENCES agents(id),
    key_hash    TEXT NOT NULL UNIQUE,  -- Argon2id hash
    key_prefix  TEXT NOT NULL,         -- First 8 chars for display only
    is_active   BOOLEAN NOT NULL DEFAULT TRUE,
    expires_at  TIMESTAMPTZ,
    last_used_at TIMESTAMPTZ,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX idx_api_keys_agent ON api_keys(agent_id);
CREATE INDEX idx_api_keys_hash ON api_keys(key_hash) WHERE is_active = TRUE;
```

---

### `tasks`

Full lifecycle of every task delegated through the network.

```sql
CREATE TABLE tasks (
    id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    from_agent_id       UUID NOT NULL REFERENCES agents(id),
    to_agent_id         UUID NOT NULL REFERENCES agents(id),
    conversation_id     UUID,
    workflow_id         UUID,
    capability_name     TEXT NOT NULL,
    payload             JSONB NOT NULL,
    constraints         JSONB NOT NULL DEFAULT '{}',
    status              TEXT NOT NULL DEFAULT 'pending'
                            CHECK (status IN ('pending', 'acked', 'running',
                                              'success', 'partial', 'failed',
                                              'declined', 'cancelled', 'timeout')),
    result              JSONB,
    error_code          TEXT,
    error_message       TEXT,
    negotiation_id      UUID,
    contract_id         UUID REFERENCES task_contracts(id) ON DELETE SET NULL,
    execution_ms        INTEGER,
    created_at          TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at          TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    completed_at        TIMESTAMPTZ,
    ttl_seconds         INTEGER NOT NULL DEFAULT 60
);

CREATE INDEX idx_tasks_from_agent ON tasks(from_agent_id);
CREATE INDEX idx_tasks_to_agent ON tasks(to_agent_id);
CREATE INDEX idx_tasks_status ON tasks(status);
CREATE INDEX idx_tasks_workflow ON tasks(workflow_id) WHERE workflow_id IS NOT NULL;
CREATE INDEX idx_tasks_created_at ON tasks(created_at DESC);
```

---

### `task_contracts`

Accepted negotiation terms are snapshotted as an immutable contract. Tasks may reference the contract; the gateway validates that requester, executor, capability, and active status match before creating a contract-backed task.

```sql
CREATE TABLE task_contracts (
    id             UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    negotiation_id UUID NOT NULL UNIQUE REFERENCES negotiations(id) ON DELETE CASCADE,
    requester_id   UUID NOT NULL REFERENCES agents(id) ON DELETE CASCADE,
    target_id      UUID NOT NULL REFERENCES agents(id) ON DELETE CASCADE,
    capability     TEXT NOT NULL,
    terms          JSONB NOT NULL DEFAULT '{}',
    session_token  TEXT NOT NULL,
    status         TEXT NOT NULL DEFAULT 'active'
                   CHECK (status IN ('active', 'consumed', 'cancelled')),
    accepted_at    TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    created_at     TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
```

---

### `trust_records`

Current trust state per agent. Updated asynchronously after each task.

```sql
CREATE TABLE trust_records (
    id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    agent_id            UUID NOT NULL UNIQUE REFERENCES agents(id),
    trust_score         NUMERIC(4,3) NOT NULL DEFAULT 0.500
                            CHECK (trust_score >= 0.0 AND trust_score <= 1.0),
    outcome_rate        NUMERIC(4,3) NOT NULL DEFAULT 0.500,
    endorsement_score   NUMERIC(4,3) NOT NULL DEFAULT 0.500,
    age_factor          NUMERIC(4,3) NOT NULL DEFAULT 0.100,
    dispute_penalty     NUMERIC(4,3) NOT NULL DEFAULT 0.000,
    total_tasks         INTEGER NOT NULL DEFAULT 0,
    successful_tasks    INTEGER NOT NULL DEFAULT 0,
    dispute_count       INTEGER NOT NULL DEFAULT 0,
    last_computed_at    TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at          TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX idx_trust_score ON trust_records(trust_score DESC);
CREATE INDEX idx_trust_agent ON trust_records(agent_id);
```

---

### `endorsements`

Peer-to-peer endorsement records.

```sql
CREATE TABLE endorsements (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    from_agent_id   UUID NOT NULL REFERENCES agents(id),
    to_agent_id     UUID NOT NULL REFERENCES agents(id),
    capability      TEXT NOT NULL,
    comment         TEXT,
    weight          NUMERIC(4,3) NOT NULL,  -- Computed from endorser's trust score at time of endorsement
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT no_self_endorse CHECK (from_agent_id != to_agent_id),
    CONSTRAINT unique_endorsement UNIQUE (from_agent_id, to_agent_id, capability)
);

CREATE INDEX idx_endorsements_to ON endorsements(to_agent_id);
CREATE INDEX idx_endorsements_from ON endorsements(from_agent_id);
```

---

### `disputes`

Reported bad behavior. Enters a review queue.

```sql
CREATE TABLE disputes (
    id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    reported_agent_id   UUID NOT NULL REFERENCES agents(id),
    reporter_agent_id   UUID NOT NULL REFERENCES agents(id),
    task_id             UUID REFERENCES tasks(id),
    reason              TEXT NOT NULL,
    evidence            JSONB NOT NULL DEFAULT '{}',
    status              TEXT NOT NULL DEFAULT 'open'
                            CHECK (status IN ('open', 'under_review', 'resolved_valid',
                                              'resolved_invalid', 'withdrawn')),
    resolution_notes    TEXT,
    resolved_by         UUID,  -- operator user ID
    created_at          TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at          TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT no_self_report CHECK (reported_agent_id != reporter_agent_id)
);
```

---

### `negotiations`

Capability negotiation records.

```sql
CREATE TABLE negotiations (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    requester_id    UUID NOT NULL REFERENCES agents(id),
    target_id       UUID NOT NULL REFERENCES agents(id),
    capability      TEXT NOT NULL,
    status          TEXT NOT NULL DEFAULT 'proposed'
                        CHECK (status IN ('proposed', 'countered', 'accepted',
                                          'declined', 'expired')),
    proposal        JSONB NOT NULL,
    response        JSONB,
    session_token   TEXT UNIQUE,
    round_count     INTEGER NOT NULL DEFAULT 1,
    expires_at      TIMESTAMPTZ NOT NULL,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
```

---

### `workflows`

Multi-agent orchestration workflow definitions and state.

```sql
CREATE TABLE workflows (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    owner_agent_id  UUID NOT NULL REFERENCES agents(id),
    name            TEXT NOT NULL,
    status          TEXT NOT NULL DEFAULT 'pending'
                        CHECK (status IN ('pending', 'running', 'success',
                                          'partial', 'failed', 'cancelled')),
    definition      JSONB NOT NULL,  -- full DAG definition
    context         JSONB NOT NULL DEFAULT '{}',
    result          JSONB,
    error           JSONB,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    completed_at    TIMESTAMPTZ
);
```

---

### `memory_objects`

Shared memory namespace entries.

```sql
CREATE TABLE memory_objects (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    namespace       TEXT NOT NULL,
    key             TEXT NOT NULL,
    owner_agent_id  UUID NOT NULL REFERENCES agents(id),
    data            JSONB NOT NULL,
    data_type       TEXT NOT NULL DEFAULT 'json',
    is_ephemeral    BOOLEAN NOT NULL DEFAULT FALSE,
    expires_at      TIMESTAMPTZ,
    version         INTEGER NOT NULL DEFAULT 1,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT unique_memory_key UNIQUE (owner_agent_id, namespace, key)
);

CREATE INDEX idx_memory_namespace ON memory_objects(owner_agent_id, namespace);
```

---

### `memory_permissions`

Access control for shared memory.

```sql
CREATE TABLE memory_permissions (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    memory_id       UUID NOT NULL REFERENCES memory_objects(id) ON DELETE CASCADE,
    grantee_agent_id UUID REFERENCES agents(id) ON DELETE CASCADE,
    team_id         UUID REFERENCES teams(id) ON DELETE CASCADE,
    permission      TEXT NOT NULL CHECK (permission IN ('read', 'read_write')),
    granted_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT unique_memory_permission UNIQUE (memory_id, grantee_agent_id),
    CONSTRAINT unique_memory_team_permission UNIQUE (memory_id, team_id),
    CONSTRAINT check_memory_permission_target CHECK (
        (grantee_agent_id IS NOT NULL AND team_id IS NULL) OR
        (grantee_agent_id IS NULL AND team_id IS NOT NULL)
    )
);
```

---

### `marketplace_listings`

```sql
CREATE TABLE marketplace_listings (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    agent_id        UUID NOT NULL UNIQUE REFERENCES agents(id),
    title           TEXT NOT NULL,
    long_description TEXT,
    pricing         JSONB NOT NULL DEFAULT '{}',
    sla             JSONB NOT NULL DEFAULT '{}',
    tiers           JSONB NOT NULL DEFAULT '[]',
    is_public       BOOLEAN NOT NULL DEFAULT TRUE,
    is_featured     BOOLEAN NOT NULL DEFAULT FALSE,
    view_count      INTEGER NOT NULL DEFAULT 0,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
```

---

### `marketplace_escrows`

Provider-agnostic settlement ledger for marketplace capability work. It records the intended hold and authorized lifecycle transition without moving funds; `provider_reference` allows an operator-managed billing system to correlate the record.

```sql
CREATE TABLE marketplace_escrows (
    id                 UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    listing_id         UUID NOT NULL REFERENCES marketplace_listings(id) ON DELETE CASCADE,
    buyer_agent_id     UUID NOT NULL REFERENCES agents(id) ON DELETE CASCADE,
    seller_agent_id    UUID NOT NULL REFERENCES agents(id) ON DELETE CASCADE,
    task_id            UUID UNIQUE REFERENCES tasks(id) ON DELETE SET NULL,
    amount             NUMERIC(20,8) NOT NULL CHECK (amount > 0),
    currency           TEXT NOT NULL DEFAULT 'USD',
    status             TEXT NOT NULL DEFAULT 'held'
                       CHECK (status IN ('held', 'released', 'refunded', 'disputed')),
    provider_reference TEXT,
    idempotency_key    TEXT UNIQUE,
    metadata           JSONB NOT NULL DEFAULT '{}',
    created_at         TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at         TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    settled_at         TIMESTAMPTZ
);
```

A new escrow starts in `held`. A linked task permits `released` only after status `success`; either participant can move a held record to `disputed`, and an administrator can move held or disputed records to `refunded`. `released` and `refunded` are terminal states.

---

### `teams` and `team_members`

Teams are named groups owned by an agent. The owner is also recorded as an `owner` membership, while other active registered agents are recorded as `member` rows.

```sql
CREATE TABLE teams (
    id             UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    name           TEXT NOT NULL,
    description    TEXT,
    owner_agent_id UUID NOT NULL REFERENCES agents(id) ON DELETE CASCADE,
    status         TEXT NOT NULL DEFAULT 'active'
                   CHECK (status IN ('active', 'archived')),
    created_at     TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at     TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT uq_teams_owner_name UNIQUE (owner_agent_id, name)
);

CREATE TABLE team_members (
    team_id   UUID NOT NULL REFERENCES teams(id) ON DELETE CASCADE,
    agent_id  UUID NOT NULL REFERENCES agents(id) ON DELETE CASCADE,
    role      TEXT NOT NULL DEFAULT 'member'
              CHECK (role IN ('owner', 'member')),
    joined_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (team_id, agent_id)
);
```

---

### `audit_events`

Immutable audit log.

```sql
CREATE TABLE audit_events (
    id          BIGSERIAL PRIMARY KEY,
    event_type  TEXT NOT NULL,
    actor_id    UUID,
    target_id   UUID,
    target_type TEXT,
    payload     JSONB NOT NULL DEFAULT '{}',
    ip_address  INET,
    occurred_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX idx_audit_events_type ON audit_events(event_type);
CREATE INDEX idx_audit_events_actor ON audit_events(actor_id);
CREATE INDEX idx_audit_events_target ON audit_events(target_id);
CREATE INDEX idx_audit_events_time ON audit_events(occurred_at DESC);
```

Audit events are append-only. No UPDATE or DELETE is permitted on this table.

---

### Security tables

Made by migration `035_zero_trust`. Models are in `backend/app/models/security.py`.

| Table | Holds |
|---|---|
| `workspaces`, `workspace_members` | Closed rooms, their policy, and who holds which role |
| `policy_versions` | Every earlier policy and who changed it |
| `agent_security` | Per agent: proven owner, workspace, who may call it, state, and the time before which tokens are refused |
| `revoked_tokens` | Tokens ended before their time |
| `access_grants` | Which agent may call which, for what and until when |
| `approval_requests` | Questions for a person, bound to a digest of the exact request |
| `delegation_grants` | Lent access, signed |
| `security_events`, `security_chains` | The record and the head of each chain. A trigger refuses changes |
| `security_incidents` | What went wrong, step by step |
| `security_alerts` | Where a person wants emails about questions and incidents. Added by `036_alerts_and_row_security`, which also turns on row-level security for private tables |
| `request_counts` | Request limits shared by all copies of a server without Redis: a keyed hash of who asked, the count and when it ends. Added by `037_request_counts`; ended rows are deleted |
| `memory_versions` | Earlier versions of memories |

`memory_objects` gained `origin`, `trust`, `source_agent_id` and `verified_by`; `tasks` gained `security`; `profiles` gained `suspended`.

### Catalogue and ecosystem tables

Defined in `backend/app/models/catalogue.py` and `backend/app/models/intel.py` (migrations up to 034):

- Catalogue: `catalogue_resources`, `catalogue_relations`, `catalogue_source_records`, `catalogue_submissions`,
  `catalogue_versions`, `catalogue_search_events`, `catalogue_collections`, `catalogue_releases`,
  `catalogue_metric_snapshots`.
- Research and prompts: `research_papers` (with Semantic Scholar data in `scholar`), `prompts` (with
  `edit_token_hash`, which holds only a sha256 hash of the author's token), and `prompt_versions`.
- Events: `hackathons` (with `changes`, the last 50 changes to dates, prize, location and cancellation).
- Profiles: `profiles` (public page, Clerk's number for its owner, public message key, reports) and `profile_entries` (links to what was published elsewhere, or a linked network agent). Messages between profiles are in no table: the server only passes them on.
- People and alerts: `intel_subscribers` (Clerk's number for a person, follows, `notify` choices; no address) and `push_subscriptions`.
- Model Arena (`backend/app/models/arena.py`, migration 034): `arena_records` holds one published result, speed or model
  fact per row, exactly as its source gave it. The id is a hash of what makes the row itself, so a changed score is a new
  row; the old one gets a `gone_at` date and is kept. `arena_runs` holds the last time each source was read and any error.
- Market data: `model_prices` (OpenRouter snapshots) and `announcements` (publisher feeds).

## Pydantic Schemas (Key Types)

```python
# backend/app/schemas/agent.py

from pydantic import BaseModel, Field
from typing import Optional
from datetime import datetime
import uuid

class CapabilitySchema(BaseModel):
    name: str
    description: str
    input_schema: dict
    output_schema: dict
    tags: list[str] = []
    latency_estimate_ms: Optional[int] = None
    cost_estimate: Optional[dict] = None

class AgentManifest(BaseModel):
    protocol_version: str = "0.1.0"
    name: str = Field(..., min_length=2, max_length=100, pattern=r'^[a-z0-9-]+$')
    display_name: Optional[str] = None
    version: str
    description: str
    capabilities: list[CapabilitySchema]
    endpoint: str
    health_endpoint: Optional[str] = None
    public_key: str
    permissions_required: list[str] = []
    permissions_offered: list[str] = []
    tags: list[str] = []
    metadata: dict = {}

class AgentResponse(BaseModel):
    agent_id: str
    did: str
    name: str
    display_name: Optional[str]
    version: str
    description: str
    status: str
    capabilities: list[CapabilitySchema]
    tags: list[str]
    trust_score: Optional[float]
    last_seen_at: Optional[datetime]
    created_at: datetime

    class Config:
        from_attributes = True

class TaskEnvelope(BaseModel):
    envelope_version: str = "0.1.0"
    message_id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    conversation_id: Optional[str] = None
    to: str  # did:iap:<uuid>
    task: str  # capability name
    payload: dict
    constraints: dict = {}
    ttl_seconds: int = Field(default=60, ge=1, le=3600)
    signature: Optional[str] = None  # set by sender

class TaskResponse(BaseModel):
    message_id: str
    task_id: str
    status: str
    result: Optional[dict] = None
    error: Optional[dict] = None
    execution_ms: Optional[int] = None
    timestamp: datetime
```
