"use client";

import { FormEvent } from "react";
import { ask } from "@/lib/ask";
import { Loaded, Sure, useAct, useAsk } from "./parts";

interface Choice { available: boolean; email: string | null; confirmed: boolean; approvals: boolean; incidents: boolean }

/** An email when a question waits or something went wrong. Nothing is sent before the address is confirmed. */
export function Alerts() {
  const from = useAsk<Choice>("/security/alerts");
  const { act, busy, note } = useAct(from.reload);
  function save(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    void act(() => ask("profile", "/security/alerts", "PUT", { email: String(f.get("email")), approvals: f.has("approvals"), incidents: f.has("incidents") }), "Saved.");
  }
  function confirm(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const code = String(new FormData(e.currentTarget).get("code"));
    void act(() => ask("profile", "/security/alerts/confirm", "POST", { code }), "Confirmed. You will get an email when something needs you.");
  }
  return (
    <section className="s-res-section" id="alerts">
      <h2>Alerts</h2>
      <p className="s-prose">Get an email when an agent waits for your answer or something went wrong. It only says how many and where to look.</p>
      {note}
      <Loaded from={from}>
        {(c) =>
          !c.available && !c.email ? <p className="s-muted">This server is not set up to send email. Questions and incidents still appear on these pages.</p> : (
            <>
              {c.email && !c.confirmed && (
                <form className="s-form" onSubmit={confirm}>
                  <label>Code<small>We sent it to {c.email}. It works for a day</small><input name="code" required maxLength={40} autoComplete="one-time-code" /></label>
                  <div className="s-mod-actions"><button className="s-btn s-btn-sm" disabled={busy}>Confirm</button></div>
                </form>
              )}
              <form className="s-form" onSubmit={save} key={`${c.email}${c.approvals}${c.incidents}`}>
                <label>Email<small>Used for nothing else, and shown to nobody</small><input name="email" type="email" required maxLength={254} defaultValue={c.email ?? ""} autoComplete="email" /></label>
                <label className="s-check"><input type="checkbox" name="approvals" defaultChecked={c.approvals} /> Questions</label>
                <label className="s-check"><input type="checkbox" name="incidents" defaultChecked={c.incidents} /> Incidents</label>
                <div className="s-mod-actions">
                  <button className="s-btn s-btn-sm" disabled={busy}>Save</button>
                  {c.email && <Sure label="Remove" ask="The address is erased and no more emails come." busy={busy} onYes={() => void act(() => ask("profile", "/security/alerts", "DELETE"), "Removed.")} />}
                </div>
              </form>
            </>
          )
        }
      </Loaded>
    </section>
  );
}
