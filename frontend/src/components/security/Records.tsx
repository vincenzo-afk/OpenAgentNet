"use client";

import Link from "next/link";
import { FormEvent, useState } from "react";
import { ask } from "@/lib/ask";
import { ago } from "@/lib/intel";
import type { Incident, Loan, Overview as Numbers, Question, Record_, Remembered, SafeAgent, SafeEvent } from "@/lib/security";
import { authed } from "@/lib/session";
import { Alerts } from "./Alerts";
import { EventTable, Loaded, short, Sure, useAct, useAsk } from "./parts";

export function Overview() {
  const from = useAsk<Numbers>("/security/overview");
  return (
    <Loaded from={from}>
      {(o) => {
        const figures: [string, number, string][] = [
          ["Agents", o.agents, "agents"], ["Connected now", o.connected, "agents"], ["Stopped", o.stopped, "quarantine"], ["Watched or limited", o.watched, "quarantine"],
          ["Refused today", o.refused_today, "events"], ["Suspicious today", o.suspicious_today, "events"], ["Waiting for your answer", o.waiting + o.memories_waiting, "permissions"], ["Open incidents", o.incidents, "incidents"],
        ];
        return (
          <>
            <div className="s-count-grid">
              {figures.map(([name, n, to]) => <Link key={name} href={`/security/${to}`}><span>{name}</span><strong>{n}</strong></Link>)}
            </div>
            {o.open_to_everyone > 0 && (
              <p className="s-warn">{o.open_to_everyone} of your agents can be called by everyone on the network. <Link href="/security/agents" className="s-link">Change this</Link></p>
            )}
            {o.old_keys.length > 0 && <p className="s-warn">{o.old_keys.length} of your agents use a key older than 180 days. Make new ones and end the old ones.</p>}
            <section className="s-res-section">
              <h2>Workspaces</h2>
              {o.workspaces.length === 0 && <p className="s-muted">None yet.</p>}
              <ul className="s-safe-rows">{o.workspaces.map((w) => <li key={w.id}><span>{w.name}</span><span className="s-muted">{w.role}{w.isolated && " · isolated"}</span></li>)}</ul>
              <p><Link href="/workspace/security" className="s-btn s-btn-sm s-btn-ghost">Manage workspaces</Link></p>
            </section>
            <Alerts />
          </>
        );
      }}
    </Loaded>
  );
}

function Questions() {
  const from = useAsk<{ items: Question[] }>("/security/approvals");
  const { act, busy, note } = useAct(from.reload);
  const answer = (q: Question, approve: boolean, always = false) => void act(() => ask("profile", `/security/approvals/${q.id}`, "POST", { approve, always }), approve ? "Allowed." : "Refused.");
  return (
    <section className="s-res-section">
      <h2>Questions</h2>
      {note}
      <Loaded from={from}>
        {({ items }) =>
          items.length === 0 ? <p className="s-muted">Nothing waits for you.</p> : (
            <ul className="s-mod-list">
              {items.map((q) => (
                <li key={q.id} className="s-mod-item">
                  <h3>{q.agent ?? short(q.agent_id)}{q.target_id && <> to {q.target ?? short(q.target_id)}</>}</h3>
                  <p>{q.operation}{q.subject && <>: <b>{q.subject}</b></>}</p>
                  <p className="s-mod-note">{q.reason}</p>
                  <p className="s-muted">Asked {ago(q.created_at)}. A yes counts once, for exactly this request.</p>
                  <div className="s-mod-actions">
                    <button type="button" className="s-btn s-btn-sm" disabled={busy} onClick={() => answer(q, true)}>Allow once</button>
                    {q.target_id && q.operation !== "tool.use" && <Sure label="Always allow" ask="This agent may then call the other one for this without asking, until you end it on the Agents page." busy={busy} onYes={() => answer(q, true, true)} />}
                    <button type="button" className="s-btn s-btn-sm s-btn-ghost" disabled={busy} onClick={() => answer(q, false)}>Refuse</button>
                  </div>
                </li>
              ))}
            </ul>
          )
        }
      </Loaded>
    </section>
  );
}

