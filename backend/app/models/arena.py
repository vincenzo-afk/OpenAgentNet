from __future__ import annotations

from datetime import datetime

from sqlalchemy import DateTime, Float, Index, Integer, Text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class ArenaRecord(Base):
    """One published result, speed or model fact, as its source gave it. Kept for good: see ``app.arena.store``."""

    __tablename__ = "arena_records"
    id: Mapped[str] = mapped_column(Text, primary_key=True)  # a hash of what makes the record this record
    kind: Mapped[str] = mapped_column(Text, nullable=False)  # result | speed | meta
    source: Mapped[str] = mapped_column(Text, nullable=False)
    track: Mapped[str | None] = mapped_column(Text)  # benchmark@source
    name: Mapped[str] = mapped_column(Text, nullable=False)  # the model, in the source's own words
    score: Mapped[float | None] = mapped_column(Float)
    doc: Mapped[dict] = mapped_column(JSONB, nullable=False)
    seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    gone_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))  # when the source stopped showing it
    __table_args__ = (Index("ix_arena_records_source", "source", "gone_at"), Index("ix_arena_records_track", "track", "score"))


class ArenaRun(Base):
    """The last time a source was read, and whether that worked."""

    __tablename__ = "arena_runs"
    source: Mapped[str] = mapped_column(Text, primary_key=True)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    ok_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    count: Mapped[int | None] = mapped_column(Integer)
    error: Mapped[str | None] = mapped_column(Text)
