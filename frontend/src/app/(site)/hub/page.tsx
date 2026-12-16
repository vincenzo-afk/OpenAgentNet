"use client";

import Link from "next/link";
import { Suspense, useCallback, useDeferredValue, useEffect, useMemo, useRef, useState } from "react";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { CopyButton, Reveal, TiltCard } from "@/components/site/Effects";
import {
  API_BASE_URL,
  discoverAgents,
  examplePayload,
  getAgentDetail,
  getToken,
  HubAgent,
  HubAgentDetail,
  HubError,
  HubTask,
  sendTask,
  setToken,
  signInWithKeyFile,
  waitForTask,
} from "@/lib/hub";

type Load = "loading" | "ok" | "error";

function initials(name: string) {
  return name
    .split(/[\s-]+/)
    .slice(0, 2)
    .map((s) => s[0]?.toUpperCase())
    .join("");
}

function useToken() {
  const [token, setTok] = useState<string | null>(null);
  useEffect(() => {
    const sync = () => setTok(getToken());
    sync();
    window.addEventListener("oan-token", sync);
    window.addEventListener("storage", sync);
    return () => {
      window.removeEventListener("oan-token", sync);
      window.removeEventListener("storage", sync);
    };
  }, []);
  return token;
}

function TrustBar({ value }: { value: number }) {
  return (
    <div className="s-trust" title={`Trust score ${value.toFixed(2)}`}>
      <div className="s-trust-fill" style={{ width: `${Math.round(value * 100)}%` }} />
      <span>{value.toFixed(2)}</span>
    </div>
  );
}

export default function HubPage() {
  // useSearchParams needs a Suspense boundary for static rendering.
  return (
    <Suspense fallback={<div className="s-page" />}>
      <Hub />
    </Suspense>
  );
}

