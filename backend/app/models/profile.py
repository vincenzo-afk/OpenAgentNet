from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, Index, Text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.models.catalogue import utcnow
from app.models.base import Base


class Profile(Base):
    """A person's public page. No password or email: whoever holds the key (stored hashed) may change it."""

    __tablename__ = "profiles"
    handle: Mapped[str] = mapped_column(Text, primary_key=True)  # lower case
    key_hash: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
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
    """Something a person published on their page, or a network agent they proved to own."""

    __tablename__ = "profile_entries"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    handle: Mapped[str] = mapped_column(Text, ForeignKey("profiles.handle", ondelete="CASCADE"), nullable=False)
    kind: Mapped[str] = mapped_column(Text, nullable=False)
    name: Mapped[str] = mapped_column(Text, nullable=False)
    summary: Mapped[str] = mapped_column(Text, nullable=False)
    details: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default="")
    url: Mapped[str | None] = mapped_column(Text)
    repo: Mapped[str | None] = mapped_column(Text)
    tags: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    agent_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("agents.id", ondelete="CASCADE"), unique=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    __table_args__ = (Index("ix_profile_entries_handle", "handle", "created_at"),
                      Index("ix_profile_entries_created", "created_at"))
