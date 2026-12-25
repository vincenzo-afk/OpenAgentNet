"use client";

import { ReactNode, useCallback, useEffect, useState } from "react";
import { ask, type Refusal } from "@/lib/ask";
import { ago } from "@/lib/intel";
import { DECISION, type SafeEvent } from "@/lib/security";
import type { Kind } from "@/lib/session";

/** Loads one address, and again when asked. */
export function useAsk<T>(path: string | null, as: Kind | null = "profile") {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<Refusal | null>(null);
  const [turn, setTurn] = useState(0);
  useEffect(() => {
    if (!path) return;
    let current = true;
    ask<T>(as, path).then(
      (d) => current && (setData(d), setError(null)),
      (e: Refusal) => current && setError(e),
    );
    return () => void (current = false);
  }, [path, as, turn]);
  return { data, error, reload: useCallback(() => setTurn((n) => n + 1), []) };
}

/** Runs one change at a time and says how it went. */
export function useAct(after?: () => void) {
  const [msg, setMsg] = useState<{ ok?: string; error?: string }>({});
  const [busy, setBusy] = useState(false);
  async function act(fn: () => Promise<unknown>, ok: string) {
    setBusy(true);
    setMsg({});
    try {
      await fn();
      setMsg({ ok });
      after?.();
    } catch (e) {
      setMsg({ error: (e as Error).message });
    }
    setBusy(false);
  }
  const note = msg.error ? <p className="s-error" role="alert">{msg.error}</p> : msg.ok ? <p className="s-note" role="status">{msg.ok}</p> : null;
  return { act, busy, note };
}

export function Loaded<T>({ from, children }: { from: { data: T | null; error: Refusal | null; reload: () => void }; children: (d: T) => ReactNode }) {
  if (from.data) return <>{children(from.data)}</>;
  if (!from.error) return <p className="s-muted">Loading…</p>;
  // The preview on one's own computer has no agent network behind it.
  if (from.error.status === 503)
    return (
      <p className="s-empty">
        The agent network is not running here, so there are no agents to protect yet. This page fills up once the full server runs. Policies and Check work without it.
      </p>
    );
  return (
    <>
      <p className="s-error" role="alert">{from.error.message}</p>
      <button type="button" className="s-btn s-btn-sm" onClick={from.reload}>Try again</button>
    </>
  );
}

/** A button that asks for a reason, or just a second click, before it does something that hurts. */
export function Sure({ label, ask: question, reason, busy, onYes }: { label: string; ask: string; reason?: boolean; busy: boolean; onYes: (reason: string) => void }) {
  const [open, setOpen] = useState(false);
  if (!open)
    return <button type="button" className="s-btn s-btn-sm s-btn-ghost" disabled={busy} onClick={() => setOpen(true)}>{label}</button>;
  return (
    <form
      className="s-form s-sure"
      onSubmit={(e) => {
        e.preventDefault();
        onYes(String(new FormData(e.currentTarget).get("reason") || "").trim());
        setOpen(false);
      }}
    >
      <p>{question}</p>
      {reason && (
        <label>
          Why
          <input name="reason" required minLength={3} maxLength={500} autoFocus />
        </label>
      )}
      <div className="s-mod-actions">
        <button className="s-btn s-btn-sm" disabled={busy}>{label}</button>
        <button type="button" className="s-btn s-btn-sm s-btn-ghost" onClick={() => setOpen(false)}>Cancel</button>
      </div>
    </form>
  );
}

export const short = (id: string | null) => (id && /^[0-9a-f-]{36}$/.test(id) ? id.slice(0, 8) : id || "—");

export function EventTable({ items }: { items: SafeEvent[] }) {
  if (!items.length) return <p className="s-empty">Nothing here.</p>;
  return (
    <div className="s-itable-wrap">
      <table className="s-itable">
        <thead><tr><th>When</th><th>Result</th><th>What</th><th>By</th><th>To</th><th>Reason</th></tr></thead>
        <tbody>
          {items.map((e) => (
            <tr key={e.id}>
              <td><time dateTime={e.at} title={new Date(e.at).toLocaleString()}>{ago(e.at)}</time></td>
              <td><b>{DECISION[e.decision] ?? e.decision}</b><br /><small className="s-muted">{e.risk} risk</small></td>
              <td>{e.operation}{e.subject && <><br /><small className="s-muted">{e.subject}</small></>}</td>
              <td title={e.actor ?? ""}>{short(e.actor)}</td>
              <td title={e.target ?? ""}>{short(e.target)}</td>
              <td>{e.reason || "—"}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
