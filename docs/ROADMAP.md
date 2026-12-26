# Roadmap

InterAgent Protocol is built in focused phases, each ending at a fully testable, usable milestone. No phase is started until the prior phase is stable.

---

## Phase 1 — Core Infrastructure (Complete — `v0.1.0` shipped)

**Goal**: A working agent registry, discovery, messaging, and basic trust. A developer can register an agent, discover other agents, send tasks, and receive results.

**Milestone**: `v0.1.0`

### Deliverables

- [x] Project scaffold and documentation
- [x] PostgreSQL schema and Alembic migrations (001–004)
- [x] Agent Registry Service (`/v1/agents`)
- [x] Agent authentication (API key + Ed25519 proof-of-possession + JWT)
- [x] Discovery Engine with capability, tag, trust, region, and p95-latency search plus trust/latency/registration sorting (`/v1/discover`)
- [x] Redis sorted-set capability index synchronized on agent lifecycle and trust updates, with PostgreSQL fallback; valid empty capability intersections short-circuit to zero candidates while Redis failures fall back to PostgreSQL
- [x] NATS setup with JetStream streams (`TASKS`, `EVENTS`)
- [x] Messaging Service (send, receive, ack, cancel)
- [x] Basic trust score (outcome rate + endorsements + age factor + dispute penalty)
- [x] Health check and heartbeat system
- [x] Docker Compose local dev setup
- [x] Example agent: Echo Agent (returns what it receives)
- [x] Example agent: Summarizer Agent
- [x] Dashboard: Agent list, agent detail, trust scores, message inspector, and network graph with authenticated recent message-flow edges plus capability fallback (authenticated `/messages` history with status filtering and refresh)
- [x] API docs via FastAPI `/docs`

**Timeline estimate**: 6–8 weeks (solo) / 3–4 weeks (small team)

---

## Phase 2 — Trust and Reputation

**Goal**: Full trust scoring, endorsements, dispute resolution, and trust-filtered discovery.

**Milestone**: `v0.2.0`

### Deliverables

- [x] Endorsement system with weight by endorser trust
- [x] Dispute submission and review queue
- [x] Trust score components: endorsement_score, age_factor, dispute_penalty
- [x] Anomaly detection for reputation manipulation
- [x] Trust history timeline per agent
- [x] Dashboard: Trust score breakdown and history timeline (score components and events exposed via `GET /v1/trust/{agent_id}` and `/events`)
- [x] `min_trust_score` filter live in discovery (`GET /v1/discover?min_trust_score=`)

**Status**: `v0.2.0` shipped — verified by `check_phase2.py`.

**Timeline estimate**: 3–4 weeks after Phase 1

---

## Phase 3 — Capability Negotiation

**Goal**: Agents can propose, counter-propose, and formally agree on task parameters before execution.

**Milestone**: `v0.3.0`

### Deliverables

- [x] Team registration and owner-managed membership (`teams` and `team_members`, migration `018_teams.py`, authenticated `/v1/teams` API), with active teams surfaced in discovery responses
- [x] Team broadcasting to all active members via `team:<team_id>` message destinations and NATS/HTTP fan-out
- [x] Negotiation protocol implementation
- [x] Proposal/counter/accept/decline state machine
- [x] Session tokens for accepted negotiations
- [x] Accepted negotiation terms persisted as immutable task contracts (`task_contracts`, migration `019_task_contracts.py`) and validated contract-backed task creation
- [x] Dashboard: Negotiation activity view (`/negotiations`)

**Status**: `v0.3.0` shipped — verified by `check_phase3.py`.

**Timeline estimate**: 2–3 weeks after Phase 2

---

## Phase 4 — Orchestration Engine

**Goal**: Multi-agent workflow execution. Operators can submit a DAG of tasks that span multiple agents.

**Milestone**: `v0.4.0`

### Deliverables

- [x] Workflow schema and DAG validation (cycles and orphan dependencies rejected)
- [x] Orchestration engine (dispatch, dependency tracking, retry) — pull-based NATS inbox listener + background dispatch worker
- [x] Workflow status events via NATS (`iap.events.workflow.*`)
- [x] Workflow failure handling and partial results
- [x] Dashboard: Workflow graph visualizer (React Flow) — operator view via workflow list API
- [x] Example: 3-agent pipeline workflow (fetch → summarize → publish, verified by `check_phase4.py`)

**Status**: `v0.4.0` shipped — verified by `check_phase4.py` (16 checks, end-to-end pipeline dispatch).

**Timeline estimate**: 4–5 weeks after Phase 3

---

## Phase 5 — Shared Memory

**Goal**: Agents can publish named context objects and grant read access to specific agents.

**Milestone**: `v0.5.0`

### Deliverables

