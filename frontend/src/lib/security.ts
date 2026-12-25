/** What the pages at /security/... show, and the words they use for what the API answers. */
export const VIEWS = {
  overview: ["Overview", "Your agents at a glance: who is connected, what was refused and what waits for you."],
  agents: ["Agents", "Who may call your agents, what they may do, and a way to stop them at once."],
  permissions: ["Permissions", "Questions waiting for your answer, memories others left, and access your agents lent."],
  policies: ["Policies", "The rules every request is held to. A workspace can make them stricter, never looser."],
  quarantine: ["Quarantine", "Your agents that were stopped, limited or are being watched, and why."],
  events: ["Events", "What was allowed and what was refused, with the reason."],
  incidents: ["Incidents", "What went wrong, step by step. You can ask for another look."],
  audit: ["Audit", "Check that nothing in the record was changed, and take a copy."],
  check: ["Check", "Paste a text to see whether it tries to give an AI orders, or holds a secret."],
  operator: ["Operator", "The whole network, for the people who run it."],
} as const;
export type View = keyof typeof VIEWS;
export const isView = (s: string): s is View => Object.hasOwn(VIEWS, s);

export interface Overview {
  agents: number; connected: number; stopped: number; watched: number; open_to_everyone: number; refused_today: number; suspicious_today: number;
  waiting: number; memories_waiting: number; incidents: number; old_keys: string[]; policy_version: string;
  workspaces: { id: string; name: string; role: string; isolated: boolean }[];
}
export type State = "NORMAL" | "UNDER_REVIEW" | "RESTRICTED" | "QUARANTINED" | "BLOCKED" | "SUSPENDED";
export interface SafeAgent {
  agent_id: string; name: string; status: string; state: State; state_by: string | null; state_reason: string | null; state_at: string | null; workspace_id: string | null;
  access: "open" | "approved" | "workspace"; discoverable: boolean; capabilities: string[] | null; offers: string[]; last_seen_at: string | null; signed_out_at: string | null;
}
export interface Grant { id: string; grantee_id: string; capabilities: string[] | null; expires_at: string | null }
export interface Loan {
  id: string; parent_id: string | null; root_id: string; from_id: string; to_id: string; capabilities: string[]; depth: number; needs_approval: boolean; expires_at: string; revoked_at: string | null;
}
export interface SafeEvent {
  id: string; at: string; actor_type: string; actor: string | null; target: string | null; operation: string; subject: string | null; decision: string; risk: string; code: string; reason: string | null;
}
export interface AgentDetail extends SafeAgent { did: string; identity: string; active_keys: number; grants: Grant[]; delegations: Loan[]; events: SafeEvent[] }
export interface Question {
  id: string; agent_id: string; agent: string | null; target_id: string | null; target: string | null; operation: string; subject: string | null; reason: string; status: string; created_at: string; expires_at: string;
}
export interface Remembered { id: string; agent_id: string; namespace: string; key: string; data: unknown; origin: string; trust: string; source_agent_id: string | null; version: number; updated_at: string }
export interface Incident {
  id: string; title: string; severity: string; status: string; agent_id: string | null; handle: string | null; timeline: { at: string; by: string; text: string }[]; resolution: string | null; created_at: string;
}
export type Rules = { [k: string]: string | number | boolean | Rules };
export interface Space {
  id: string; name: string; role: string; may: string[]; owner: string; isolated: boolean; policy: Rules | null; effective: Rules; policy_version: number;
  members: { handle: string; role: string; name: string }[]; agents: { agent_id: string; name: string; owner: string; state: State; access: string }[];
}
export interface OpenPolicy { version: string; policy: Rules; tools: Record<string, { risk: string; rule: string }>; roles: Record<string, string[]> }
export interface Record_ { intact: boolean; checked: number; broken_at?: number }