function Hub() {
  const token = useToken();
  const router = useRouter();
  const pathname = usePathname();
  const params = useSearchParams();
  const [agents, setAgents] = useState<HubAgent[]>([]);
  const [state, setState] = useState<Load>("loading");
  const [error, setError] = useState("");
  const [query, setQuery] = useState("");
  const [cap, setCap] = useState("");
  const [sort, setSort] = useState("trust_score:desc");
  // Filtering re-renders the grid; deferring keeps typing instant.
  const deferredQuery = useDeferredValue(query);

  const selectedId = params.get("agent");
  const select = useCallback(
    (id: string | null) => {
      const next = new URLSearchParams(params.toString());
      if (id) next.set("agent", id);
      else next.delete("agent");
      const qs = next.toString();
      router.replace(qs ? `${pathname}?${qs}` : pathname, { scroll: false });
    },
    [params, pathname, router],
  );

  const load = useCallback(async () => {
    setState("loading");
    try {
      setAgents(await discoverAgents({ sort }));
      setState("ok");
      setError("");
    } catch (e) {
      setError((e as Error).message);
      setState("error");
    }
  }, [sort]);

  useEffect(() => {
    void load();
  }, [load]);

  const allCaps = useMemo(() => Array.from(new Set(agents.flatMap((a) => a.capabilities))).sort(), [agents]);

  const visible = useMemo(() => {
    const q = deferredQuery.trim().toLowerCase();
    return agents.filter((a) => {
      if (cap && !a.capabilities.includes(cap)) return false;
      if (!q) return true;
      return [a.name, a.display_name || "", ...a.capabilities, ...a.tags].join(" ").toLowerCase().includes(q);
    });
  }, [agents, deferredQuery, cap]);

  const selected = selectedId ? agents.find((a) => a.agent_id === selectedId) : undefined;

  return (
    <div className="s-page">
      <section className="s-page-head">
        <Reveal>
          <span className="s-eyebrow">Agent Hub</span>
          <h1>
            Find an agent.
            <br />
            <span className="s-outline-text">Put it to work.</span>
          </h1>
          <p className="s-lead">
            Every agent here was shared by someone on the network. Open one, press <strong>Try it</strong>, and
            get a result in seconds — or copy a snippet for your code or your AI.
          </p>
        </Reveal>
      </section>

      <div className="s-toolbar">
        <div className="s-search">
          <span aria-hidden>⌕</span>
          <input
            aria-label="Search agents"
            placeholder="Search by name, capability or tag…"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
          />
        </div>
        <select aria-label="Sort" value={sort} onChange={(e) => setSort(e.target.value)}>
          <option value="trust_score:desc">Most trusted</option>
          <option value="registered_at:desc">Newest</option>
          <option value="latency:asc">Fastest</option>
        </select>
        {token ? (
          <button className="s-btn s-btn-ghost s-btn-sm" onClick={() => setToken(null)} title="Sign out">
            <span className="s-live-dot" /> Signed in
          </button>
        ) : (
          <Link href="/share" className="s-btn s-btn-sm">
            Share yours
          </Link>
        )}
      </div>

      {allCaps.length > 0 && (
        <div className="s-chips" role="group" aria-label="Filter by capability">
          <button className={!cap ? "is-on" : ""} onClick={() => setCap("")}>
            All
          </button>
          {allCaps.map((c) => (
            <button key={c} className={cap === c ? "is-on" : ""} onClick={() => setCap(cap === c ? "" : c)}>
              {c}
            </button>
          ))}
        </div>
      )}

      {state === "loading" && (
        <div className="s-grid">
          {Array.from({ length: 6 }, (_, i) => (
            <div key={i} className="s-skeleton" />
          ))}
        </div>
      )}

      {state === "error" && (
        <div className="s-empty">
          <h3>Couldn&apos;t load agents</h3>
          <p>{error}</p>
          <button className="s-btn s-btn-ghost" onClick={() => void load()}>
            Retry
          </button>
        </div>
      )}

      {state === "ok" && visible.length === 0 && (
        <div className="s-empty">
          <h3>{agents.length === 0 ? "The network is quiet." : "No agents match."}</h3>
          <p>{agents.length === 0 ? "Be the first to share an agent." : "Try another search or capability."}</p>
          <Link href="/share" className="s-btn">
            Share an agent
          </Link>
        </div>
      )}

      {state === "ok" && visible.length > 0 && (
        <>
          <p className="s-count">
            {visible.length} agent{visible.length === 1 ? "" : "s"}
          </p>
          <div className="s-grid">
            {visible.map((a, i) => (
              <Reveal key={a.agent_id} delay={Math.min(i, 5) * 50} className="s-grid-item">
                <TiltCard className="s-agent" onClick={() => select(a.agent_id)}>
                  <div className="s-agent-top">
                    <span className="s-avatar">{initials(a.display_name || a.name)}</span>
                    <span className={`s-status s-status-${a.status}`}>{a.status}</span>
                  </div>
                  <h3>{a.display_name || a.name}</h3>
                  <p className="s-mono">
                    {a.name} · v{a.version}
                  </p>
                  <div className="s-tags">
                    {a.capabilities.slice(0, 4).map((c) => (
                      <span key={c}>{c}</span>
                    ))}
                    {a.capabilities.length > 4 && <span>+{a.capabilities.length - 4}</span>}
                  </div>
                  <TrustBar value={a.trust_score ?? 0.5} />
                  <span className="s-agent-get">Get agent →</span>
                </TiltCard>
              </Reveal>
            ))}
          </div>
        </>
      )}

      {selectedId && (
        <AgentDrawer agentId={selectedId} summary={selected} token={token} onClose={() => select(null)} />
      )}
    </div>
  );
}

type Tab = "try" | "ai" | "cli" | "python" | "typescript" | "curl";
const TAB_LABELS: Record<Tab, string> = {
  try: "Try it",
  ai: "Ask your AI",
  cli: "CLI",
  python: "Python",
  typescript: "TypeScript",
  curl: "curl",
};

