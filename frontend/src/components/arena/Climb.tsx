"use client";

import Link from "next/link";
import { useState, type PointerEvent } from "react";
import type { Climb } from "@/lib/arena";
import { dash, Mark } from "./Mark";

const W = 760, H = 400, L = 48, T = 16, B = 36;
const PEOPLE = "People";
const ORDER = ["Language", "Code", "Agents", "Vision", "Create", "Audio", "Search", "Specialised"];
const num = (v: number) => `${v.toLocaleString("en-GB", { maximumFractionDigits: 1 })}%`;
const time = (d: string) => Date.parse(`${d.slice(0, 10)}T00:00:00Z`);
const date = (t: number) => new Date(t).toLocaleDateString("en-GB", { month: "short", year: "numeric", timeZone: "UTC" });
const round = (v: number) => Math.round(v * 10) / 10;

/** The start of every year, or of every half or quarter where the chart covers little time. */
function ticks(from: number, to: number): number[] {
  const years = (to - from) / 31_557_600_000;
  const step = years > 14 ? 24 : years > 3 ? 12 : years > 1.4 ? 6 : 3;
  const out: number[] = [];
  for (let m = new Date(from).getUTCFullYear() * 12; Date.UTC(0, m) <= to + 6e13; m += step) {
    const t = Date.UTC(Math.floor(m / 12), m % 12);
    if (t > to) break;
    if (t >= from) out.push(t);
  }
  return out;
}

