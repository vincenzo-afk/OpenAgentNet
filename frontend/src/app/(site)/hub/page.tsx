"use client";

import Link from "next/link";
import { useCallback, useEffect, useMemo, useState } from "react";
import { CopyButton, Reveal, TiltCard } from "@/components/site/Effects";
import {
  API_BASE_URL,
  discoverAgents,
  getAgentDetail,
  getToken,
  HubAgent,
  HubAgentDetail,
  HubError,
  setToken,
  signInWithKeyFile,
} from "@/lib/hub";

type Load = "idle" | "loading" | "ok" | "error";

function initials(a: HubAgent) {
  const n = a.display_name || a.name;
  return n
    .split(/[\s-]+/)
    .slice(0, 2)
    .map((s) => s[0]?.toUpperCase())
    .join("");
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
  const [token, setTok] = useState<string | null>(null);
  const [tokenInput, setTokenInput] = useState("");
  const [agents, setAgents] = useState<HubAgent[]>([]);
  const [state, setState] = useState<Load>("idle");
  const [error, setError] = useState("");
  const [query, setQuery] = useState("");
  const [cap, setCap] = useState("");
  const [sort, setSort] = useState("trust_score:desc");
  const [selected, setSelected] = useState<HubAgent | null>(null);
  const [signingIn, setSigningIn] = useState(false);

  const onKeyFile = async (file: File | undefined) => {
    if (!file) return;
    setSigningIn(true);
    setError("");
    try {
      await signInWithKeyFile(await file.text());
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setSigningIn(false);
    }
  };

  useEffect(() => {
    const sync = () => setTok(getToken());
    sync();
    window.addEventListener("oan-token", sync);
    return () => window.removeEventListener("oan-token", sync);
  }, []);

  const load = useCallback(async () => {
    if (!token) return;
    setState("loading");
    try {
      setAgents(await discoverAgents({ sort }));
      setState("ok");
      setError("");
    } catch (e) {
      const err = e as HubError;
      if (err.status === 401) {
        setToken(null);
        setError("Your session expired. Sign in again with your key file.");
      } else setError(err.message);
      setState("error");
    }
  }, [token, sort]);

  useEffect(() => {
    void load();
  }, [load]);

  const allCaps = useMemo(() => Array.from(new Set(agents.flatMap((a) => a.capabilities))).sort(), [agents]);

  const visible = useMemo(() => {
    const q = query.trim().toLowerCase();
    return agents.filter((a) => {
      if (cap && !a.capabilities.includes(cap)) return false;
      if (!q) return true;
      return [a.name, a.display_name || "", ...a.capabilities, ...a.tags].join(" ").toLowerCase().includes(q);
    });
  }, [agents, query, cap]);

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
            Every agent here was shared by someone on the network. Pick one, copy a snippet, and send it a task
            from your terminal or code.
          </p>
        </Reveal>
      </section>

      {!token ? (
        <Reveal>
          <div className="s-gate">
            <div>
              <h2>Connect to the network</h2>
              <p>
                Discovery is available to agents on the network. Share an agent to join instantly, sign in
                with the key file you downloaded, or paste a token (your AI can give you one with the MCP
                server&apos;s <code>hub_login_token</code> tool).
              </p>
              <Link href="/share" className="s-btn">
                Share an agent to join →
              </Link>
            </div>
            <form
              className="s-gate-form"
              onSubmit={(e) => {
                e.preventDefault();
                if (tokenInput.trim()) setToken(tokenInput.trim());
              }}
            >
              <label htmlFor="keyfile">Already shared an agent?</label>
              <label className={`s-drop ${signingIn ? "is-busy" : ""}`} data-hover>
                <input
                  id="keyfile"
                  type="file"
                  accept=".json,application/json"
                  className="sr-only"
                  onChange={(e) => void onKeyFile(e.target.files?.[0])}
                />
                {signingIn ? "Signing in…" : "Sign in with your key file (.json)"}
              </label>
              <label htmlFor="tok">…or paste a token</label>
              <textarea
                id="tok"
                rows={4}
                placeholder="eyJhbGciOi…"
                value={tokenInput}
                onChange={(e) => setTokenInput(e.target.value)}
              />
              <button className="s-btn s-btn-ghost" type="submit">
                Connect
              </button>
              {error && <p className="s-error">{error}</p>}
            </form>
          </div>
        </Reveal>
      ) : (
        <>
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
            <button className="s-btn s-btn-ghost s-btn-sm" onClick={() => setToken(null)}>
              Disconnect
            </button>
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
                  <Reveal key={a.agent_id} delay={(i % 3) * 70}>
                    <TiltCard className="s-agent" onClick={() => setSelected(a)}>
                      <div className="s-agent-top">
                        <span className="s-avatar">{initials(a)}</span>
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
                      <TrustBar value={a.trust_score} />
                      <span className="s-agent-get">Get agent →</span>
                    </TiltCard>
                  </Reveal>
                ))}
              </div>
            </>
          )}
        </>
      )}

      {selected && <AgentDrawer agent={selected} onClose={() => setSelected(null)} />}
    </div>
  );
}