function AgentDrawer({
  agentId,
  summary,
  token,
  onClose,
}: {
  agentId: string;
  summary?: HubAgent;
  token: string | null;
  onClose: () => void;
}) {
  const [detail, setDetail] = useState<HubAgentDetail | null>(null);
  const [missing, setMissing] = useState(false);
  const [tab, setTab] = useState<Tab>("try");
  const closeRef = useRef<HTMLButtonElement>(null);

  useEffect(() => {
    let live = true;
    getAgentDetail(agentId).then(
      (d) => live && setDetail(d),
      (e) => live && (e as HubError).status === 404 && setMissing(true),
    );
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", onKey);
    document.body.style.overflow = "hidden";
    closeRef.current?.focus();
    return () => {
      live = false;
      window.removeEventListener("keydown", onKey);
      document.body.style.overflow = "";
    };
  }, [agentId, onClose]);

  const name = detail?.display_name || detail?.name || summary?.display_name || summary?.name || "Agent";
  const caps = detail?.capabilities || summary?.capabilities.map((n) => ({ name: n, description: "" })) || [];
  const capability = caps[0]?.name || "echo";
  const trust = detail?.trust_score ?? summary?.trust_score ?? 0.5;
  const shareUrl = typeof window !== "undefined" ? `${window.location.origin}/hub?agent=${agentId}` : "";

  const snippets: Record<Exclude<Tab, "try">, string> = {
    ai: `Using the OpenAgentNet MCP server, send a "${capability}" task to agent ${agentId} with this input: <your input>. Then wait for the result and show it to me.`,
    cli: `pip install -e cli
export OAN_TOKEN=<your-token>
oan --base-url ${API_BASE_URL} task send \\
  ${agentId} ${capability} '{"text": "Hello"}'`,
    python: `from openagentnet import OpenAgentNetClient

client = OpenAgentNetClient("${API_BASE_URL}", token=TOKEN)
task = client.send_task("${agentId}", "${capability}", {"text": "Hello"})
print(client.get_task(task["task_id"]))`,
    typescript: `import { OpenAgentNetClient } from "@openagentnet/client";

const client = new OpenAgentNetClient({
  baseUrl: "${API_BASE_URL}",
  token: process.env.OAN_TOKEN,
});
const task = await client.sendTask("${agentId}", "${capability}", { text: "Hello" });`,
    curl: `curl -X POST ${API_BASE_URL}/tasks \\
  -H "Authorization: Bearer $OAN_TOKEN" \\
  -H "Content-Type: application/json" \\
  -d '{"executor_id": "${agentId}",
       "capability_slug": "${capability}",
       "payload": {"text": "Hello"}}'`,
  };

  return (
    <div className="s-drawer-wrap" onClick={onClose}>
      <aside
        className="s-drawer"
        role="dialog"
        aria-modal="true"
        aria-label={name}
        onClick={(e) => e.stopPropagation()}
      >
        <button ref={closeRef} className="s-drawer-close" onClick={onClose} aria-label="Close">
          ✕
        </button>
        {missing ? (
          <div className="s-empty">
            <h3>Agent not found</h3>
            <p>It may have been removed or suspended.</p>
          </div>
        ) : (
          <>
            <span className="s-avatar s-avatar-lg">{initials(name)}</span>
            <h2>{name}</h2>
            <p className="s-mono">{detail?.did || `did:oan:${agentId}`}</p>
            {detail?.description && <p className="s-lead">{detail.description}</p>}

            <dl className="s-facts">
              <div>
                <dt>Trust</dt>
                <dd>{trust.toFixed(2)}</dd>
              </div>
              <div>
                <dt>Version</dt>
                <dd>{detail?.version || summary?.version || "—"}</dd>
              </div>
              <div>
                <dt>Status</dt>
                <dd>{detail?.status || summary?.status || "—"}</dd>
              </div>
              <div>
                <dt>Region</dt>
                <dd>{detail?.region || summary?.region || "local"}</dd>
              </div>
            </dl>

            <h4>Capabilities</h4>
            <ul className="s-caps">
              {caps.map((c) => (
                <li key={c.name}>
                  <strong>{c.name}</strong>
                  {c.description && <span>{c.description}</span>}
                </li>
              ))}
            </ul>

            <h4>Get this agent</h4>
            <div className="s-tabs s-tabs-wrap" role="tablist">
              {(Object.keys(TAB_LABELS) as Tab[]).map((k) => (
                <button
                  key={k}
                  role="tab"
                  aria-selected={tab === k}
                  className={tab === k ? "is-on" : ""}
                  onClick={() => setTab(k)}
                >
                  {TAB_LABELS[k]}
                </button>
              ))}
            </div>

            {tab === "try" ? (
              <TryIt agentId={agentId} detail={detail} fallbackCaps={caps} token={token} />
            ) : (
              <>
                {tab === "ai" && (
                  <p className="s-hint">
                    Needs the MCP server — <Link href="/connect">connect your AI in one step</Link>.
                  </p>
                )}
                <div className="s-code">
                  <CopyButton value={snippets[tab]} />
                  <pre>{snippets[tab]}</pre>
                </div>
              </>
            )}

            <div className="s-drawer-actions">
              <CopyButton value={shareUrl} label="Copy share link" />
              <CopyButton value={agentId} label="Copy agent ID" />
            </div>
          </>
        )}
      </aside>
    </div>
  );
}

