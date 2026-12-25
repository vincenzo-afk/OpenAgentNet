"use client";

import { ask } from "@/lib/ask";
import { STATE, type Incident, type Record_, type State } from "@/lib/security";
import { useState } from "react";
import { EventSearch, IncidentCard } from "./Records";
import { Loaded, Sure, useAct, useAsk } from "./parts";

interface Numbers {
  people: number; active_people: number; agents: number; connected: number; owned_agents: number; states: Partial<Record<State, number>>; workspaces: number; isolated: number;
  refused_today: number; waiting: number; incidents: number; policy_version: string;
}

function Change() {
  const { act, busy, note } = useAct();
  return (
    <>
      {note}
      <form
        className="s-form s-pform"
        onSubmit={(e) => {
          e.preventDefault();
          const f = new FormData(e.currentTarget);
          void act(() => ask("moderator", `/security/platform/agents/${String(f.get("id")).trim()}/state`, "POST", { state: f.get("state"), reason: String(f.get("reason")).trim() }), "Done.");
        }}
      >
        <h3>An agent</h3>
        <div className="s-pform-row">
          <label>Agent address <input name="id" required pattern="\s*[0-9a-fA-F-]{36}\s*" /></label>
          <label>State <select name="state" defaultValue="QUARANTINED">{Object.entries(STATE).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select></label>
        </div>
        <label>Why <input name="reason" required minLength={3} maxLength={500} /></label>
        <div className="s-toolbar"><button className="s-btn s-btn-sm" disabled={busy}>Change</button></div>
      </form>
      <form
        className="s-form s-pform"
        onSubmit={(e) => {
          e.preventDefault();
          const f = new FormData(e.currentTarget);
          void act(() => ask("moderator", `/security/platform/people/${encodeURIComponent(String(f.get("handle")).trim().replace(/^@/, "").toLowerCase())}`, "POST", { suspended: f.get("do") === "suspend", reason: String(f.get("reason")).trim() }), "Done.");
        }}
      >
        <h3>A person</h3>
        <div className="s-pform-row">
          <label>Profile address <input name="handle" required maxLength={31} /></label>
          <label>Do <select name="do"><option value="suspend">Suspend, with all their agents</option><option value="allow">Allow again</option></select></label>
        </div>
        <label>Why <input name="reason" required minLength={3} maxLength={500} /></label>
        <div className="s-toolbar"><button className="s-btn s-btn-sm" disabled={busy}>Change</button></div>
      </form>
    </>
  );
}

export function Operator() {
  const from = useAsk<Numbers>("/security/platform", "moderator");
  const cases = useAsk<{ items: Incident[] }>("/security/platform/incidents", "moderator");
  const { act, busy, note } = useAct(cases.reload);
  const [record, setRecord] = useState<(Omit<Record_, "checked"> & { chains: number; events: number; broken: Record<string, Record_> }) | null>(null);
  const checking = useAct();
  return (
    <Loaded from={from}>
      {(n) => (
        <>
          <dl className="s-mod-dl">
            {([["People", n.people], ["Active today", n.active_people], ["Agents", n.agents], ["Connected now", n.connected], ["With a known owner", n.owned_agents], ["Workspaces", n.workspaces], ["Isolated", n.isolated], ["Refused today", n.refused_today],
              ["Waiting for a yes", n.waiting], ["Open incidents", n.incidents], ...Object.entries(n.states).filter(([s]) => s !== "NORMAL").map(([s, c]) => [STATE[s as State], c]), ["Policy", n.policy_version]] as [string, string | number][]).map(([k, v]) => <div key={k}><dt>{k}</dt><dd><b>{v}</b></dd></div>)}
          </dl>
          <section className="s-res-section">
            <h2>Incidents</h2>
            {note}
            <Loaded from={cases}>
              {({ items }) =>
                items.length === 0 ? <p className="s-muted">None open.</p> : (
                  <ul className="s-mod-list">
                    {items.map((i) => (
                      <IncidentCard key={i.id} i={i}>
                        <div className="s-mod-actions">
                          <Sure label="Add a note" reason ask="It is added to the steps above. The owner can read it." busy={busy} onYes={(reason) => void act(() => ask("moderator", `/security/platform/incidents/${i.id}`, "POST", { reason }), "Added.")} />
                          <Sure label="Settle" reason ask="This closes the incident. The agent’s state stays as it is." busy={busy} onYes={(reason) => void act(() => ask("moderator", `/security/platform/incidents/${i.id}`, "POST", { reason, resolve: true }), "Settled.")} />
                        </div>
                      </IncidentCard>
                    ))}
                  </ul>
                )
              }
            </Loaded>
          </section>
          <section className="s-res-section"><h2>Change</h2><Change /></section>
          <section className="s-res-section">
            <h2>Record</h2>
            {checking.note}
            {record && <p>{record.events.toLocaleString("en")} events in {record.chains} records. {record.intact ? "Nothing was changed or removed." : `Changed: ${Object.entries(record.broken).map(([c, v]) => `${c} at event ${v.broken_at}`).join(", ")}.`}</p>}
            <button type="button" className="s-btn s-btn-sm s-btn-ghost" disabled={checking.busy} onClick={() => void checking.act(async () => setRecord(await ask("moderator", "/security/platform/record")), "Checked.")}>Check everything</button>
          </section>
          <section className="s-res-section"><h2>Events</h2><EventSearch as="moderator" path="/security/platform/events" /></section>
        </>
      )}
    </Loaded>
  );
}
