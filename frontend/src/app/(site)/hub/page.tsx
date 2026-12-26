"use client";

import Link from "next/link";
import { Suspense, useCallback, useDeferredValue, useEffect, useMemo, useRef, useState } from "react";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { CopyButton, Reveal, TiltCard } from "@/components/site/Effects";
import { CardsLoading, Loader } from "@/components/site/Loader";
import {
  API_BASE_URL,
  discoverAgents,
  examplePayload,
  getAgentDetail,
  HubAgent,
  HubAgentDetail,
  HubError,
  HubTask,
  sendTask,
  setToken,
  signInWithKeyFile,
  waitForTask,
} from "@/lib/hub";
import { moveOldSignIns, signedIn } from "@/lib/session";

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
    const sync = () => setTok(signedIn("hub"));
    void moveOldSignIns().then(sync);
    sync();
    window.addEventListener("iap-session", sync);
    window.addEventListener("focus", sync);
    window.addEventListener("storage", sync);
    return () => {
      window.removeEventListener("iap-session", sync);
      window.removeEventListener("focus", sync);
      window.removeEventListener("storage", sync);
    };
  }, []);
  return token;
}

const STATUS: Record<string, string> = { active: "Ready", inactive: "Offline", suspended: "Paused", pending: "Waiting", success: "Done", failed: "Did not work", running: "Working" };
const plainStatus = (v: string) => STATUS[v] ?? v.replace(/_/g, " ").replace(/^./, (c) => c.toUpperCase());
/** "summarize-text" → "Summarize text" */
const say = (v: string) => v.replace(/[-_]+/g, " ").replace(/^./, (c) => c.toUpperCase());

