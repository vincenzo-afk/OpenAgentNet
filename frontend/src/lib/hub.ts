"use client";

/**
 * Browser-side helpers for the public Agent Hub: token storage, discovery,
 * and self-service registration with an Ed25519 key generated in the browser.
 */

export const API_BASE_URL =
  process.env.NEXT_PUBLIC_API_BASE_URL || process.env.API_BASE_URL || "http://localhost:8000/v1";

const TOKEN_KEY = "oan_token";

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

export function getToken(): string | null {
  if (typeof window === "undefined") return null;
  return window.localStorage.getItem(TOKEN_KEY);
}

export function setToken(token: string | null): void {
  if (token) window.localStorage.setItem(TOKEN_KEY, token);
  else window.localStorage.removeItem(TOKEN_KEY);
  window.dispatchEvent(new Event("oan-token"));
}

export class HubError extends Error {
  constructor(
    public status: number,
    message: string,
  ) {
    super(message);
  }
}

async function request<T>(path: string, init: RequestInit = {}, token = getToken()): Promise<T> {
  const headers: Record<string, string> = { "Content-Type": "application/json" };
  if (token) headers.Authorization = `Bearer ${token}`;
  let resp: Response;
  try {
    resp = await fetch(`${API_BASE_URL}${path}`, { ...init, headers: { ...headers, ...init.headers } });
  } catch {
    throw new HubError(0, `Could not reach the OpenAgentNet API at ${API_BASE_URL}.`);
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
  const data = await request<{ agents?: HubAgent[] }>(`/public/agents?${query.toString()}`, {}, null);
  return data.agents || [];
}

const detailCache = new Map<string, Promise<HubAgentDetail>>();

/** Public agent card (cached per session so reopening a drawer is instant). */
export function getAgentDetail(agentId: string): Promise<HubAgentDetail> {
  let pending = detailCache.get(agentId);
  if (!pending) {
    pending = request<HubAgentDetail>(`/public/agents/${encodeURIComponent(agentId)}`, {}, null);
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
  });
}

export function getTask(taskId: string): Promise<HubTask> {
  return request<HubTask>(`/tasks/${encodeURIComponent(taskId)}`);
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
  if (!props || Object.keys(props).length === 0) return { text: "Hello from the OpenAgentNet hub" };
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

/* ------------------------------------------------------------------ */
/* Registration                                                        */
/* ------------------------------------------------------------------ */

/** Matches python `canonicaljson`: sorted keys, no whitespace, UTF-8. */
export function canonicalJson(value: unknown): string {
  if (value === null || typeof value !== "object") return JSON.stringify(value);
  if (Array.isArray(value)) return `[${value.map(canonicalJson).join(",")}]`;
  const obj = value as Record<string, unknown>;
  return `{${Object.keys(obj)
    .sort()
    .map((k) => `${JSON.stringify(k)}:${canonicalJson(obj[k])}`)
    .join(",")}}`;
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

export interface ShareInput {
  name: string;
  displayName: string;
  version: string;
  description: string;
  endpoint: string;
  ownerName: string;
  tags: string[];
  capabilities: { name: string; description: string }[];
}

export interface ShareResult {
  agent_id: string;
  did: string;
  api_token: string;
  privateKeyPem: string;
  publicKey: string;
}

/**
 * Key file downloaded after sharing. Same shape as the MCP server's keystore
 * entries (~/.openagentnet/agents/<agent_id>.json), so one file works for the
 * web hub sign-in AND for `oan-mcp`.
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

export function buildKeyFile(result: ShareResult, name: string, displayName: string): AgentKeyFile {
  return {
    agent_id: result.agent_id,
    did: result.did,
    name,
    display_name: displayName || null,
    base_url: API_BASE_URL,
    private_key_pem: result.privateKeyPem,
    token: "",
    created_at: new Date().toISOString(),
  };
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
    throw new HubError(0, "That isn't an OpenAgentNet key file (.oan-key.json).");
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
    null,
  );
  setToken(data.api_token);
  return data;
}

export function supportsEd25519(): boolean {
  return typeof window !== "undefined" && !!window.crypto?.subtle;
}

/**
 * Generates an Ed25519 key pair locally, signs the manifest exactly like the
 * backend expects (canonical JSON of the manifest + timestamp) and registers.
 * The private key never leaves the browser except as a download for the user.
 */
export async function shareAgent(input: ShareInput): Promise<ShareResult> {
  const keyPair = (await crypto.subtle.generateKey({ name: "Ed25519" }, true, ["sign", "verify"])) as CryptoKeyPair;
  const rawPublic = await crypto.subtle.exportKey("raw", keyPair.publicKey);
  const publicKey = `ed25519:${toBase64(rawPublic)}`;

  // Every field the backend's AgentManifest.model_dump() emits, defaults included,
  // so the canonical bytes we sign are identical to what the server verifies.
  const identity = {
    protocol_version: "0.1.0",
    name: input.name,
    display_name: input.displayName || null,
    version: input.version,
    description: input.description,
    owner: { id: crypto.randomUUID(), type: "user", name: input.ownerName || "anonymous" },
    capabilities: input.capabilities.map((c) => ({
      name: c.name,
      description: c.description,
      input_schema: { type: "object" },
      output_schema: { type: "object" },
      tags: [],
      latency_estimate_ms: null,
      cost_estimate: null,
    })),
    endpoint: input.endpoint,
    health_endpoint: null,
    public_key: publicKey,
    permissions_required: [],
    permissions_offered: [],
    tags: input.tags,
    metadata: { shared_via: "agent-hub" },
  };

  const timestamp = new Date().toISOString();
  const payload = new TextEncoder().encode(canonicalJson(identity) + timestamp);
  const signature = await crypto.subtle.sign({ name: "Ed25519" }, keyPair.privateKey, payload);

  const result = await request<{ agent_id: string; did: string; api_token: string }>(
    "/agents/register",
    {
      method: "POST",
      body: JSON.stringify({ identity, proof: { timestamp, signature: `base64url:${toBase64Url(signature)}` } }),
    },
    null,
  );

  const pkcs8 = await crypto.subtle.exportKey("pkcs8", keyPair.privateKey);
  const pemBody = toBase64(pkcs8).match(/.{1,64}/g)?.join("\n") ?? "";
  return {
    ...result,
    publicKey,
    privateKeyPem: `-----BEGIN PRIVATE KEY-----\n${pemBody}\n-----END PRIVATE KEY-----\n`,
  };
}