export const STATE: Record<State, string> = {
  NORMAL: "Running", UNDER_REVIEW: "Watched", RESTRICTED: "Limited", QUARANTINED: "Stopped", BLOCKED: "Blocked", SUSPENDED: "Suspended",
};
export const DECISION: Record<string, string> = { ALLOW: "Allowed", DENY: "Refused", REQUIRE_APPROVAL: "Asked", RESTRICT: "Limited", QUARANTINE: "Stopped" };
export const ACCESS = { open: "Everyone", approved: "Only agents I approve", workspace: "Only its workspace" } as const;

const RULE: Record<string, string> = {
  "agents.public_discovery": "Agents may be found by everyone",
  "agents.public_execution": "Agents may be open to everyone",
  "agents.require_owner_approval_for_sensitive_actions": "Sensitive actions need a person's yes",
  "memory.cross_workspace_access": "Reading memory from other workspaces",
  "memory.external_write": "Agents from outside changing memory",
  "memory.persistent_external_memory_requires_approval": "Memories from outside need a person's yes",
  "delegation.permission_escalation": "Lending more than one has",
  "delegation.maximum_depth": "How many times access can be lent on",
  "delegation.maximum_hours": "Longest loan, in hours",
  "delegation.outside_workspace": "Lending access outside the workspace",
  "data_transfer.external_secrets": "Sending passwords or keys outside",
  "data_transfer.external_personal_data": "Sending personal data outside",
  "content.suspicious_instructions": "Texts that try to give an AI orders",
  "watch.window_minutes": "Watch period, in minutes",
  "watch.refusals_before_review": "Refusals before an agent is watched",
  "watch.refusals_before_restriction": "Refusals before an agent is limited",
  "watch.secret_leaks_before_quarantine": "Leaked secrets before an agent is stopped",
  "watch.quarantine_on_critical_violation": "Stop an agent after a critical violation",
};
const TOOL: Record<string, string> = {
  shell: "Run commands", install: "Install software", network: "Use the internet", write_files: "Change files", delete: "Delete", permissions: "Change permissions", secrets: "Read passwords or keys",
};
export function ruleName(path: string): string {
  const [group, tool, what] = path.split(".");
  if (group === "tools") return `${TOOL[tool] ?? tool}: ${what === "enabled" ? "allowed" : "needs a person's yes"}`;
  return RULE[path] ?? path.replace(/[._]/g, " ");
}
export const VALUE: Record<string, string> = { deny: "Never", approve: "Ask first", mark: "Mark them", allow: "Allowed", true: "Yes", false: "No" };

/** The document as a flat list: "tools.shell.enabled" and its value. */
export const flat = (r: Rules, at = ""): [string, string | number | boolean][] =>
  Object.entries(r).flatMap(([k, v]) => (typeof v === "object" && v !== null ? flat(v, `${at}${k}.`) : [[at + k, v] as [string, string | number | boolean]]));

/** Back from the flat list to a document, without what is the same as the platform's. */
export function changes(values: Record<string, string | number | boolean>, platform: Rules): Rules {
  const base = Object.fromEntries(flat(platform)), out: Rules = {};
  for (const [path, v] of Object.entries(values)) {
    if (base[path] === undefined || base[path] === v) continue;
    const keys = path.split("."), last = keys.pop()!;
    let at = out;
    for (const k of keys) at = (at[k] ??= {}) as Rules;
    at[last] = v;
  }
  return out;
}
/** For these yes/no rules, yes is the stricter answer. */
const SAFER_ON = /approval|quarantine_on_critical/;
const WAYS: Record<string, string[]> = { "data_transfer.external_secrets": ["deny", "approve"], "data_transfer.external_personal_data": ["deny", "approve", "allow"], "content.suspicious_instructions": ["deny", "approve", "mark"] };
/** What a workspace may still choose when the platform says `limit`. One choice means there is none. */
export function choices(path: string, limit: string | boolean): (string | boolean)[] {
  if (typeof limit === "boolean") return limit === SAFER_ON.test(path) ? [limit] : [true, false];
  const all = WAYS[path] ?? ["deny", "allow"];
  return all.slice(0, all.indexOf(limit) + 1);
}
