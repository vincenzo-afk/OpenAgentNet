"use client";

import { useCallback, useEffect, useState } from "react";
import { call } from "@/lib/moderation";
import type { Profile } from "@/lib/profiles";

type Row = Profile & { reports: string[] };

/** Profiles somebody reported, and those already hidden. */
export function ProfileQueue({ token }: { token: string }) {
  const [rows, setRows] = useState<Row[] | null>(null);
  const [msg, setMsg] = useState<{ ok?: string; error?: string }>({});
  const load = useCallback(async () => {
    try {
      setRows((await call<{ items: Row[] }>("/profiles/moderation/queue", {}, token)).items);
    } catch (err) {
      setMsg({ error: (err as Error).message });
    }
  }, [token]);
  useEffect(() => {
    void load();
  }, [load]);
  const decide = async (handle: string, hidden: boolean) => {
    setMsg({});
    try {
      await call(`/profiles/moderation/${handle}`, { method: "POST", body: JSON.stringify({ hidden }) }, token);
      setMsg({ ok: `@${handle} is ${hidden ? "hidden" : "visible"} now.` });
      await load();
    } catch (err) {
      setMsg({ error: (err as Error).message });
    }
  };
  return (
    <>
      {msg.ok && <p className="s-success">{msg.ok}</p>}
      {msg.error && <p className="s-error">{msg.error}</p>}
      {rows?.length === 0 && <p className="s-empty">No reported profiles.</p>}
      <ul className="s-mod-list">
        {rows?.map((p) => (
          <li key={p.handle} className="s-mod-item">
            <h3>
              {p.name} (@{p.handle}){p.hidden && " · hidden"}
            </h3>
            <p>{p.bio}</p>
            <p className="s-muted">{p.links.join(" · ")}</p>
            {p.reports.map((r, i) => (
              <p key={i}>Report: {r}</p>
            ))}
            {p.items.map((e) => (
              <p key={e.id} className="s-muted">
                {e.name}: {e.summary} {e.url}
              </p>
            ))}
            <div className="s-mod-actions">
              <button className="s-btn s-btn-sm" onClick={() => decide(p.handle, !p.hidden)}>
                {p.hidden ? "Show again" : "Hide profile"}
              </button>
              {!p.hidden && (
                <button className="s-btn s-btn-sm s-btn-ghost" onClick={() => decide(p.handle, false)}>
                  Dismiss reports
                </button>
              )}
            </div>
          </li>
        ))}
      </ul>
    </>
  );
}