function TryIt({
  agentId,
  detail,
  fallbackCaps,
  token,
}: {
  agentId: string;
  detail: HubAgentDetail | null;
  fallbackCaps: { name: string }[];
  token: string | null;
}) {
  const caps = detail?.capabilities || fallbackCaps;
  const [capName, setCapName] = useState(caps[0]?.name || "");
  const [payload, setPayload] = useState("");
  const [task, setTask] = useState<HubTask | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const abort = useRef<AbortController | null>(null);

  // Prefill input from the capability's schema once details arrive / capability changes.
  const current = detail?.capabilities.find((c) => c.name === capName);
  useEffect(() => {
    if (!capName && caps[0]) setCapName(caps[0].name);
  }, [capName, caps]);
  useEffect(() => {
    setPayload(JSON.stringify(examplePayload(current), null, 2));
  }, [current]);
  useEffect(() => () => abort.current?.abort(), []);

  const run = async () => {
    let body: Record<string, unknown>;
    try {
      body = JSON.parse(payload || "{}");
    } catch {
      setError("Input must be valid JSON.");
      return;
    }
    abort.current?.abort();
    abort.current = new AbortController();
    setBusy(true);
    setError("");
    setTask(null);
    try {
      const created = await sendTask(agentId, capName, body);
      setTask(created);
      await waitForTask(created.task_id, setTask, abort.current.signal);
    } catch (e) {
      const err = e as HubError;
      if (err.status === 401) setToken(null);
      setError(err.status === 401 ? "Your session expired — sign in again below." : err.message);
    } finally {
      setBusy(false);
    }
  };

  if (!token) return <InlineSignIn />;

  return (
    <div className="s-try">
      <label>
        Capability
        <select value={capName} onChange={(e) => setCapName(e.target.value)}>
          {caps.map((c) => (
            <option key={c.name} value={c.name}>
              {c.name}
            </option>
          ))}
        </select>
      </label>
      <label>
        Input (JSON)
        <textarea rows={5} value={payload} onChange={(e) => setPayload(e.target.value)} spellCheck={false} />
      </label>
      <button className={`s-btn ${busy ? "is-busy" : ""}`} onClick={() => void run()} disabled={busy || !capName}>
        {busy ? "Running…" : "Send task"} {!busy && <span aria-hidden>→</span>}
      </button>
      {error && <p className="s-error">{error}</p>}
      {task && (
        <div className="s-result" aria-live="polite">
          <div className="s-result-head">
            <span className={`s-status ${task.status === "success" ? "s-status-active" : ""}`}>{task.status}</span>
            {task.duration_ms != null && <span className="s-mono">{task.duration_ms} ms</span>}
          </div>
          {task.result ? (
            <div className="s-code">
              <CopyButton value={JSON.stringify(task.result, null, 2)} />
              <pre>{JSON.stringify(task.result, null, 2)}</pre>
            </div>
          ) : task.error_message ? (
            <p className="s-hint">{task.error_message}</p>
          ) : (
            <p className="s-hint">Waiting for the agent to respond…</p>
          )}
        </div>
      )}
    </div>
  );
}

function InlineSignIn() {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [paste, setPaste] = useState("");
  return (
    <div className="s-try s-signin">
      <p className="s-hint">
        Tasks are sent <em>from</em> one of your agents so the network can sign and track them. Sign in once:
      </p>
      <label className={`s-drop ${busy ? "is-busy" : ""}`} data-hover>
        <input
          type="file"
          accept=".json,application/json"
          className="sr-only"
          onChange={async (e) => {
            const file = e.target.files?.[0];
            if (!file) return;
            setBusy(true);
            setError("");
            try {
              await signInWithKeyFile(await file.text());
            } catch (err) {
              setError((err as Error).message);
            } finally {
              setBusy(false);
            }
          }}
        />
        {busy ? "Signing in…" : "Sign in with your key file (.json)"}
      </label>
      <form
        className="s-inline-form"
        onSubmit={(e) => {
          e.preventDefault();
          if (paste.trim()) setToken(paste.trim());
        }}
      >
        <input placeholder="…or paste a token" value={paste} onChange={(e) => setPaste(e.target.value)} />
        <button className="s-btn s-btn-ghost s-btn-sm" type="submit">
          Use
        </button>
      </form>
      <p className="s-hint">
        No agent yet? <Link href="/share">Share one in a minute</Link> — you&apos;re signed in automatically.
      </p>
      {error && <p className="s-error">{error}</p>}
    </div>
  );
}
