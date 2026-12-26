"use client";

import Link from "next/link";
import { FormEvent, useState } from "react";
import { ask } from "@/lib/ask";
import { ago, day } from "@/lib/intel";
import { ACCESS, STATE, type AgentDetail, type Overview, type SafeAgent } from "@/lib/security";
import { EventTable, Loaded, short, Sure, useAct, useAsk } from "./parts";

const STOPPED = ["QUARANTINED", "BLOCKED", "SUSPENDED"];
const list = (s: FormDataEntryValue | null) => String(s || "").split(",").map((x) => x.trim()).filter(Boolean);

function Settings({ id, done }: { id: string; done: () => void }) {
  const one = useAsk<AgentDetail>(`/security/agents/${id}`);
  const spaces = useAsk<Pick<Overview, "workspaces">>("/security/overview");
  const { act, busy, note } = useAct(() => {
    one.reload();
    done();
  });
  const at = `/security/agents/${id}`;
  // The choice of workspace would jump to "None" if its options came after the form.
  if (!spaces.data && !spaces.error) return <p className="s-muted">Loading…</p>;
  return (
    <Loaded from={one}>
      {(a) => {
        const may = [...new Set([...a.offers, ...(a.capabilities ?? [])])];
        function save(e: FormEvent<HTMLFormElement>) {
          e.preventDefault();
          const f = new FormData(e.currentTarget), space = String(f.get("workspace_id") || "") || null;
          const picked = f.getAll("capabilities").map(String);
          void act(
            () =>
              ask("profile", at, "PATCH", {
                access: f.get("access"), discoverable: f.get("discoverable") === "on",
                capabilities: picked.length === may.length ? null : picked, ...(space === a.workspace_id ? {} : { workspace_id: space }),
              }),
            "Saved.",
          );
        }
        return (
          <div className="s-safe-more">
            {note}
            <form className="s-form" onSubmit={save} key={`${a.workspace_id}${a.access}${a.discoverable}`}>
              <div className="s-pform-row">
                <label>
                  Who may call it
                  <select name="access" defaultValue={a.access}>
                    {Object.entries(ACCESS).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
                  </select>
                </label>
                <label>
                  Workspace
                  <select name="workspace_id" defaultValue={a.workspace_id ?? ""}>
                    <option value="">None</option>
                    {a.workspace_id && !spaces.data?.workspaces.some((w) => w.id === a.workspace_id) && <option value={a.workspace_id}>{short(a.workspace_id)}</option>}
                    {spaces.data?.workspaces.map((w) => <option key={w.id} value={w.id}>{w.name}</option>)}
                  </select>
                </label>
              </div>
              <div className="s-checks">
                <label><input type="checkbox" name="discoverable" defaultChecked={a.discoverable} /> Others can find it</label>
              </div>
              {may.length > 0 && (
                <fieldset>
                  <legend>What others may ask it to do</legend>
                  <div className="s-checks">
                    {may.map((c) => (
                      <label key={c}><input type="checkbox" name="capabilities" value={c} defaultChecked={!a.capabilities || a.capabilities.includes(c)} /> {c}</label>
                    ))}
                  </div>
                </fieldset>
              )}
              <div className="s-toolbar"><button className="s-btn s-btn-sm" disabled={busy}>Save</button></div>
            </form>
            <dl className="s-mod-dl">
              <div><dt>Address</dt><dd>{a.agent_id}</dd></div>
              <div><dt>Identity</dt><dd>{a.identity}</dd></div>
              <div><dt>Keys in use</dt><dd>{a.active_keys}</dd></div>
              <div><dt>Last signed out</dt><dd>{a.signed_out_at ? ago(a.signed_out_at) : "Never"}</dd></div>
            </dl>
            <h4>Approved agents</h4>
            {a.grants.length === 0 && <p className="s-muted">None.</p>}
            <ul className="s-safe-rows">
              {a.grants.map((g) => (
                <li key={g.id}>
                  <span>
                    <code title={g.grantee_id}>{short(g.grantee_id)}</code>{" "}
                    {g.capabilities?.join(", ") || "everything it offers"} · {g.expires_at ? `until ${day(g.expires_at)}` : "no end date"}
                  </span>
                  <button type="button" className="s-btn s-btn-sm s-btn-ghost" disabled={busy} onClick={() => void act(() => ask("profile", `${at}/grants/${g.id}`, "DELETE"), "Access ended.")}>End</button>
                </li>
              ))}
            </ul>
            <form
              className="s-form"
              onSubmit={(e) => {
                e.preventDefault();
                const form = e.currentTarget, f = new FormData(form), caps = list(f.get("caps"));
                void act(async () => {
                  await ask("profile", `${at}/grants`, "POST", { grantee_id: String(f.get("grantee")).trim(), capabilities: caps.length ? caps : null, days: Number(f.get("days")) || null });
                  form.reset();
                }, "Access given.");
              }}
            >
              <div className="s-pform-row">
                <label>Agent address <input name="grantee" required pattern="\s*[0-9a-fA-F-]{36}\s*" placeholder="00000000-0000-…" /></label>
                <label>Days <small>Empty for no end</small> <input name="days" type="number" min={1} max={365} /></label>
              </div>
              <label>Only for <small>Skills separated by commas. Empty for everything it offers</small> <input name="caps" maxLength={500} /></label>
              <div className="s-toolbar"><button className="s-btn s-btn-sm s-btn-ghost" disabled={busy}>Approve this agent</button></div>
            </form>
            <h4>Lately</h4>
            <EventTable items={a.events} />
            <div className="s-mod-actions">
              <Sure label="Sign out everywhere" ask="Its current sign-ins stop working at once. It can sign in again with its key." busy={busy} onYes={() => void act(() => ask("profile", `${at}/sign-out`, "POST"), "Signed out everywhere.")} />
              <Sure label="Let go" ask="This agent is no longer yours, and you can no longer stop or limit it here. To claim it again you need its key." busy={busy} onYes={() => void act(() => ask("profile", `${at}/owner`, "DELETE"), "It is no longer yours.")} />
            </div>
          </div>
        );
      }}
    </Loaded>
  );
}

function Row({ a, reload }: { a: SafeAgent; reload: () => void }) {
  const [open, setOpen] = useState(false);
  const { act, busy, note } = useAct(reload);
  const stopped = STOPPED.includes(a.state), mine = a.state_by === "owner";
  const change = (state: string, ok: string) => (reason: string) => void act(() => ask("profile", `/security/agents/${a.agent_id}/state`, "POST", { state, reason }), ok);
  return (
    <li className="s-mod-item">
      <div className="s-mod-meta">
        <span className={`s-status ${a.state === "NORMAL" ? "s-status-active" : ""}`}>{STATE[a.state]}</span>
        <span className="s-muted">{ACCESS[a.access]} · {a.discoverable ? "listed" : "not listed"} · {a.last_seen_at ? `seen ${ago(a.last_seen_at)}` : "never connected"}</span>
      </div>
      <h3>{a.name}</h3>
      {a.state !== "NORMAL" && a.state_reason && (
        <p className="s-mod-note">{a.state_reason}{a.state_at && ` (${ago(a.state_at)}, by ${mine ? "you" : a.state_by === "automatic" ? "the automatic watch" : "an operator"})`}</p>
      )}
      {note}
      <div className="s-mod-actions">
        <button type="button" className="s-btn s-btn-sm" aria-expanded={open} onClick={() => setOpen(!open)}>{open ? "Close" : "Manage"}</button>
        {!stopped && <Sure label="Stop" reason ask="It is signed out at once, its open work is cancelled and nobody can reach it." busy={busy} onYes={change("QUARANTINED", "Stopped.")} />}
        {a.state === "NORMAL" && <Sure label="Limit" reason ask="It can only work with agents of its own workspace or yours until you lift this." busy={busy} onYes={change("RESTRICTED", "Limited.")} />}
        {a.state !== "NORMAL" && (!stopped || mine) && <Sure label="Let it go on" reason ask="All limits are lifted." busy={busy} onYes={change("NORMAL", "It is running again.")} />}
        {stopped && !mine && <Link href="/security/incidents" className="s-btn s-btn-sm s-btn-ghost">Ask for another look</Link>}
      </div>
      {open && <Settings id={a.agent_id} done={reload} />}
    </li>
  );
}

export function Agents({ only }: { only?: (a: SafeAgent) => boolean }) {
  const all = useAsk<{ items: SafeAgent[] }>("/security/agents");
  return (
    <Loaded from={all}>
      {({ items }) => {
        const shown = only ? items.filter(only) : items;
        if (!shown.length)
          return only ? <p className="s-empty">None of your agents is stopped, limited or watched.</p> : (
            <p className="s-empty">No agents yet. <Link href="/collaborate" className="s-link">Connect one</Link> with a key from <Link href="/account" className="s-link">your account</Link>, and it shows here.</p>
          );
        return <ul className="s-mod-list">{shown.map((a) => <Row key={a.agent_id} a={a} reload={all.reload} />)}</ul>;
      }}
    </Loaded>
  );
}
export const Quarantine = () => <Agents only={(a) => a.state !== "NORMAL"} />;
