"""Who owns an agent, who may use it, and what happened (app/security uses these)."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import BigInteger, Boolean, CheckConstraint, DateTime, ForeignKey, Index, Integer, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base
from app.models.catalogue import utcnow

ROLES = ("owner", "admin", "operator", "collaborator", "observer")
STATES = ("NORMAL", "UNDER_REVIEW", "RESTRICTED", "QUARANTINED", "BLOCKED", "SUSPENDED")
Moment = DateTime(timezone=True)


def _id() -> Mapped[uuid.UUID]:
    return mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)


def _agent(null: bool = False, on: str = "CASCADE") -> Mapped[Any]:
    return mapped_column(UUID(as_uuid=True), ForeignKey("agents.id", ondelete=on), nullable=null)


class Workspace(Base):
    """A private area of one or more people. Its agents work together; everyone else is outside."""

    __tablename__ = "workspaces"
    id: Mapped[uuid.UUID] = _id()
    name: Mapped[str] = mapped_column(Text, nullable=False)
    owner_handle: Mapped[str] = mapped_column(Text, ForeignKey("profiles.handle", ondelete="CASCADE"), nullable=False)
    policy: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)  # only what differs from the platform's
    policy_version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    isolated: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)  # nothing goes in or out
    created_at: Mapped[datetime] = mapped_column(Moment, default=utcnow, nullable=False)
    __table_args__ = (UniqueConstraint("owner_handle", "name", name="uq_workspaces_owner_name"),)


class WorkspaceMember(Base):
    __tablename__ = "workspace_members"
    workspace_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("workspaces.id", ondelete="CASCADE"), primary_key=True)
    handle: Mapped[str] = mapped_column(Text, ForeignKey("profiles.handle", ondelete="CASCADE"), primary_key=True)
    role: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(Moment, default=utcnow, nullable=False)
    __table_args__ = (CheckConstraint(f"role IN {ROLES}", name="check_workspace_role"), Index("ix_workspace_members_handle", "handle"))


class PolicyVersion(Base):
    """Every policy a workspace has had, so an old decision can be explained."""

    __tablename__ = "policy_versions"
    workspace_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("workspaces.id", ondelete="CASCADE"), primary_key=True)
    version: Mapped[int] = mapped_column(Integer, primary_key=True)
    document: Mapped[dict] = mapped_column(JSONB, nullable=False)
    changed_by: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(Moment, default=utcnow, nullable=False)


class AgentSecurity(Base):
    """An agent's proven owner, its workspace, who may call it and its state. No row: unowned, open and normal."""

    __tablename__ = "agent_security"
    agent_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("agents.id", ondelete="CASCADE"), primary_key=True)
    owner_handle: Mapped[str | None] = mapped_column(Text, ForeignKey("profiles.handle", ondelete="SET NULL"))
    workspace_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("workspaces.id", ondelete="SET NULL"))
    access: Mapped[str] = mapped_column(Text, nullable=False, default="open")
    capabilities: Mapped[list | None] = mapped_column(JSONB)  # what outsiders may ask for; none means all it offers
    discoverable: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    state: Mapped[str] = mapped_column(Text, nullable=False, default="NORMAL")
    state_by: Mapped[str | None] = mapped_column(Text)  # "owner", "operator" or "automatic"
    state_reason: Mapped[str | None] = mapped_column(Text)
    state_at: Mapped[datetime | None] = mapped_column(Moment)
    tokens_after: Mapped[datetime | None] = mapped_column(Moment)  # sign-ins older than this are refused
    updated_at: Mapped[datetime] = mapped_column(Moment, default=utcnow, onupdate=utcnow, nullable=False)
    __table_args__ = (
        CheckConstraint("access IN ('open', 'approved', 'workspace')", name="check_agent_access"),
        CheckConstraint(f"state IN {STATES}", name="check_agent_state"),
        Index("ix_agent_security_owner", "owner_handle"), Index("ix_agent_security_workspace", "workspace_id"),
    )


class RevokedToken(Base):
    """Signed-out tokens, for when Redis cannot be asked."""

    __tablename__ = "revoked_tokens"
    jti: Mapped[str] = mapped_column(Text, primary_key=True)
    expires_at: Mapped[datetime] = mapped_column(Moment, nullable=False, index=True)


