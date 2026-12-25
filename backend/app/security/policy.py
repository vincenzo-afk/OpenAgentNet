"""What is allowed, as a checked document.

The platform's policy comes from a file (SECURITY_POLICY_FILE) or the defaults below. A workspace may make its
own stricter, never looser. An unknown word or value is an error, so a typing mistake cannot open anything.
"""

from __future__ import annotations

import hashlib
import json
from functools import lru_cache
from pathlib import Path
from typing import Any, Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field


class Part(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)


class Agents(Part):
    public_discovery: bool = True
    public_execution: bool = False  # may agents of a workspace be open to everyone
    require_owner_approval_for_sensitive_actions: bool = True


class Memory(Part):
    cross_workspace_access: Literal["deny", "allow"] = "deny"
    external_write: Literal["deny"] = "deny"
    persistent_external_memory_requires_approval: bool = True


class Tool(Part):
    enabled: bool = False
    approval_required: bool = True


class Tools(Part):
    shell: Tool = Tool()
    install: Tool = Tool()
    network: Tool = Tool(enabled=True)
    write_files: Tool = Tool(enabled=True)
    delete: Tool = Tool(enabled=True)
    permissions: Tool = Tool(enabled=True)
    secrets: Tool = Tool()


class Delegations(Part):
    permission_escalation: Literal["deny"] = "deny"
    maximum_depth: int = Field(default=3, ge=0, le=5)
    maximum_hours: int = Field(default=24, ge=1, le=24 * 30)
    outside_workspace: Literal["deny", "allow"] = "deny"


class DataTransfer(Part):
    external_secrets: Literal["deny", "approve"] = "deny"
    external_personal_data: Literal["deny", "approve", "allow"] = "allow"


class Content(Part):
    suspicious_instructions: Literal["deny", "approve", "mark"] = "mark"


class Watch(Part):
    window_minutes: int = Field(default=10, ge=1, le=1440)
    refusals_before_review: int = Field(default=10, ge=2, le=10_000)
    refusals_before_restriction: int = Field(default=30, ge=3, le=10_000)
    secret_leaks_before_quarantine: int = Field(default=3, ge=2, le=100)
    quarantine_on_critical_violation: bool = True


class Policy(Part):
    agents: Agents = Agents()
    memory: Memory = Memory()
    tools: Tools = Tools()
    delegation: Delegations = Delegations()
    data_transfer: DataTransfer = DataTransfer()
    content: Content = Content()
    watch: Watch = Watch()

    @property
    def version(self) -> str:
        return hashlib.sha256(json.dumps(self.model_dump(), sort_keys=True).encode()).hexdigest()[:12]


ORDER = {"deny": 0, "approve": 1, "mark": 2, "allow": 2}
# For these, the stricter value of a yes/no is yes.
SAFER_ON = {"require_owner_approval_for_sensitive_actions", "persistent_external_memory_requires_approval", "approval_required",
            "quarantine_on_critical_violation"}


def _stricter(key: str, a: Any, b: Any) -> Any:
    if isinstance(a, bool):
        return (a or b) if key in SAFER_ON else (a and b)
    return min(a, b, key=ORDER.__getitem__) if isinstance(a, str) else min(a, b)


def _merge(floor: dict[str, Any], own: dict[str, Any]) -> dict[str, Any]:
    return {k: _merge(v, own[k]) if isinstance(v, dict) else _stricter(k, v, own[k]) for k, v in floor.items()}


def _over(base: dict[str, Any], changes: dict[str, Any]) -> dict[str, Any]:
    """`changes` written over `base`. What `base` does not know is kept, for the check to refuse."""
    return {**base, **{k: _over(base[k], v) if isinstance(v, dict) and isinstance(base.get(k), dict) else v for k, v in changes.items()}}


def effective(platform: Policy, workspace: dict[str, Any] | None) -> Policy:
    """The workspace's wishes, held to the platform's limits. Raises when the document is not valid."""
    if not workspace:
        return platform
    floor = platform.model_dump()
    return Policy.model_validate(_merge(floor, Policy.model_validate(_over(floor, workspace)).model_dump()))


def load(path: str) -> Policy:
    return Policy.model_validate(yaml.safe_load(Path(path).read_text(encoding="utf-8")) or {})


@lru_cache
def platform_policy() -> Policy:
    from app.core.config import get_settings

    path = get_settings().security_policy_file
    return load(path) if path else Policy()
