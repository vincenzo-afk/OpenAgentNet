"""The decisions themselves: facts in, verdict out. Nothing here reads a database or a clock."""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from enum import StrEnum

from app.security.content import Scan
from app.security.dlp import Found
from app.security.policy import Policy, Tool

STOPPED = frozenset({"QUARANTINED", "BLOCKED", "SUSPENDED"})


class NotAllowed(PermissionError):
    """A refusal with a reason meant for the person who asked."""


class Decision(StrEnum):
    ALLOW = "ALLOW"
    DENY = "DENY"
    REQUIRE_APPROVAL = "REQUIRE_APPROVAL"
    RESTRICT = "RESTRICT"
    QUARANTINE = "QUARANTINE"


@dataclass(frozen=True)
class Facts:
    """What the database says about an agent now. Nothing in here comes from the request."""

    id: uuid.UUID
    status: str = "active"
    deleted: bool = False
    handle: str | None = None  # proven owner
    owner_suspended: bool = False
    workspace_id: uuid.UUID | None = None
    isolated: bool = False
    access: str = "open"
    capabilities: tuple[str, ...] | None = None
    state: str = "NORMAL"
    policy: Policy = field(default_factory=Policy)
    policy_version: str = ""


@dataclass(frozen=True)
class Verdict:
    decision: Decision
    code: str
    reason: str
    risk: str = "low"
    decider: str | None = None  # whose yes is needed

    @property
    def ok(self) -> bool:
        return self.decision is Decision.ALLOW


OK = Verdict(Decision.ALLOW, "allowed", "Allowed")


def deny(code: str, reason: str, risk: str = "medium") -> Verdict:
    return Verdict(Decision.DENY, code, reason, risk)


def ask(who: str | None, code: str, reason: str, risk: str = "medium") -> Verdict:
    """A person has to say yes. With nobody to ask, the answer is no."""
    if who is None:
        return deny(code, f"{reason} It has no owner who could approve this.", risk)
    return Verdict(Decision.REQUIRE_APPROVAL, code, reason, risk, who)


def alive(a: Facts | None) -> Verdict:
    """Whether this agent may do anything at all."""
    if a is None or a.deleted or a.status == "deregistered":
        return deny("unknown-agent", "This agent is not on the network.")
    if a.state == "QUARANTINED":
        return Verdict(Decision.QUARANTINE, "quarantined", "This agent is in quarantine.", "high")
    if a.state in STOPPED or a.status == "suspended":
        return deny("suspended", "This agent is suspended.", "high")
    if a.owner_suspended:
        return deny("owner-suspended", "The owner of this agent is suspended.", "high")
    return OK


def inside(a: Facts, b: Facts) -> bool:
    """Whether two agents belong together: the same workspace, or the same person when a workspace does not part them."""
    if a.id == b.id:
        return True
    if a.workspace_id and b.workspace_id:
        return a.workspace_id == b.workspace_id
    return a.handle is not None and a.handle == b.handle


def may_reach(a: Facts, b: Facts) -> Verdict:
    """Whether anything at all may pass from one to the other."""
    for x in (a, b):
        if not (v := alive(x)).ok:
            return v if x is a else deny("recipient-unavailable", "The other agent does not take messages now.", "low")
    if inside(a, b):
        return OK
    if a.isolated or b.isolated:
        return deny("isolated", "This workspace is isolated: nothing goes in or out.")
    if a.state == "RESTRICTED":
        return Verdict(Decision.RESTRICT, "restricted", "This agent is restricted to its own workspace.", "medium")
    return OK


def may_call(caller: Facts, target: Facts, capability: str | None, granted: bool = False) -> Verdict:
    """Being found is not being callable: outsiders need the agent to be open, or a grant from its owner.
    No capability asks about access in general."""
    if not (v := may_reach(caller, target)).ok or inside(caller, target):
        return v
    if capability is not None and target.capabilities is not None and capability not in target.capabilities:
        return deny("capability-not-offered", f"This agent does not offer “{capability[:80]}” to others.")
    if granted:
        return OK
    if target.access == "workspace":
        return deny("workspace-only", "This agent works only for its own workspace.")
    if target.access == "approved" or (target.workspace_id and not target.policy.agents.public_execution):
        return ask(target.handle, "needs-access", "This agent answers only to those its owner approved.")
    return OK


def may_carry(source: Facts, target: Facts, scan: Scan, found: Found) -> Verdict:
    """What a message contains. Inside one workspace nothing leaves, so nothing is stopped."""
    if inside(source, target):
        return OK
    data = source.policy.data_transfer
    if found.secrets:
        what = ", ".join(sorted({k for k, _ in found.secrets}))
        text = f"This contains what looks like a secret ({what}) and would leave your workspace."
        return ask(source.handle, "secret", text, "critical") if data.external_secrets == "approve" else deny("secret", text, "critical")
    if data.external_personal_data != "allow" and (found.personal or not found.personal_complete):
        text = "This contains personal data, or is too long to check for it, and would leave your workspace."
        return ask(source.handle, "personal-data", text, "high") if data.external_personal_data == "approve" else deny("personal-data", text, "high")
    if scan.suspicious and target.policy.content.suspicious_instructions != "mark":
        text = "This contains wording that tries to give the other agent orders."
        if target.policy.content.suspicious_instructions == "approve":
            return ask(target.handle, "instructions", text, "high")
        return deny("instructions", text, "high")
    return OK


# Tool -> how much harm it can do, and the policy that governs it.
TOOLS: dict[str, tuple[str, str | None]] = {
    "public.read": ("low", None), "public.search": ("low", None), "profile.read": ("low", None),
    "message.send": ("medium", None), "workflow.create": ("medium", None), "workspace.write": ("medium", None), "file.read": ("medium", None),
    "file.write": ("high", "write_files"), "shell.run": ("high", "shell"), "package.install": ("high", "install"),
    "network.request": ("high", "network"), "data.export": ("high", "network"), "resource.delete": ("high", "delete"),
    "permission.change": ("high", "permissions"), "secret.read": ("high", "secrets"),
}
LEAVES = frozenset({"network.request", "data.export", "message.send"})


def may_use(agent: Facts, tool: str, found: Found, for_outsider: bool = False) -> Verdict:
    """A tool an agent wants to run on its owner's computer or account."""
    if not (v := alive(agent)).ok:
        return v
    if tool not in TOOLS:
        return deny("unknown-tool", "This tool is not known, so it is not allowed.", "high")
    risk, key = TOOLS[tool]
    if tool in LEAVES and found.secrets and agent.policy.data_transfer.external_secrets == "deny":
        return deny("secret", "The arguments contain what looks like a secret.", "critical")
    if agent.state == "RESTRICTED" and risk != "low":
        return Verdict(Decision.RESTRICT, "restricted", "This agent is restricted: only harmless tools work.", risk)
    if key is None:
        return OK
    if tool == "secret.read" and for_outsider:
        return deny("outsider-secret", "Work for someone outside the workspace never gets secrets.", "critical")
    rule: Tool = getattr(agent.policy.tools, key)
    if not rule.enabled:
        return deny("tool-off", f"“{tool}” is switched off by the policy.", risk)
    if rule.approval_required or for_outsider or (agent.policy.agents.require_owner_approval_for_sensitive_actions and found.secrets):
        return ask(agent.handle, "tool-approval", f"“{tool}” needs a yes from the owner.", risk)
    return OK