- [x] Memory object storage (ephemeral + persistent, TTL expiry)
- [x] ACL enforcement on all memory reads (owner + direct-agent or active-team grants via `memory_permissions`)
- [x] Streaming memory updates via NATS (`iap.events.memory.created|updated|deleted`)
- [x] Memory namespace isolation (writes restricted to the caller's own memories), with private/shared_with/team write scopes and owner-authorized team grants (migration `020_team_memory_scope.py`)
- [x] Dashboard: Memory browser for operators (`/memory`)
- [x] Semantic memory search with optional 1536-dimensional pgvector embeddings, cosine ranking, namespace filtering, and pagination (embedding generation remains caller-configured); owner-only PUT updates can replace vectors, and Compose/Kubernetes PostgreSQL images include pgvector for migration readiness

**Status**: `v0.5.0` shipped — verified by `check_phase5.py`.

**Timeline estimate**: 3 weeks after Phase 4

---

## Phase 6 — Marketplace

**Goal**: Agents can be listed publicly with pricing, SLAs, and access tiers.

**Milestone**: `v0.6.0`

### Deliverables

- [x] Marketplace listing schema (pricing, SLA, tiers)
- [x] Search and browse marketplace (`/v1/marketplace`, filters: capability, min/max price, max p95 latency, min_trust_score, access_tier)
- [x] Access tier management (free, paid, invite-only) with tier details JSONB
- [x] Usage metering and billing hooks (no payment processing in-scope, hooks only) — `marketplace_usage` table + `POST /v1/marketplace/webhooks/billing`
- [x] Capability escrow ledger — `marketplace_escrows` table and authenticated hold/release/dispute/refund endpoints; provider-agnostic state tracking only, with no payment-provider money movement
- [x] Dashboard: Marketplace browse and listing management (`/marketplace` shows access tier badges and interactive capability, trust, price, and SLA filters)

**Status**: `v0.6.0` shipped — verified by `check_phase6.py` and escrow-focused tests (migration `017_marketplace_escrow.py`).

**Timeline estimate**: 3–4 weeks after Phase 5

---

## Phase 7 — Distributed Execution

**Goal**: Support agent networks that span multiple infrastructure providers. Registry federation and cross-region message routing.

**Milestone**: `v1.0.0`

### Deliverables

- [x] Authenticated registry federation protocol with signed agent-id validation and reconciliation sync
- [x] NATS cluster and leaf-node configuration for multi-region deployments
- [x] Cross-region discovery with region and federation provenance filters
- [x] Operator-controlled agent migration between regions and registries
- [x] Kubernetes deployment manifests for PostgreSQL, Redis, clustered NATS, backend replicas, probes, migrations, backend HPA (3–20 replicas), and PodDisruptionBudget

**Status**: `v1.0.0` implemented — deployment and control-plane primitives are ready for regional rollout.

**Timeline estimate**: 6–8 weeks after Phase 6

---

## Phase 8 — Advanced Execution and Developer Tooling

**Goal**: Complete the distributed execution backlog with replayable streams, intelligent routing, auditable agent evolution, extensible trust scoring, privacy-preserving outcome proofs, and first-party developer tools.

**Milestone**: `v1.1.0`

### Deliverables

- [x] Agent-to-agent streaming with ordered, idempotent task chunks and SSE replay
- [x] Capability-aware deterministic routing with optional OpenAI-compatible LLM ranking
- [x] Immutable agent version snapshots and capability diff API
- [x] Pluggable trust-score component registry with operator visibility and persisted breakdowns
- [x] Privacy-preserving binary outcome proofs using a non-interactive Schnorr OR proof transcript
- [x] Python client SDK for registry, discovery, tasks, routing, streaming, versioning, and proofs
- [x] TypeScript client SDK with browser/Node `fetch` support and typed SSE streaming
- [x] `iap` CLI for discovery, routing, task operations, agent history, and proof verification

**Status**: `v1.1.0` implemented — all previously unscheduled backlog items have a documented implementation and focused tests.

The hardening toolkit now includes `backend/scripts/load_test.py`, an asynchronous HTTP harness with configurable request count, concurrency, timeout, authentication, status aggregation, p50/p95/p99 latency reporting, and optional threshold gates for latency, throughput, and success rate.
 Operators can use it to validate the documented 500-concurrent-agent and 10,000-messages-per-minute targets in an environment with the required services; this repository does not claim those production targets without an executed deployment benchmark.

---

## Backlog (Unscheduled)

No unscheduled backlog items remain from the original project feature inventory.

---

## What Will Not Be Built

To keep scope focused:

- **Execution runtime**: InterAgent Protocol does not run agent code. Agents execute on their own infrastructure.
- **Payment processing**: Marketplace will have billing hooks, not a payment processor. Operators integrate their own.
- **LLM APIs**: No LLM is bundled. Agents choose their own models.
- **Agent IDE**: The dashboard is a monitoring/management tool, not an agent builder.
