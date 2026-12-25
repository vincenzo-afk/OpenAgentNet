"use client";

import Link from "next/link";
import { useState } from "react";
import { money, score, type Costs } from "@/lib/arena";

const W = 760, H = 380, L = 56, R = 20, T = 16, B = 44;

/** Round numbers between two values, about five of them. */
function steps(low: number, high: number): number[] {
  const rough = (high - low || 1) / 5;
  const ten = 10 ** Math.floor(Math.log10(rough));
  const step = [1, 2, 5, 10].map((k) => k * ten).find((s) => s >= rough) || rough;
  const out: number[] = [];
  for (let i = Math.ceil(low / step); i * step <= high; i++) out.push(Number((i * step).toPrecision(6)));
  return out;
}

/** Score against cost. Filled dots are the models that no other beats on both; only they are named. */
export function CostChart({ data }: { data: Costs }) {
  const [on, setOn] = useState<string | null>(null);
  const { points, track } = data;
  const xs = points.map((p) => Math.log10(p.cost)), ys = points.map((p) => p.score);
  const [x0, x1, y0, y1] = [Math.min(...xs), Math.max(...xs), Math.min(...ys), Math.max(...ys)];
  const x = (v: number) => L + ((Math.log10(v) - x0) / (x1 - x0 || 1)) * (W - L - R - 90);
  const y = (v: number) => H - B - ((v - y0) / (y1 - y0 || 1)) * (H - B - T);
  const ticks = Array.from({ length: Math.floor(x1) - Math.ceil(x0) + 1 }, (_, i) => 10 ** (Math.ceil(x0) + i));
  const best = points.filter((p) => p.frontier);
  // Name a dot only where its label has room, starting with the best scores.
  const named: { slug: string; x: number; y: number }[] = [];
  for (const p of [...best].reverse()) {
    const spot = { slug: p.slug, x: x(p.cost), y: y(p.score) };
    if (named.every((n) => Math.abs(n.y - spot.y) > 15 || Math.abs(n.x - spot.x) > 150)) named.push(spot);
  }
  const seen = points.find((p) => p.slug === on);
  return (
    <figure className="ar-chart">
      <div className="ar-plot">
        <svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label={`${track.metric} against cost for ${points.length} models. The table below holds the same numbers.`}>
          {steps(y0, y1).map((v) => {
            return (
              <g key={v}>
                <line x1={L} x2={W - R} y1={y(v)} y2={y(v)} className="ar-rule" />
                <text x={L - 8} y={y(v) + 4} textAnchor="end">{score(v, track.unit)}</text>
              </g>
            );
          })}
          {ticks.map((t) => (
            <text key={t} x={x(t)} y={H - B + 20} textAnchor="middle">{money(t)}</text>
          ))}
          <polyline points={best.map((p) => `${x(p.cost)},${y(p.score)}`).join(" ")} className="ar-front" />
          {points.map((p) => (
            <g key={p.slug} onPointerEnter={() => setOn(p.slug)} onPointerLeave={() => setOn(null)}>
              <circle cx={x(p.cost)} cy={y(p.score)} r="12" fill="transparent" />
              <circle cx={x(p.cost)} cy={y(p.score)} r={on === p.slug ? 6 : 4.5} className={p.frontier ? "ar-best" : "ar-other"} />
            </g>
          ))}
          {named.map((n) => (
            <text key={n.slug} x={n.x + 9} y={n.y + 4} className="ar-label">{points.find((p) => p.slug === n.slug)?.name.slice(0, 22)}</text>
          ))}
        </svg>
        {seen && (
          <div className="ar-tip" style={{ left: `${(x(seen.cost) / W) * 100}%`, top: `${(y(seen.score) / H) * 100}%` }} data-side={x(seen.cost) > W * 0.6 ? "left" : "right"}>
            <strong>{seen.name}</strong>
            <span>{score(seen.score, track.unit)} · {money(seen.cost)}</span>
          </div>
        )}
      </div>
      <figcaption className="s-muted">
        Across: {data.axis}, each step ten times more. Filled dots: no other model is both cheaper and better.
        {data.measured && " Each model is shown with its best run that has a cost."}
        {data.left_out > 0 && ` ${data.left_out} models without a known cost are left out.`}
      </figcaption>
      <details className="ar-more">
        <summary>The best for each budget, as a table</summary>
        <table className="s-itable">
          <thead><tr><th>Model</th><th>{track.metric}</th><th>Cost</th></tr></thead>
          <tbody>
            {best.map((p) => (
              <tr key={p.slug}>
                <td><Link className="s-link" href={`/models/${p.slug}`}>{p.name}</Link></td>
                <td className="ar-num">{score(p.score, track.unit)}</td>
                <td className="ar-num">{money(p.cost)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </details>
    </figure>
  );
}