function Memories() {
  const [trust, setTrust] = useState("pending");
  const from = useAsk<{ items: Remembered[] }>(`/security/memories?trust=${trust}`);
  const { act, busy, note } = useAct(from.reload);
  const judge = (m: Remembered, body: object, ok: string) => void act(() => ask("profile", `/security/memories/${m.id}`, "POST", body), ok);
  return (
    <section className="s-res-section">
      <h2>Memories</h2>
      <p className="s-prose">What came from other agents is kept apart until you say it is good.</p>
      <div className="s-tabs">
        {[["pending", "Waiting"], ["unverified", "Unchecked"], ["verified", "Good"], ["rejected", "Refused"]].map(([k, v]) => (
          <button key={k} type="button" className={trust === k ? "is-on" : ""} aria-pressed={trust === k} onClick={() => setTrust(k)}>{v}</button>
        ))}
      </div>
      {note}
      <Loaded from={from}>
        {({ items }) =>
          items.length === 0 ? <p className="s-muted">None.</p> : (
            <ul className="s-mod-list">
              {items.map((m) => (
                <li key={m.id} className="s-mod-item">
                  <h3>{m.namespace}/{m.key}</h3>
                  <pre className="s-mod-note">{JSON.stringify(m.data, null, 1)}</pre>
                  <p className="s-muted">From {m.origin}{m.source_agent_id && ` (${short(m.source_agent_id)})`} · version {m.version} · {ago(m.updated_at)}</p>
                  <div className="s-mod-actions">
                    {m.trust !== "verified" && <button type="button" className="s-btn s-btn-sm" disabled={busy} onClick={() => judge(m, { good: true }, "Marked as good.")}>Good</button>}
                    {m.trust !== "rejected" && <button type="button" className="s-btn s-btn-sm s-btn-ghost" disabled={busy} onClick={() => judge(m, { good: false }, "Refused.")}>Refuse</button>}
                    {m.version > 1 && <Sure label="Go back a version" ask={`Version ${m.version - 1} is used again. The present one stays in the history.`} busy={busy} onYes={() => judge(m, { version: m.version - 1 }, "The earlier version is back.")} />}
                  </div>
                </li>
              ))}
            </ul>
          )
        }
      </Loaded>
    </section>
  );
}

function Loans() {
  const from = useAsk<{ items: Loan[] }>("/security/delegations");
  const agents = useAsk<{ items: SafeAgent[] }>("/security/agents");
  const { act, busy, note } = useAct(from.reload);
  const name = (id: string) => agents.data?.items.find((a) => a.agent_id === id)?.name ?? short(id);
  return (
    <section className="s-res-section">
      <h2>Lent access</h2>
      {note}
      <Loaded from={from}>
        {({ items }) =>
          items.length === 0 ? <p className="s-muted">None of your agents lent or borrowed access.</p> : (
            <ul className="s-safe-rows">
              {items.map((d) => {
                const over = d.revoked_at ? "taken back" : new Date(d.expires_at) < new Date() ? "ended" : null;
                return (
                  <li key={d.id}>
                    <span>
                      {d.root_id !== d.from_id && `${name(d.root_id)} → … → `}{name(d.from_id)} → {name(d.to_id)}: {d.capabilities.join(", ")}
                      <small className="s-muted"> · {over ?? `until ${new Date(d.expires_at).toLocaleString()}`}</small>
                    </span>
                    {!over && <Sure label="Take back" ask="Anything lent on from this ends too." busy={busy} onYes={() => void act(() => ask("profile", `/security/delegations/${d.id}`, "DELETE"), "Taken back.")} />}
                  </li>
                );
              })}
            </ul>
          )
        }
      </Loaded>
    </section>
  );
}
export const Permissions = () => <><Questions /><Memories /><Loans /></>;

/** The filters are the same for a person and for an operator. */
export function EventSearch({ as, path }: { as: "profile" | "moderator"; path: string }) {
  const [query, setQuery] = useState("");
  const [page, setPage] = useState(1);
  const from = useAsk<{ items: SafeEvent[]; total: number; per_page: number }>(`${path}?page=${page}${query}`, as);
  function search(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const q = new URLSearchParams();
    new FormData(e.currentTarget).forEach((v, k) => v && q.set(k, k === "since" ? new Date(String(v)).toISOString() : String(v).trim()));
    setPage(1);
    setQuery(q.size ? `&${q}` : "");
  }
  return (
    <>
      <form className="s-form s-safe-filters" onSubmit={search}>
        <label>Words <input name="q" maxLength={80} /></label>
        <label>
          Result
          <select name="decision" defaultValue=""><option value="">All</option><option value="ALLOW">Allowed</option><option value="DENY">Refused</option><option value="REQUIRE_APPROVAL">Asked</option><option value="RESTRICT">Limited</option><option value="QUARANTINE">Stopped</option></select>
        </label>
        <label>
          Risk
          <select name="risk" defaultValue=""><option value="">All</option>{["low", "medium", "high", "critical"].map((r) => <option key={r} value={r}>{r}</option>)}</select>
        </label>
        <label>Since <input name="since" type="date" /></label>
        <button className="s-btn s-btn-sm">Filter</button>
      </form>
      <Loaded from={from}>
        {(d) => {
          const pages = Math.max(1, Math.ceil(d.total / d.per_page));
          return (
            <>
              <p className="s-count">{d.total.toLocaleString("en")} events</p>
              <EventTable items={d.items} />
              {pages > 1 && (
                <div className="s-mod-actions">
                  <button type="button" className="s-btn s-btn-sm s-btn-ghost" disabled={page <= 1} onClick={() => setPage(page - 1)}>Newer</button>
                  <span className="s-muted">Page {page} of {pages}</span>
                  <button type="button" className="s-btn s-btn-sm s-btn-ghost" disabled={page >= pages} onClick={() => setPage(page + 1)}>Older</button>
                </div>
              )}
            </>
          );
        }}
      </Loaded>
    </>
  );
}
export const Events = () => <EventSearch as="profile" path="/security/events" />;