/** The best published score so far, as steps: a score holds until a newer model beats it. */
export function ClimbChart({ items, single = false }: { items: Climb[]; single?: boolean }) {
  const human = items.filter((c) => c.human);
  const groups = single ? [] : [...(human.length > 2 ? [PEOPLE] : []), ...ORDER.filter((f) => items.some((c) => c.family === f))];
  const [group, setGroup] = useState(groups[0]);
  const [flipped, setFlipped] = useState<string[]>([]);
  const [hover, setHover] = useState<string | null>(null);
  const [at, setAt] = useState<number | null>(null);
  const relative = group === PEOPLE;
  const pool = single ? items : relative ? human : items.filter((c) => c.family === group);
  const shown = relative ? 8 : 5;
  const all = pool.map((c, i) => ({ ...c, i, on: i < shown !== flipped.includes(c.benchmark), k: relative && c.human ? 100 / c.human.score : 1 }));
  const on = all.filter((c) => c.on);
  if (!all.length) return null;

  const right = single ? 24 : 168;
  const x0 = Math.min(...all.map((c) => time(c.points[0].date))), x1 = Math.max(...all.map((c) => time(c.until)));
  const top = relative ? 120 : 100;
  const x = (t: number) => round(L + ((t - x0) / (x1 - x0 || 1)) * (W - L - right));
  const y = (v: number) => round(H - B - (v / top) * (H - B - T));
  const flip = (b: string) => setFlipped((f) => (f.includes(b) ? f.filter((v) => v !== b) : [...f, b]));
  const best = (c: Climb, t: number) => c.points.filter((p) => time(p.date) <= t).at(-1);
  const path = (c: (typeof all)[number]) =>
    c.points.map((p, i) => (i ? `H${x(time(p.date))}V${y(p.score * c.k)}` : `M${x(time(p.date))} ${y(p.score * c.k)}`)).join("") + `H${x(time(c.until))}`;
  const focus = on.some((c) => c.benchmark === hover) ? hover : null;

  // Names stand at the ends of their lines, pushed apart where lines end close together.
  const ends = on.map((c) => ({ c, y: y(c.points[c.points.length - 1].score * c.k) })).sort((a, b) => a.y - b.y).map((e) => ({ ...e, at: e.y }));
  for (let i = 1; i < ends.length; i++) ends[i].at = Math.max(ends[i].at, ends[i - 1].at + 17);
  for (let i = ends.length - 1, low = H - B; i >= 0; i--, low -= 17) ends[i].at = Math.min(ends[i].at, low);

  const move = (e: PointerEvent<SVGSVGElement>) => {
    const box = e.currentTarget.getBoundingClientRect();
    const px = ((e.clientX - box.left) / box.width) * W;
    setAt(px < L || px > W - right ? null : x0 + ((px - L) / (W - L - right)) * (x1 - x0));
  };
  const line = relative ? 100 : single ? items[0].human?.score : undefined;
  const seen = at == null ? [] : on.map((c) => ({ c, p: best(c, at) })).filter((s) => s.p).sort((a, b) => (b.p?.score || 0) * b.c.k - (a.p?.score || 0) * a.c.k);
  return (
    <figure className="ar-chart ar-climb">
      {groups.length > 1 && (
        <div className="s-chips" role="group" aria-label="Kind of test">
          {groups.map((g) => (
            <button key={g} type="button" className={g === group ? "is-on" : ""} aria-pressed={g === group} onClick={() => { setGroup(g); setAt(null); }}>
              {g}
            </button>
          ))}
        </div>
      )}
      <div className="ar-plot">
        <div className="ar-canvas">
          <svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label={`Best score over time in ${on.map((c) => c.name).join(", ")}. The table below holds the same numbers.`} onPointerMove={move} onPointerDown={move} onPointerLeave={() => setAt(null)}>
            {[0, 20, 40, 60, 80, 100, 120].filter((v) => v <= top).map((v) => (
              <g key={v}>
                <line x1={L} x2={W - right} y1={y(v)} y2={y(v)} className="ar-rule" />
                <text x={L - 8} y={y(v) + 4} textAnchor="end">{v}%</text>
              </g>
            ))}
            {ticks(x0, x1).map((t) => (
              <text key={t} x={x(t)} y={H - B + 22} textAnchor="middle">{new Date(t).getUTCMonth() ? date(t) : new Date(t).getUTCFullYear()}</text>
            ))}
            {line !== undefined && (
              <g>
                <line x1={L} x2={W - right} y1={y(line)} y2={y(line)} className="ar-human" />
                <text x={L + 6} y={y(line) - 7} className="ar-label">People{relative ? "" : `, ${num(line)}`}</text>
              </g>
            )}
            {on.map((c) => (
              <g key={c.benchmark} className={`ar-shape ${focus && focus !== c.benchmark ? "is-dim" : ""}`}>
                <path d={path(c)} strokeDasharray={dash(c.i)} />
                {c.points.map((p) => <Mark key={p.date} i={c.i} x={x(time(p.date))} y={y(p.score * c.k)} size={10} />)}
              </g>
            ))}
            {!single && ends.map(({ c, y: from, at: to }) => (
              <g key={c.benchmark}>
                <path d={`M${x(time(c.until)) + 3} ${from}L${W - right + 14} ${to}`} className="ar-lead-in" />
                <Mark i={c.i} x={W - right + 24} y={to} size={11} />
                <text x={W - right + 34} y={to + 4} className={focus && focus !== c.benchmark ? undefined : "ar-label"}>{c.name.length > 20 ? `${c.name.slice(0, 19)}…` : c.name}</text>
              </g>
            ))}
            {at != null && <line x1={x(at)} x2={x(at)} y1={T} y2={H - B} className="ar-cross" />}
          </svg>
          {at != null && seen.length > 0 && (
            <div className="ar-tip" style={{ left: `${(x(at) / W) * 100}%`, top: "45%" }} data-side={x(at) > W * 0.45 ? "left" : "right"}>
              <strong>{date(at)}</strong>
              {seen.map(({ c, p }) => (
                <span key={c.benchmark}>
                  <b className="ar-num">{num(p!.score)}</b> {single ? "" : `${c.name} · `}{p!.name}
                </span>
              ))}
            </div>
          )}
        </div>
      </div>
      {!single && (
        <ul className="ar-toggles is-row" aria-label="Show or hide">
          {all.map((c) => (
            <li key={c.benchmark}>
              <button type="button" aria-pressed={c.on} onClick={() => flip(c.benchmark)} onPointerEnter={() => setHover(c.benchmark)} onPointerLeave={() => setHover(null)} onFocus={() => setHover(c.benchmark)} onBlur={() => setHover(null)}>
                <Mark i={c.i} />
                <span>{c.name}</span>
              </button>
            </li>
          ))}
        </ul>
      )}
      <figcaption className="s-muted">
        Each step is a model that beat all before it, placed at the day it came out, not the day it was tested. Models without a known day are left out.
        {relative && " Here 100% is what people reached, as the paper of each test states it. Only tests whose paper gives that number are shown."}
        {!relative && !single && " Tests differ in difficulty: compare how fast a line rises, not its height with another line."}
      </figcaption>
      <details className="ar-more">
        <summary>The same numbers as a table</summary>
        <div className="s-itable-wrap">
          <table className="s-itable">
            <thead><tr><th>Test</th><th>Model</th><th>Came out</th><th>Score</th>{all.some((c) => c.human) && <th>People</th>}</tr></thead>
            <tbody>
              {on.flatMap((c) => [...c.points].reverse().map((p) => (
                <tr key={`${c.benchmark} ${p.date}`}>
                  <td><Link className="s-link" href={`/benchmarks/${c.benchmark}?track=${encodeURIComponent(c.track)}`}>{c.name}</Link><div className="s-muted">{c.source}</div></td>
                  <td><Link className="s-link" href={`/models/${p.slug}`}>{p.name}</Link></td>
                  <td>{date(time(p.date))}</td>
                  <td className="ar-num">{num(p.score)}</td>
                  {all.some((v) => v.human) && <td className="ar-num">{c.human ? <a className="s-link" href={c.human.url} target="_blank" rel="noopener noreferrer">{num(c.human.score)}</a> : "—"}</td>}
                </tr>
              )))}
            </tbody>
          </table>
        </div>
      </details>
    </figure>
  );
}
