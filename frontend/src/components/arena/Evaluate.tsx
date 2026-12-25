"use client";

import Link from "next/link";
import { ChangeEvent, useMemo, useState } from "react";
import { cellsOf, METHODS, printOf, readTable, totalsOf, type Cell, type Method, type Run, type Settings, type Table } from "@/lib/evaluate";
import { loadRuns, saveRuns } from "./runStore";
import { Downloads, Totals } from "./RunView";

const SAMPLE = `question,expected,Model A,Model B
What is 12 × 12?,144,144,It is 144.
Capital of Australia?,Canberra,Sydney,Canberra
Largest planet?,Jupiter,Jupiter,`;
const SHOWN = 50, MAX_FILE = 5_000_000;

export function Evaluate() {
  const [text, setText] = useState("");
  const [name, setName] = useState("");
  const [settings, setSettings] = useState<Settings>({ method: "exact", tolerance: 0, schema: "" });
  const [table, setTable] = useState<Table | null>(null);
  const [cells, setCells] = useState<Cell[][]>([]);
  const [used, setUsed] = useState<Settings>(settings);
  const [msg, setMsg] = useState<{ ok?: string; error?: string }>({});
  const [page, setPage] = useState(0);
  const totals = useMemo(() => (table ? totalsOf(table, cells, used) : []), [table, cells, used]);

  async function file(e: ChangeEvent<HTMLInputElement>) {
    const f = e.target.files?.[0];
    if (!f) return;
    if (f.size > MAX_FILE) return setMsg({ error: "The file is larger than 5 MB." });
    setText(await f.text());
    setName((n) => n || f.name.replace(/\.\w+$/, ""));
    setMsg({});
  }
  function score() {
    try {
      const t = readTable(text), c = cellsOf(t, settings);
      setTable(t);
      setCells(c);
      setUsed(settings);
      setPage(0);
      setMsg({});
    } catch (e) {
      setTable(null);
      setMsg({ error: (e as Error).message });
    }
  }
  const decide = (m: number, i: number) => setCells(cells.map((c, x) => (x === m ? c.map((v, y) => (y === i ? (v === null ? true : v ? false : null) : v)) : c)));
  const run = (): Run => ({ id: crypto.randomUUID?.() ?? String(Date.now()), name: name.trim() || "Untitled", at: new Date().toISOString(), print: printOf(table!), settings: used, questions: table!.questions, models: table!.models, cells, totals });
  function keep() {
    try {
      saveRuns([run(), ...loadRuns()]);
      setMsg({ ok: "Saved in this browser." });
    } catch (e) {
      setMsg({ error: (e as Error).message });
    }
  }
  const hand = used.method === "hand";
  return (
    <>
      <form className="s-form s-pform" onSubmit={(e) => (e.preventDefault(), score())}>
        <label>
          Answers <small>CSV or JSON. One row for each question: “question”, “expected”, then one column for each model</small>
          <textarea rows={8} value={text} onChange={(e) => setText(e.target.value)} placeholder={SAMPLE} spellCheck={false} required />
        </label>
        <div className="s-pform-row">
          <label>Or a file <input type="file" accept=".csv,.tsv,.json,.jsonl,.txt" onChange={(e) => void file(e)} /></label>
          <label>Name <input value={name} onChange={(e) => setName(e.target.value)} maxLength={80} placeholder="e.g. Support questions" /></label>
        </div>
        <div className="s-pform-row">
          <label>
            Right when
            <select value={settings.method} onChange={(e) => setSettings({ ...settings, method: e.target.value as Method })}>
              {Object.entries(METHODS).map(([k, [n]]) => <option key={k} value={k}>{n}</option>)}
            </select>
            <small>{METHODS[settings.method][1]}</small>
          </label>
          {settings.method === "number" && <label>Tolerance <input type="number" step="any" min={0} value={settings.tolerance} onChange={(e) => setSettings({ ...settings, tolerance: Number(e.target.value) || 0 })} /></label>}
        </div>
        {settings.method === "schema" && (
          <label>
            Schema <small>JSON Schema with type, required, properties, items, enum, minimum, maximum and additionalProperties</small>
            <textarea rows={5} value={settings.schema} onChange={(e) => setSettings({ ...settings, schema: e.target.value })} placeholder='{"type":"object","required":["name"]}' spellCheck={false} />
          </label>
        )}
        <div className="s-toolbar">
          <button className="s-btn s-btn-sm">Score</button>
          {!text && <button type="button" className="s-btn s-btn-sm s-btn-ghost" onClick={() => setText(SAMPLE)}>Try an example</button>}
        </div>
      </form>
      {msg.error && <p className="s-error" role="alert">{msg.error}</p>}
      {msg.ok && <p className="s-note" role="status">{msg.ok} <Link href="/arena/runs" className="s-link">See all runs</Link></p>}
      {table && (
        <>
          <section className="s-res-section">
            <h2>Result</h2>
            <Totals totals={totals} />
            <p className="s-muted">
              {table.questions.length} questions, scored with “{METHODS[used.method][0]}”. A missing answer is not counted as wrong.{table.questions.length < 100 && " With so few questions, small gaps mean little."}
              {hand && " These are your own judgements, not a measurement."}
            </p>
            <div className="s-mod-actions">
              <button type="button" className="s-btn s-btn-sm" onClick={keep}>Save</button>
              <Downloads run={run()} />
            </div>
          </section>
          <section className="s-res-section">
            <h2>Answers</h2>
            <div className="s-itable-wrap">
              <table className="s-itable">
                <thead><tr><th>Question</th><th>Expected</th>{table.models.map((m) => <th key={m}>{m}</th>)}</tr></thead>
                <tbody>
                  {table.questions.slice(page * SHOWN, (page + 1) * SHOWN).map((q, n) => {
                    const i = page * SHOWN + n;
                    return (
                      <tr key={i}>
                        <td>{q.slice(0, 300)}</td>
                        <td>{table.expected[i].slice(0, 300) || "—"}</td>
                        {table.models.map((m, x) => {
                          const c = cells[x][i], say = c === null ? (table.answers[x][i].trim() ? "Not judged" : "No answer") : c ? "Right" : "Wrong";
                          return (
                            <td key={m}>
                              {table.answers[x][i].slice(0, 300)}
                              <div>
                                {hand && table.answers[x][i].trim() ? (
                                  <button type="button" className="s-btn s-btn-sm s-btn-ghost" onClick={() => decide(x, i)} aria-label={`${m}, ${q.slice(0, 60)}: ${say}. Change`}>{say}</button>
                                ) : c ? <span className="s-muted">✓ {say}</span> : <b>{c === false && "✕ "}{say}</b>}
                              </div>
                            </td>
                          );
                        })}
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
            {table.questions.length > SHOWN && (
              <div className="s-mod-actions">
                <button type="button" className="s-btn s-btn-sm s-btn-ghost" disabled={!page} onClick={() => setPage(page - 1)}>Back</button>
                <span className="s-muted">Rows {page * SHOWN + 1} to {Math.min((page + 1) * SHOWN, table.questions.length)} of {table.questions.length}</span>
                <button type="button" className="s-btn s-btn-sm s-btn-ghost" disabled={(page + 1) * SHOWN >= table.questions.length} onClick={() => setPage(page + 1)}>Next</button>
              </div>
            )}
          </section>
        </>
      )}
    </>
  );
}