export function IncidentCard({ i, children }: { i: Incident; children?: React.ReactNode }) {
  return (
    <li className="s-mod-item">
      <div className="s-mod-meta"><span className="s-tag">{i.status}</span><span className="s-muted">{i.severity} · {ago(i.created_at)}{i.agent_id && ` · agent ${short(i.agent_id)}`}</span></div>
      <h3>{i.title}</h3>
      <ol className="s-safe-steps">
        {i.timeline.map((t, n) => <li key={n}><time dateTime={t.at} className="s-muted">{new Date(t.at).toLocaleString()}</time> <b>{short(t.by)}</b> {t.text}</li>)}
      </ol>
      {children}
    </li>
  );
}
export function Incidents() {
  const from = useAsk<{ items: Incident[] }>("/security/incidents");
  const { act, busy, note } = useAct(from.reload);
  return (
    <>
      {note}
      <Loaded from={from}>
        {({ items }) =>
          items.length === 0 ? <p className="s-empty">No incidents.</p> : (
            <ul className="s-mod-list">
              {items.map((i) => (
                <IncidentCard key={i.id} i={i}>
                  {i.status !== "resolved" && (
                    <div className="s-mod-actions">
                      <Sure label="Ask for another look" reason ask="An operator reads what you write. Until then the agent stays as it is." busy={busy} onYes={(reason) => void act(() => ask("profile", `/security/incidents/${i.id}/appeal`, "POST", { reason }), "Sent to the operators.")} />
                    </div>
                  )}
                </IncidentCard>
              ))}
            </ul>
          )
        }
      </Loaded>
    </>
  );
}

function Check({ w }: { w: { id: string; name: string } }) {
  const [r, setR] = useState<Record_ | null>(null);
  const { act, busy, note } = useAct();
  return (
    <li>
      <span>
        {w.name}
        {r && <small className="s-muted"> · {r.checked.toLocaleString("en")} events read. {r.intact ? "Nothing was changed or removed." : `Something was changed at event ${r.broken_at}.`}</small>}
        {!r && note}
      </span>
      <button type="button" className="s-btn s-btn-sm s-btn-ghost" disabled={busy} onClick={() => void act(async () => setR(await ask<Record_>("profile", `/security/workspaces/${w.id}/record`)), "Checked.")}>Check</button>
    </li>
  );
}
export function Audit() {
  const from = useAsk<Numbers>("/security/overview");
  const { act, busy, note } = useAct();
  const copy = (form: "csv" | "json") =>
    void act(async () => {
      const r = await authed("profile", `/security/events/export?form=${form}`);
      if (!r.ok) throw new Error(`The copy could not be made (error ${r.status}).`);
      const url = URL.createObjectURL(await r.blob()), a = document.createElement("a");
      Object.assign(a, { href: url, download: `security-events.${form}` }).click();
      URL.revokeObjectURL(url);
    }, "Downloaded.");
  return (
    <Loaded from={from}>
      {(o) => {
        const may = o.workspaces.filter((w) => ["owner", "admin", "operator"].includes(w.role));
        return (
          <>
            <section className="s-res-section">
              <h2>Record</h2>
              <p className="s-prose">Every entry is sealed together with the one before it, so a changed or missing entry shows.</p>
              {may.length === 0 ? <p className="s-muted">Workspaces have a record of their own to check. You have none yet; the platform’s record is checked by its operators.</p> : <ul className="s-safe-rows">{may.map((w) => <Check key={w.id} w={w} />)}</ul>}
            </section>
            <section className="s-res-section">
              <h2>Copy</h2>
              <p className="s-prose">The newest 10,000 events you may see.</p>
              {note}
              <div className="s-mod-actions">
                <button type="button" className="s-btn s-btn-sm" disabled={busy} onClick={() => copy("csv")}>Table</button>
                <button type="button" className="s-btn s-btn-sm s-btn-ghost" disabled={busy} onClick={() => copy("json")}>JSON</button>
              </div>
            </section>
          </>
        );
      }}
    </Loaded>
  );
}
