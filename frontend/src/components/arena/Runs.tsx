"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { comparable, difference, METHODS, type Run } from "@/lib/evaluate";
import { Sure } from "@/components/security/parts";
import { Downloads, Totals } from "./RunView";
import { loadRuns, saveRuns } from "./runStore";

function Changed({ before, run }: { before: Run; run: Run }) {
  const all = difference(before, run);
  if (!all.length) return <p className="s-muted">No model is in both this run and the earlier one.</p>;
  return (
    <ul className="s-safe-rows">
      {all.map((d) => (
        <li key={d.model}>
          <span>
            {d.model}: {d.worse.length ? <b>{d.worse.length} worse</b> : "nothing worse"}, {d.better.length} better
            {d.worse.length > 0 && <small className="s-muted"> · Now wrong: {d.worse.slice(0, 5).map((q) => q.slice(0, 60)).join("; ")}{d.worse.length > 5 && ` and ${d.worse.length - 5} more`}</small>}
          </span>
        </li>
      ))}
    </ul>
  );
}

/** Saved runs, newest first, each compared with the one before it that had the same questions and scoring. */
export function Runs() {
  const [runs, setRuns] = useState<Run[] | null>(null);
  useEffect(() => setRuns(loadRuns()), []);
  if (!runs) return <p className="s-muted">Loading…</p>;
  if (!runs.length) return <p className="s-empty">No runs yet. <Link href="/arena/evaluate" className="s-link">Score some answers</Link> and save the result.</p>;
  return (
    <ul className="s-mod-list">
      {runs.map((r, i) => {
        const before = runs.slice(i + 1).find((x) => comparable(x, r));
        return (
          <li key={r.id} className="s-mod-item">
            <div className="s-mod-meta"><span className="s-tag">{METHODS[r.settings.method]?.[0] ?? r.settings.method}</span><span className="s-muted">{new Date(r.at).toLocaleString()} · {r.questions.length} questions</span></div>
            <h3>{r.name}</h3>
            <Totals totals={r.totals} />
            {before && <><h4>Since {before.name}, {new Date(before.at).toLocaleDateString()}</h4><Changed before={before} run={r} /></>}
            <div className="s-mod-actions">
              <Downloads run={r} />
              <Sure label="Delete" ask="This run is removed from this browser for good." busy={false} onYes={() => { const left = runs.filter((x) => x.id !== r.id); saveRuns(left); setRuns(left); }} />
            </div>
          </li>
        );
      })}
    </ul>
  );
}
