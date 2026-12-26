"use client";

import { FormEvent } from "react";
import { ask } from "@/lib/ask";
import { Loaded, Sure, useAct, useAsk } from "./parts";

interface Choice { available: boolean; on: boolean; approvals: boolean; incidents: boolean }

/** An email when a question waits or something went wrong. It goes to the address of the sign-in, which Clerk keeps. */
export function Alerts() {
  const from = useAsk<Choice>("/security/alerts");
  const { act, busy, note } = useAct(from.reload);
  function save(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    void act(() => ask("profile", "/security/alerts", "PUT", { approvals: f.has("approvals"), incidents: f.has("incidents") }), "Saved.");
  }
  return (
    <section className="s-res-section" id="alerts">
      <h2>Alerts</h2>
      <p className="s-prose">Get an email when an agent waits for your answer or something went wrong. It goes to the address you sign in with, and only says how many and where to look.</p>
      {note}
      <Loaded from={from}>
        {(c) =>
          !c.available && !c.on ? <p className="s-muted">This server is not set up to send email. Questions and incidents still appear on these pages.</p> : (
            <>
              <form className="s-form" onSubmit={save} key={`${c.on}${c.approvals}${c.incidents}`}>
                <label className="s-check"><input type="checkbox" name="approvals" defaultChecked={c.approvals} /> Questions</label>
                <label className="s-check"><input type="checkbox" name="incidents" defaultChecked={c.incidents} /> Incidents</label>
                <div className="s-mod-actions">
                  <button className="s-btn s-btn-sm" disabled={busy}>Save</button>
                  {c.on && <Sure label="Turn off" ask="No more emails about your agents." busy={busy} onYes={() => void act(() => ask("profile", "/security/alerts", "DELETE"), "Turned off.")} />}
                </div>
              </form>
            </>
          )
        }
      </Loaded>
    </section>
  );
}
