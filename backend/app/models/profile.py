from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import Boolean, CheckConstraint, DateTime, ForeignKey, Index, Text, func
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.models.catalogue import utcnow
from app.models.base import Base


class Profile(Base):
    """A person's public page. Who may change it is known by Clerk's id alone; everything else about signing in stays with Clerk."""

    __tablename__ = "profiles"
    handle: Mapped[str] = mapped_column(Text, primary_key=True)  # lower case
    clerk_id: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    name: Mapped[str] = mapped_column(Text, nullable=False)
    bio: Mapped[str] = mapped_column(Text, nullable=False, default="")
    links: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    interests: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)  # catalogue category slugs
    chat_key: Mapped[str | None] = mapped_column(Text)  # public key for sealed messages; none means messages are off
    hidden: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)  # by a moderator
    suspended: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default="false")  # by an operator; its agents stop too
    reports: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)  # reasons, never shown in public
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    __table_args__ = (Index("ix_profiles_created", "created_at"),)


class ProfileEntry(Base):
    """Where to find something a person published elsewhere, or a network agent they proved to own."""

    __tablename__ = "profile_entries"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    handle: Mapped[str] = mapped_column(Text, ForeignKey("profiles.handle", ondelete="CASCADE"), nullable=False)
    kind: Mapped[str] = mapped_column(Text, nullable=False)
    name: Mapped[str] = mapped_column(Text, nullable=False)
    summary: Mapped[str] = mapped_column(Text, nullable=False)
    url: Mapped[str | None] = mapped_column(Text)
    repo: Mapped[str | None] = mapped_column(Text)
    tags: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    agent_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("agents.id", ondelete="CASCADE"), unique=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    __table_args__ = (Index("ix_profile_entries_handle", "handle", "created_at"),
                      Index("ix_profile_entries_created", "created_at"))


class Friend(Base):
    """One person asked another, and both agree once ``accepted_at`` is set. Then their computers may ask each other."""

    __tablename__ = "friends"
    asker: Mapped[str] = mapped_column(Text, ForeignKey("profiles.handle", ondelete="CASCADE"), primary_key=True)
    other: Mapped[str] = mapped_column(Text, ForeignKey("profiles.handle", ondelete="CASCADE"), primary_key=True)
    accepted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


Friend.__table__.append_constraint(CheckConstraint("asker <> other", name="check_friends_two"))
Index("ix_friends_other", Friend.other)
Index("uq_friends_pair", func.least(Friend.asker, Friend.other), func.greatest(Friend.asker, Friend.other), unique=True)


class Mesh(Base):
    """A group whose computers may all ask each other. Its code is the link by which people join."""

    __tablename__ = "meshes"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column(Text, nullable=False)
    owner: Mapped[str] = mapped_column(Text, ForeignKey("profiles.handle", ondelete="CASCADE"), nullable=False)
    code: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    __table_args__ = (Index("ix_meshes_owner", "owner"),)


class MeshMember(Base):
    __tablename__ = "mesh_members"
    mesh_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("meshes.id", ondelete="CASCADE"), primary_key=True)
    handle: Mapped[str] = mapped_column(Text, ForeignKey("profiles.handle", ondelete="CASCADE"), primary_key=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    __table_args__ = (Index("ix_mesh_members_handle", "handle"),)
