"""People for tests: Clerk's answers without Clerk. How real tokens and keys are checked is in tests/unit/test_clerk.py."""

from __future__ import annotations

import re

import pytest

from app.core import clerk


def user_id(handle: str) -> str:
    return "user_" + re.sub(r"[^a-z0-9]", "0", handle).ljust(12, "0")


def as_person(handle: str) -> dict[str, str]:
    """Signed in on the website."""
    return {clerk.HEADER: f"session-{handle}"}


def as_their_ai(handle: str) -> dict[str, str]:
    """An AI agent with an API key of this person."""
    return {"Authorization": f"Bearer key-{handle}"}


def clerk_knows_everyone(monkeypatch: pytest.MonkeyPatch) -> None:
    async def verify(token: str) -> clerk.Caller | None:
        kind, _, handle = token.partition("-")
        return clerk.Caller(user_id(handle), kind == "key") if handle and kind in ("session", "key") else None

    monkeypatch.setattr(clerk, "verify", verify)