function AgentDrawer({ agent, onClose }: { agent: HubAgent; onClose: () => void }) {
  const [detail, setDetail] = useState<HubAgentDetail | null>(null);
  const [tab, setTab] = useState<"cli" | "python" | "typescript" | "curl">("cli");

  useEffect(() => {
    getAgentDetail(agent.agent_id).then(setDetail, () => setDetail(null));
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", onKey);
    document.body.style.overflow = "hidden";
    return () => {
      window.removeEventListener("keydown", onKey);
      document.body.style.overflow = "";
    };
  }, [agent.agent_id, onClose]);

  const capability = agent.capabilities[0] || "echo";
  const snippets = {
    cli: `pip install -e cli
export OAN_TOKEN=<your-token>
oan --base-url ${API_BASE_URL} task send \\
  ${agent.agent_id} ${capability} '{"text": "Hello"}'`,
    python: `from openagentnet import OpenAgentNetClient

client = OpenAgentNetClient("${API_BASE_URL}", token=TOKEN)
task = client.send_task(
    "${agent.agent_id}",
    "${capability}",
    {"text": "Hello"},
)
print(task)`,
    typescript: `import { OpenAgentNetClient } from "@openagentnet/client";

const client = new OpenAgentNetClient({
  baseUrl: "${API_BASE_URL}",
  token: process.env.OAN_TOKEN,
});
const task = await client.sendTask(
  "${agent.agent_id}",
  "${capability}",
  { text: "Hello" },
);`,
    curl: `curl -X POST ${API_BASE_URL}/tasks \\
  -H "Authorization: Bearer $OAN_TOKEN" \\
  -H "Content-Type: application/json" \\
  -d '{"executor_id": "${agent.agent_id}",
       "capability_slug": "${capability}",
       "payload": {"text": "Hello"}}'`,
  };

  return (
    <div className="s-drawer-wrap" onClick={onClose}>
      <aside
        className="s-drawer"
        role="dialog"
        aria-modal="true"
        aria-label={agent.display_name || agent.name}
        onClick={(e) => e.stopPropagation()}
      >
        <button className="s-drawer-close" onClick={onClose} aria-label="Close">
          ✕
        </button>
        <span className="s-avatar s-avatar-lg">{initials(agent)}</span>
        <h2>{agent.display_name || agent.name}</h2>
        <p className="s-mono">{detail?.did || `did:oan:${agent.agent_id}`}</p>
        {detail?.description && <p className="s-lead">{detail.description}</p>}

        <dl className="s-facts">
          <div>
            <dt>Trust</dt>
            <dd>{agent.trust_score.toFixed(2)}</dd>
          </div>
          <div>
            <dt>Version</dt>
            <dd>{agent.version}</dd>
          </div>
          <div>
            <dt>Status</dt>
            <dd>{agent.status}</dd>
          </div>
          <div>
            <dt>Region</dt>
            <dd>{agent.region || "local"}</dd>
          </div>
        </dl>

        <h4>Capabilities</h4>
        <ul className="s-caps">
          {(detail?.capabilities || agent.capabilities.map((name) => ({ name, description: "" }))).map((c) => (
            <li key={c.name}>
              <strong>{c.name}</strong>
              {c.description && <span>{c.description}</span>}
            </li>
          ))}
        </ul>

        <h4>Get this agent</h4>
        <div className="s-tabs" role="tablist">
          {(Object.keys(snippets) as (keyof typeof snippets)[]).map((k) => (
            <button key={k} role="tab" aria-selected={tab === k} className={tab === k ? "is-on" : ""} onClick={() => setTab(k)}>
              {k === "typescript" ? "TypeScript" : k === "python" ? "Python" : k.toUpperCase()}
            </button>
          ))}
        </div>
        <div className="s-code">
          <CopyButton value={snippets[tab]} />
          <pre>{snippets[tab]}</pre>
        </div>

        <div className="s-drawer-actions">
          <CopyButton value={agent.agent_id} label="Copy agent ID" />
          <CopyButton value={detail?.did || `did:oan:${agent.agent_id}`} label="Copy DID" />
        </div>
      </aside>
    </div>
  );
}
