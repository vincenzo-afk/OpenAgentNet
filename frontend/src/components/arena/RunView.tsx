"use client";

import { toCsv, type Run, type Total } from "@/lib/evaluate";
import { download } from "./runStore";

const pc = (v: number) => `${(v * 100).toLocaleString("en-GB", { maximumFractionDigits: 1 })}%`;
const fileName = (r: Run) => r.name.replace(/[^\w-]+/g, "-").slice(0, 60) || "run";

/** Best first. Lines that overlap mean the order may be chance. */
export function Totals({ totals }: { totals: Total[] }) {
  const list = [...totals].sort((a, b) => (b.share ?? -1) - (a.share ?? -1)), f1 = totals.some((t) => t.words !== null);
  return (
    <div className="s-itable-wrap">
      <table className="s-itable">
        <thead><tr><th>Model</th><th>Right</th><th>Probably between</th>{f1 && <th>Average F1</th>}<th>Judged</th><th>No answer</th></tr></thead>
        <tbody>
          {list.map((t) => (
            <tr key={t.model}>
              <td>{t.model}</td>
              <td className="ar-num">{t.share === null ? <strong>NOT EVALUATED</strong> : <strong>{pc(t.share)}</strong>}</td>
              <td className="ar-num">{t.low === null || t.high === null ? "—" : `${pc(t.low)} and ${pc(t.high)}`}</td>
              {f1 && <td className="ar-num">{t.words === null ? "—" : t.words.toFixed(2)}</td>}
              <td className="ar-num">{t.right} of {t.judged}</td>
              <td className="ar-num">{t.missing}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export function Downloads({ run }: { run: Run }) {
  return (
    <>
      <button type="button" className="s-btn s-btn-sm s-btn-ghost" onClick={() => download(`${fileName(run)}.csv`, toCsv(run), "text/csv")}>Table</button>
      <button type="button" className="s-btn s-btn-sm s-btn-ghost" onClick={() => download(`${fileName(run)}.json`, JSON.stringify(run, null, 1), "application/json")}>JSON</button>
    </>
  );
}