class RequestCount(Base):
    """How often somebody asked for something, for servers that run in several copies without Redis. The key is a hash."""

    __tablename__ = "request_counts"
    key: Mapped[str] = mapped_column(Text, primary_key=True)
    count: Mapped[int] = mapped_column(Integer, nullable=False)
    ends_at: Mapped[datetime] = mapped_column(Moment, nullable=False, index=True)


class AccessGrant(Base):
    """The owner of an agent lets one other agent call it."""

    __tablename__ = "access_grants"
    id: Mapped[uuid.UUID] = _id()
    agent_id: Mapped[uuid.UUID] = _agent()
    grantee_id: Mapped[uuid.UUID] = _agent()
    capabilities: Mapped[list | None] = mapped_column(JSONB)
    granted_by: Mapped[str] = mapped_column(Text, nullable=False)
    expires_at: Mapped[datetime | None] = mapped_column(Moment)
    revoked_at: Mapped[datetime | None] = mapped_column(Moment)
    created_at: Mapped[datetime] = mapped_column(Moment, default=utcnow, nullable=False)
    __table_args__ = (Index("ix_access_grants_pair", "agent_id", "grantee_id"),)


class Delegation(Base):
    """One link of a delegation chain. `signature` covers every field that gives authority."""

    __tablename__ = "delegation_grants"
    id: Mapped[uuid.UUID] = _id()
    parent_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("delegation_grants.id", ondelete="CASCADE"))
    root_id: Mapped[uuid.UUID] = _agent()  # whose authority it is
    from_id: Mapped[uuid.UUID] = _agent()
    to_id: Mapped[uuid.UUID] = _agent()
    task_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    capabilities: Mapped[list] = mapped_column(JSONB, nullable=False)
    targets: Mapped[list | None] = mapped_column(JSONB)  # agents it may be used on; none means any the root may call
    depth: Mapped[int] = mapped_column(Integer, nullable=False)
    max_depth: Mapped[int] = mapped_column(Integer, nullable=False)
    needs_approval: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    expires_at: Mapped[datetime] = mapped_column(Moment, nullable=False)
    revoked_at: Mapped[datetime | None] = mapped_column(Moment)
    signature: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(Moment, default=utcnow, nullable=False)
    __table_args__ = (Index("ix_delegation_grants_to", "to_id"), Index("ix_delegation_grants_from", "from_id"),
                      Index("ix_delegation_grants_parent", "parent_id"))


class Approval(Base):
    """A question for a person. A yes is good once, for exactly the request that was asked."""

    __tablename__ = "approval_requests"
    id: Mapped[uuid.UUID] = _id()
    handle: Mapped[str] = mapped_column(Text, ForeignKey("profiles.handle", ondelete="CASCADE"), nullable=False)  # who decides
    workspace_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("workspaces.id", ondelete="CASCADE"))
    agent_id: Mapped[uuid.UUID] = _agent()  # who asks
    target_id: Mapped[uuid.UUID | None] = _agent(null=True)
    operation: Mapped[str] = mapped_column(Text, nullable=False)
    subject: Mapped[str] = mapped_column(Text, nullable=False, default="")  # the capability, tool or memory
    digest: Mapped[str] = mapped_column(Text, nullable=False)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(Text, nullable=False, default="pending")
    decided_by: Mapped[str | None] = mapped_column(Text)
    decided_at: Mapped[datetime | None] = mapped_column(Moment)
    used_at: Mapped[datetime | None] = mapped_column(Moment)
    expires_at: Mapped[datetime] = mapped_column(Moment, nullable=False)
    created_at: Mapped[datetime] = mapped_column(Moment, default=utcnow, nullable=False)
    __table_args__ = (CheckConstraint("status IN ('pending', 'approved', 'denied')", name="check_approval_status"),
                      Index("ix_approval_requests_handle", "handle", "status"), Index("ix_approval_requests_agent", "agent_id", "digest"))


class SecurityAlert(Base):
    """Where a person wants to hear about questions and incidents. Nobody else is ever shown the address."""

    __tablename__ = "security_alerts"
    handle: Mapped[str] = mapped_column(Text, ForeignKey("profiles.handle", ondelete="CASCADE"), primary_key=True)
    email: Mapped[str] = mapped_column(Text, nullable=False)
    approvals: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    incidents: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    code_hash: Mapped[str | None] = mapped_column(Text)
    tries: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    asked_at: Mapped[datetime | None] = mapped_column(Moment)
    confirmed_at: Mapped[datetime | None] = mapped_column(Moment)
    sent_at: Mapped[datetime] = mapped_column(Moment, nullable=False)  # everything up to here was told


