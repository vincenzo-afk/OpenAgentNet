"use client";

import { FormEvent, useState } from "react";
import { ask } from "@/lib/ask";

interface Found { suspicious: boolean; wording: string[]; secrets: string[]; personal: string[]; complete: boolean }
const words = (list: string[]) => list.map((w) => w.replace(/[-_]/g, " ")).join(", ");

export function CheckText() {
  const [found, setFound] = useState<Found | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  async function send(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const text = String(new FormData(e.currentTarget).get("text") || "");
    setBusy(true);
    setError("");
    setFound(null);
    try {
      setFound(await ask<Found>(null, "/security/check", "POST", { text }));
    } catch (err) {
      setError((err as Error).message);
    }
    setBusy(false);
  }
  return (
    <form className="s-form s-pform" onSubmit={send}>
      <label>
        Text <small>It is checked with fixed rules, not by an AI, and it is not stored</small>
        <textarea name="text" rows={8} required maxLength={100000} />
      </label>
      <div className="s-toolbar"><button className="s-btn s-btn-sm" disabled={busy}>{busy ? "Checking…" : "Check"}</button></div>
      {error && <p className="s-error" role="alert">{error}</p>}
      {found && (
        <div role="status">
          <dl className="s-mod-dl">
            <div><dt>Orders for an AI</dt><dd>{found.wording.length ? words(found.wording) : "None found"}</dd></div>
            <div><dt>Passwords or keys</dt><dd>{found.secrets.length ? words(found.secrets) : "None found"}</dd></div>
            <div><dt>Personal data</dt><dd>{found.personal.length ? words(found.personal) : "None found"}</dd></div>
          </dl>
          {!found.complete && <p className="s-warn">The text was too long to check all of it.</p>}
          <p className="s-muted">Rules know common patterns only. “None found” does not prove that a text is safe.</p>
        </div>
      )}
    </form>
  );
}