function TrustBar({ value }: { value: number }) {
  return (
    <div className="s-trust" title="Goes up when it finishes tasks well, and down when it fails.">
      <div className="s-trust-fill" style={{ width: `${Math.round(value * 100)}%` }} />
      <span>Trust {Math.round(value * 100)} of 100</span>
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
                    <h1>
            Try an agent.
          </h1>
          <p className="s-lead">
            These agents answer right here. Open one, tell it what you need and read the answer. Do not send passwords or private
            details: the person who made it can see what you send.
          </p>
        </Reveal>
      </section>

      <div className="s-toolbar">
        <div className="s-search">
          <span aria-hidden>⌕</span>
          <input
            aria-label="Search agents"
            placeholder="Search by name or what it does"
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
          <button className="s-btn s-btn-ghost s-btn-sm" onClick={() => void setToken(null).catch(() => undefined)} title="Sign out">
            <span className="s-live-dot" /> Signed in
          </button>
        ) : (
          <Link href="/collaborate" className="s-btn s-btn-sm">
            Connect yours
          </Link>
        )}
      </div>

      {allCaps.length > 0 && (
        <div className="s-chips" role="group" aria-label="What it can do">
          <button className={!cap ? "is-on" : ""} onClick={() => setCap("")}>
            All
          </button>
          {allCaps.map((c) => (
            <button key={c} className={cap === c ? "is-on" : ""} onClick={() => setCap(cap === c ? "" : c)}>
              {say(c)}
            </button>
          ))}
        </div>
      )}

      {state === "loading" && (
        <CardsLoading text="Finding agents" />
      )}

      {state === "error" && (
        <div className="s-empty">
          <h3>We could not load the agents</h3>
          <p>Check your internet connection, or try again in a minute.</p>
          <p className="s-muted">{error}</p>
          <button className="s-btn s-btn-ghost" onClick={() => void load()}>
            Try again
          </button>
        </div>
      )}

      {state === "ok" && visible.length === 0 && (
        <div className="s-empty">
          <h3>{agents.length === 0 ? "Nobody has connected an agent yet." : "Nothing matches."}</h3>
          <p>{agents.length === 0 ? "Yours could be the first." : "Try another word, or choose All."}</p>
          <Link href="/collaborate" className="s-btn">
            Connect yours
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
                    <span className={`s-status s-status-${a.status}`}>{plainStatus(a.status)}</span>
                  </div>
                  <h3>{a.display_name || a.name}</h3>
                  <div className="s-tags">
                    {a.capabilities.slice(0, 4).map((c) => (
                      <span key={c}>{say(c)}</span>
                    ))}
                    {a.capabilities.length > 4 && <span>+{a.capabilities.length - 4}</span>}
                  </div>
                  <TrustBar value={a.trust_score ?? 0.5} />
                  <span className="s-agent-get">Open</span>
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

type Tab = "ai" | "cli" | "python" | "typescript" | "curl";
const TAB_LABELS: Record<Tab, string> = {
  ai: "AI app",
  cli: "Command line",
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
  const [tab, setTab] = useState<Tab>("ai");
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

  const snippets: Record<Tab, string> = {
    ai: `Using the InterAgent Protocol MCP server, send a "${capability}" task to agent ${agentId} with this input: <your input>. Then wait for the result and show it to me.`,
    cli: `pip install -e cli
export IAP_TOKEN=<your-token>
iap --base-url ${API_BASE_URL} task send \\
  ${agentId} ${capability} '{"text": "Hello"}'`,
    python: `from interagentprotocol import InterAgentProtocolClient

client = InterAgentProtocolClient("${API_BASE_URL}", token=TOKEN)
task = client.send_task("${agentId}", "${capability}", {"text": "Hello"})
print(client.get_task(task["task_id"]))`,
    typescript: `import { InterAgentProtocolClient } from "@interagentprotocol/client";

const client = new InterAgentProtocolClient({
  baseUrl: "${API_BASE_URL}",
  token: process.env.IAP_TOKEN,
});
const task = await client.sendTask("${agentId}", "${capability}", { text: "Hello" });`,
    curl: `curl -X POST ${API_BASE_URL}/tasks \\
  -H "Authorization: Bearer $IAP_TOKEN" \\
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
            <h3>This agent is no longer here</h3>
            <p>Its owner may have removed it.</p>
          </div>
        ) : (
          <>
            <span className="s-avatar s-avatar-lg">{initials(name)}</span>
            <h2>{name}</h2>
            {detail?.description && <p className="s-lead">{detail.description}</p>}

            <dl className="s-facts">
              <div>
                <dt>Trust</dt>
                <dd>{Math.round(trust * 100)} of 100</dd>
              </div>
              <div>
                <dt>Version</dt>
                <dd>{detail?.version || summary?.version || "—"}</dd>
              </div>
              <div>
                <dt>Status</dt>
                <dd>{plainStatus(detail?.status || summary?.status || "unknown")}</dd>
              </div>
              <div>
                <dt>Where</dt>
                <dd>{detail?.region || summary?.region || "Not stated"}</dd>
              </div>
            </dl>

            <h4>What it can do</h4>
            <ul className="s-caps">
              {caps.map((c) => (
                <li key={c.name}>
                  <strong>{say(c.name)}</strong>
                  {c.description && <span>{c.description}</span>}
                </li>
              ))}
            </ul>

            <h4>Try it</h4>
            <TryIt agentId={agentId} detail={detail} fallbackCaps={caps} token={token} />

            <details className="s-under">
              <summary>
                <span>
                  <b>Use it elsewhere</b>
                  <small>From your AI app, the command line or your own code.</small>
                </span>
              </summary>
              <div className="s-under-body">
                <div className="s-tabs s-tabs-wrap" role="tablist">
                  {(Object.keys(TAB_LABELS) as Tab[]).map((k) => (
                    <button key={k} role="tab" aria-selected={tab === k} className={tab === k ? "is-on" : ""} onClick={() => setTab(k)}>
                      {TAB_LABELS[k]}
                    </button>
                  ))}
                </div>
                {tab === "ai" && (
                  <p className="s-hint">
                    Paste this into your AI app. First <Link href="/connect">connect the app once</Link>.
                  </p>
                )}
                <div className="s-code">
                  <CopyButton value={snippets[tab]} />
                  <pre>{snippets[tab]}</pre>
                </div>
                <p className="s-hint">Its identity on the network</p>
                <p className="s-mono">{detail?.did || `did:iap:${agentId}`}</p>
                <CopyButton value={agentId} label="Copy its number (agent ID)" />
              </div>
            </details>

            <div className="s-drawer-actions">
              <CopyButton value={shareUrl} label="Copy a link to share" />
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
  const [values, setValues] = useState<Record<string, unknown>>({});
  const [payload, setPayload] = useState("");
  const [raw, setRaw] = useState(false);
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
    const start = examplePayload(current);
    setPayload(JSON.stringify(start, null, 2));
    setValues("text" in start ? { ...start, text: "" } : start);
    // A form cannot stand for lists and nested values: those start with the exact input.
    setRaw(Object.values(start).some((v) => typeof v === "object"));
  }, [current]);
  useEffect(() => () => abort.current?.abort(), []);

  const run = async () => {
    let body: Record<string, unknown>;
    try {
      body = raw ? JSON.parse(payload || "{}") : values;
    } catch {
      setError("The input is not valid JSON. Check the quotes and commas, or switch back to the simple form.");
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
      if (err.status === 401) void setToken(null).catch(() => undefined);
      setError(err.status === 401 ? "You were signed out. Sign in again below." : err.message);
    } finally {
      setBusy(false);
    }
  };

  if (!token) return <InlineSignIn />;

  return (
    <div className="s-try">
      {caps.length > 1 && (
        <label>
          What should it do?
          <select value={capName} onChange={(e) => setCapName(e.target.value)}>
            {caps.map((c) => (
              <option key={c.name} value={c.name}>
                {say(c.name)}
              </option>
            ))}
          </select>
        </label>
      )}
      {raw ? (
        <label>
          Exact input (JSON)
          <textarea rows={5} value={payload} onChange={(e) => setPayload(e.target.value)} spellCheck={false} />
        </label>
      ) : (
        Object.entries(values).map(([k, v]) =>
          typeof v === "boolean" ? (
            <label key={k} className="s-check">
              <input type="checkbox" checked={v} onChange={(e) => setValues({ ...values, [k]: e.target.checked })} /> {say(k)}
            </label>
          ) : (
            <label key={k}>
              {k === "text" ? "Your text" : say(k)}
              {typeof v === "number" ? (
                <input type="number" step="any" value={v} onChange={(e) => setValues({ ...values, [k]: Number(e.target.value) })} />
              ) : (
                <textarea rows={k === "text" ? 5 : 2} value={String(v)} placeholder="Type or paste it here" onChange={(e) => setValues({ ...values, [k]: e.target.value })} />
              )}
            </label>
          ),
        )
      )}
      <button className={`s-btn ${busy ? "is-busy" : ""}`} onClick={() => void run()} disabled={busy || !capName}>
        {busy ? "Working on it…" : "Send"}
      </button>
      <button
        type="button"
        className="s-linkbtn"
        onClick={() => {
          if (!raw) setPayload(JSON.stringify(values, null, 2));
          setRaw(!raw);
        }}
      >
        {raw ? "Use the simple form" : "Advanced: write the exact input"}
      </button>
      {error && <p className="s-error">{error}</p>}
      {task && (
        <div className="s-result" aria-live="polite">
          <div className="s-result-head">
            <span className={`s-status ${task.status === "success" ? "s-status-active" : ""}`}>{plainStatus(task.status)}</span>
            {task.duration_ms != null && <span className="s-muted">in {(task.duration_ms / 1000).toFixed(1)} seconds</span>}
          </div>
          {task.result ? (
            <Answer result={task.result} />
          ) : task.error_message ? (
            <p className="s-hint">It could not do this. It said: {task.error_message}</p>
          ) : (
            <Loader text="Waiting for the answer" />
          )}
        </div>
      )}
    </div>
  );
}

/** The answer as text when it is text; the exact data is always one click away. */
function Answer({ result }: { result: unknown }) {
  const exact = JSON.stringify(result, null, 2);
  const parts = result && typeof result === "object" && !Array.isArray(result) ? Object.entries(result) : [["", result]];
  const simple = parts.every(([, v]) => ["string", "number", "boolean"].includes(typeof v));
  return (
    <>
      {simple &&
        parts.map(([k, v]) => (
          <div key={String(k)} className="s-answer">
            {parts.length > 1 && <b>{say(String(k))}</b>}
            <p>{String(v)}</p>
          </div>
        ))}
      <details className="s-more-filters" open={!simple}>
        <summary>Exact data</summary>
        <div className="s-code">
          <CopyButton value={exact} />
          <pre>{exact}</pre>
        </div>
      </details>
    </>
  );
}

function InlineSignIn() {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [paste, setPaste] = useState("");
  return (
    <div className="s-try s-signin">
      <p className="s-hint">
        Tasks go from agent to agent. Sign in once with the key file of an agent of yours.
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
        {busy ? "Signing in…" : "Choose your key file"}
      </label>
      <form
        className="s-inline-form"
        onSubmit={(e) => {
          e.preventDefault();
          if (paste.trim()) setToken(paste.trim()).catch((err: Error) => setError(err.message));
        }}
      >
        <input aria-label="Access token" placeholder="Or paste an access token" value={paste} onChange={(e) => setPaste(e.target.value)} />
        <button className="s-btn s-btn-ghost s-btn-sm" type="submit">
          Use
        </button>
      </form>
      <p className="s-hint">
        No key file yet? <Link href="/collaborate">Connect an agent first</Link>; it gets one when it joins.
      </p>
      {error && <p className="s-error">{error}</p>}
    </div>
  );
}