class SecurityEvent(Base):
    """What was decided and why. Never changed; each row's hash covers the one before it in its chain.

    No foreign keys: the record has to outlive what it is about.
    """

    __tablename__ = "security_events"
    id: Mapped[uuid.UUID] = _id()
    chain: Mapped[str] = mapped_column(Text, nullable=False)  # a workspace id, or "platform"
    seq: Mapped[int] = mapped_column(BigInteger, nullable=False)
    at: Mapped[datetime] = mapped_column(Moment, nullable=False)
    actor_type: Mapped[str] = mapped_column(Text, nullable=False)  # agent, person, operator or system
    actor: Mapped[str] = mapped_column(Text, nullable=False)
    handle: Mapped[str | None] = mapped_column(Text)  # the actor's owner
    workspace_id: Mapped[str | None] = mapped_column(Text)
    target: Mapped[str | None] = mapped_column(Text)
    target_handle: Mapped[str | None] = mapped_column(Text)
    operation: Mapped[str] = mapped_column(Text, nullable=False)
    subject: Mapped[str] = mapped_column(Text, nullable=False, default="")
    decision: Mapped[str] = mapped_column(Text, nullable=False)
    risk: Mapped[str] = mapped_column(Text, nullable=False)
    code: Mapped[str] = mapped_column(Text, nullable=False)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    policy_version: Mapped[str] = mapped_column(Text, nullable=False)
    request_id: Mapped[str | None] = mapped_column(Text)
    task_id: Mapped[str | None] = mapped_column(Text)
    delegation_id: Mapped[str | None] = mapped_column(Text)
    detail: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    prev_hash: Mapped[str] = mapped_column(Text, nullable=False)
    hash: Mapped[str] = mapped_column(Text, nullable=False)
    __table_args__ = (UniqueConstraint("chain", "seq", name="uq_security_events_chain"), Index("ix_security_events_actor", "actor", "at"),
                      Index("ix_security_events_handle", "handle", "at"), Index("ix_security_events_target_handle", "target_handle", "at"),
                      Index("ix_security_events_workspace", "workspace_id", "at"), Index("ix_security_events_at", "at"))


class SecurityChain(Base):
    """The end of each chain: locked while a row is added, and proof that no rows were cut off the end."""

    __tablename__ = "security_chains"
    chain: Mapped[str] = mapped_column(Text, primary_key=True)
    seq: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    hash: Mapped[str] = mapped_column(Text, nullable=False, default="")
    first_seq: Mapped[int] = mapped_column(BigInteger, nullable=False, default=1)  # older rows were removed by age
    first_prev: Mapped[str] = mapped_column(Text, nullable=False, default="")


class Incident(Base):
    __tablename__ = "security_incidents"
    id: Mapped[uuid.UUID] = _id()
    title: Mapped[str] = mapped_column(Text, nullable=False)
    severity: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(Text, nullable=False, default="open")
    agent_id: Mapped[uuid.UUID | None] = _agent(null=True, on="SET NULL")
    handle: Mapped[str | None] = mapped_column(Text)
    workspace_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("workspaces.id", ondelete="SET NULL"))
    timeline: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    resolution: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(Moment, default=utcnow, nullable=False)
    resolved_at: Mapped[datetime | None] = mapped_column(Moment)
    __table_args__ = (CheckConstraint("status IN ('open', 'appealed', 'resolved')", name="check_incident_status"),
                      Index("ix_security_incidents_handle", "handle", "created_at"), Index("ix_security_incidents_agent", "agent_id"))


class MemoryVersion(Base):
    """What a memory said before it was changed, for looking into and undoing a bad write."""

    __tablename__ = "memory_versions"
    memory_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("memory_objects.id", ondelete="CASCADE"), primary_key=True)
    version: Mapped[int] = mapped_column(Integer, primary_key=True)
    data: Mapped[dict] = mapped_column(JSONB, nullable=False)
    origin: Mapped[str] = mapped_column(Text, nullable=False)
    trust: Mapped[str] = mapped_column(Text, nullable=False)
    source_agent_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    created_at: Mapped[datetime] = mapped_column(Moment, default=utcnow, nullable=False)
