"use client";

/**
 * Browser-side helpers for the public Agent Hub: discovery, signing in with an agent's key file, and tasks.
 */

import { authed, signIn, signOut } from "@/lib/session";

export const API_BASE_URL =
  process.env.NEXT_PUBLIC_API_BASE_URL || process.env.API_BASE_URL || "http://localhost:8000/v1";

export interface HubAgent {
  agent_id: string;
  name: string;
  display_name?: string | null;
  version: string;
  capabilities: string[];
  tags: string[];
  trust_score: number;
  status: string;
  region?: string;
  metadata?: Record<string, unknown>;
}

export interface HubCapability {
  name: string;
  description: string;
  input_schema?: Record<string, unknown> | null;
  output_schema?: Record<string, unknown> | null;
}

export interface HubAgentDetail extends Omit<HubAgent, "capabilities"> {
  did: string;
  description?: string | null;
  capabilities: HubCapability[];
  created_at: string;
}

export interface HubTask {
  task_id: string;
  status: string;
  result?: Record<string, unknown> | null;
  error_code?: string | null;
  error_message?: string | null;
  duration_ms?: number | null;
}

/** Sign in with an access token, or out with none. The token goes into a cookie no script can read. */
export const setToken = (token: string | null) => (token ? signIn("hub", token) : signOut("hub"));

export class HubError extends Error {
  constructor(
    public status: number,
    message: string,
  ) {
    super(message);
  }
}

async function request<T>(path: string, init: RequestInit = {}, asAgent = false): Promise<T> {
  let resp: Response;
  try {
    resp = asAgent ? await authed("hub", path, init) : await fetch(`${API_BASE_URL}${path}`, { ...init, headers: { "Content-Type": "application/json" } });
  } catch {
    throw new HubError(0, `Could not reach the InterAgent Protocol API at ${API_BASE_URL}.`);
  }
  if (!resp.ok) {
    let detail = resp.statusText;
    try {
      const body = await resp.json();
      detail = typeof body.detail === "string" ? body.detail : JSON.stringify(body.detail ?? body);
    } catch {
      /* keep statusText */
    }
    throw new HubError(resp.status, detail);
  }
  return (await resp.json()) as T;
}

/** Public, unauthenticated listing: anyone can browse the hub. */
export async function discoverAgents(params: { capability?: string; sort?: string } = {}): Promise<HubAgent[]> {
  const query = new URLSearchParams({ limit: "100", sort: params.sort || "trust_score:desc" });
  if (params.capability) query.set("capability", params.capability);
  const data = await request<{ agents?: HubAgent[] }>(`/public/agents?${query.toString()}`);
  return data.agents || [];
}

const detailCache = new Map<string, Promise<HubAgentDetail>>();

/** Public agent card (cached per session so reopening a drawer is instant). */
export function getAgentDetail(agentId: string): Promise<HubAgentDetail> {
  let pending = detailCache.get(agentId);
  if (!pending) {
    pending = request<HubAgentDetail>(`/public/agents/${encodeURIComponent(agentId)}`);
    pending.catch(() => detailCache.delete(agentId));
    detailCache.set(agentId, pending);
  }
  return pending;
}

/** Send a task as the signed-in agent. */
export function sendTask(executorId: string, capability: string, payload: Record<string, unknown>): Promise<HubTask> {
  return request<HubTask>("/tasks", {
    method: "POST",
    body: JSON.stringify({ executor_id: executorId, capability_slug: capability, payload, ttl_seconds: 300 }),
  }, true);
}

export function getTask(taskId: string): Promise<HubTask> {
  return request<HubTask>(`/tasks/${encodeURIComponent(taskId)}`, {}, true);
}

const FINAL = new Set(["success", "partial", "failed", "declined", "cancelled", "timeout"]);

/** Polls with backoff until the task finishes, `signal` aborts, or ~60s pass. */
export async function waitForTask(
  taskId: string,
  onUpdate: (t: HubTask) => void,
  signal: AbortSignal,
): Promise<HubTask> {
  let delay = 700;
  const deadline = Date.now() + 60_000;
  for (;;) {
    const task = await getTask(taskId);
    onUpdate(task);
    if (FINAL.has(task.status) || Date.now() > deadline || signal.aborted) return task;
    await new Promise((r) => setTimeout(r, delay));
    delay = Math.min(delay * 1.5, 4000);
  }
}

/** Starter payload built from a capability's JSON Schema. */
export function examplePayload(cap?: HubCapability): Record<string, unknown> {
  const props = (cap?.input_schema as { properties?: Record<string, { type?: string }> } | undefined)?.properties;
  if (!props || Object.keys(props).length === 0) return { text: "Hello from the InterAgent Protocol hub" };
  const out: Record<string, unknown> = {};
  for (const [key, spec] of Object.entries(props)) {
    out[key] =
      spec?.type === "number" || spec?.type === "integer"
        ? 0
        : spec?.type === "boolean"
          ? false
          : spec?.type === "array"
            ? []
            : spec?.type === "object"
              ? {}
              : "";
  }
  return out;
}

function toBase64(bytes: ArrayBuffer | Uint8Array): string {
  const arr = bytes instanceof Uint8Array ? bytes : new Uint8Array(bytes);
  let bin = "";
  arr.forEach((b) => (bin += String.fromCharCode(b)));
  return btoa(bin);
}

function toBase64Url(bytes: ArrayBuffer): string {
  return toBase64(bytes).replace(/\+/g, "-").replace(/\//g, "_");
}

/**
 * The key file an agent gets when it joins with `iap-agent join`, kept in
 * ~/.interagentprotocol/agents/<agent_id>.json. It also signs in here.
 */
export interface AgentKeyFile {
  agent_id: string;
  did: string;
  name: string;
  display_name: string | null;
  base_url: string;
  private_key_pem: string;
  token: string;
  created_at: string;
}

function pemToDer(pem: string): ArrayBuffer {
  const body = pem.replace(/-----(BEGIN|END) PRIVATE KEY-----/g, "").replace(/\s+/g, "");
  const bin = atob(body);
  const out = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i++) out[i] = bin.charCodeAt(i);
  return out.buffer;
}

/**
 * Sign in with an agent key file: signs `oan-auth:{agent_id}:{timestamp}` locally
 * and exchanges it for a fresh access token. The key never leaves the browser.
 */
export async function signInWithKeyFile(fileText: string): Promise<{ agent_id: string; api_token: string }> {
  let file: Partial<AgentKeyFile>;
  try {
    file = JSON.parse(fileText);
  } catch {
    throw new HubError(0, "That isn't an InterAgent Protocol key file (.iap-key.json).");
  }
  if (!file.agent_id || !file.private_key_pem) {
    throw new HubError(0, "Key file is missing agent_id or private_key_pem.");
  }
  let key: CryptoKey;
  try {
    key = await crypto.subtle.importKey("pkcs8", pemToDer(file.private_key_pem), { name: "Ed25519" }, false, ["sign"]);
  } catch {
    throw new HubError(0, "Could not read the private key in that file.");
  }
  const timestamp = new Date().toISOString();
  const sig = await crypto.subtle.sign(
    { name: "Ed25519" },
    key,
    new TextEncoder().encode(`oan-auth:${file.agent_id}:${timestamp}`),
  );
  const data = await request<{ agent_id: string; api_token: string }>(
    "/auth/token",
    {
      method: "POST",
      body: JSON.stringify({ agent_id: file.agent_id, timestamp, signature: `base64url:${toBase64Url(sig)}` }),
    },
  );
  await setToken(data.api_token);
  return data;
}
