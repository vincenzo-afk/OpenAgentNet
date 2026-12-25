"use client";

import Link from "next/link";
import { useState } from "react";
import type { WheelData } from "@/lib/arena";
import { dash, Mark } from "./Mark";

const W = 460, H = 380, CX = W / 2, CY = H / 2, R = 126;
const round = (v: number) => Math.round(v * 10) / 10;
const text = (v: number | null) => (v == null ? "Not tested" : v.toLocaleString("en-GB", { maximumFractionDigits: 1 }));

/** Where a value lies on one spoke. The first spoke points up. */
function spot(i: number, of: number, value: number): [number, number] {
  const a = (i / of) * 2 * Math.PI - Math.PI / 2;
  const d = (value / 100) * R;
  return [round(CX + Math.cos(a) * d), round(CY + Math.sin(a) * d)];
}

/** Names of several words go over up to three short lines. */
function lines(name: string): string[] {
  const out = [""];
  for (const word of name.split(" ")) {
    if (out[out.length - 1] && (out[out.length - 1] + word).length > 12 && out.length < 3) out.push(word);
    else out[out.length - 1] = `${out[out.length - 1]} ${word}`.trim();
  }
  return out;
}

/** One closed shape, or loose lines where a value is missing: a gap is never drawn as zero. */
function outline(values: (number | null)[]) {
  const n = values.length;
  if (values.every((v) => v != null)) return { d: `M${values.map((v, i) => spot(i, n, v as number).join(" ")).join("L")}Z`, whole: true };
  const d = values.map((v, i) => {
    const next = values[(i + 1) % n];
    return v == null || next == null ? "" : `M${spot(i, n, v).join(" ")}L${spot((i + 1) % n, n, next).join(" ")}`;
  });
  return { d: d.join(""), whole: false };
}

/** Scores around a wheel, one spoke per test. Names in the list switch their shape on and off. */
export function Wheel({ wheels, start = 6 }: { wheels: WheelData[]; start?: number }) {
  const [id, setId] = useState(wheels[0]?.id);
  const [flipped, setFlipped] = useState<string[]>([]);
  const [hover, setHover] = useState<string | null>(null);
  const [spoke, setSpoke] = useState<number | null>(null);
  const wheel = wheels.find((w) => w.id === id) || wheels[0];
  if (!wheel) return null;
  const { spokes, series } = wheel;
  const n = spokes.length;
  const all = series.map((s, i) => ({ ...s, i, on: i < start !== flipped.includes(s.name) }));
  const on = all.filter((s) => s.on);
  const flip = (name: string) => setFlipped((f) => (f.includes(name) ? f.filter((x) => x !== name) : [...f, name]));
  const focus = on.some((s) => s.name === hover) ? hover : null;
  const tip = spoke != null && spoke < n ? spot(spoke, n, 100) : null;
  return (
    <figure className="ar-chart ar-wheel">
      {wheels.length > 1 && (
        <div className="s-chips" role="group" aria-label="What the wheel shows">
          {wheels.map((w) => (
            <button key={w.id} type="button" className={w === wheel ? "is-on" : ""} aria-pressed={w === wheel} onClick={() => { setId(w.id); setSpoke(null); }}>
              {w.name}
            </button>
          ))}
        </div>
      )}
      <div className="ar-round">
        <div className="ar-plot">
          <svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label={`${wheel.name}: ${on.map((s) => s.name).join(", ")} on ${n} scales from 0 to 100. The table below holds the same numbers.`} onPointerLeave={() => setSpoke(null)}>
            {[20, 40, 60, 80, 100].map((v) => (
              <path key={v} d={`M${spokes.map((_, i) => spot(i, n, v).join(" ")).join("L")}Z`} className="ar-ring" />
            ))}
            {spokes.map((s, i) => {
              const [x, y] = spot(i, n, 100);
              return <line key={s.name} x1={CX} y1={CY} x2={x} y2={y} className={i === spoke ? "ar-ring is-on" : "ar-ring"} />;
            })}
            {on.map((s) => {
              const { d, whole } = outline(s.values);
              const look = !s.slug ? "is-middle" : focus && focus !== s.name ? "is-dim" : "";
              return (
                <g key={s.name} className={`ar-shape ${look}`}>
                  <path d={d} className={whole && s.slug && (on.length < 3 || focus === s.name) ? "is-full" : undefined} strokeDasharray={s.slug ? dash(s.i) : "3 4"} />
                  {s.slug && s.values.map((v, i) => v != null && <Mark key={i} i={s.i} x={spot(i, n, v)[0]} y={spot(i, n, v)[1]} size={11} />)}
                </g>
              );
            })}
            {[20, 40, 60, 80, 100].map((v) => (
              <text key={v} x={CX + 4} y={CY - (v / 100) * R + 3.5} className="ar-scale">{v}</text>
            ))}
            {spokes.map((s, i) => {
              const [x, y] = spot(i, n, 111);
              const side = x - CX > 8 ? "start" : x - CX < -8 ? "end" : "middle";
              const words = lines(s.name);
              const lift = side === "middle" ? (y < CY ? words.length - 1 : 0) : (words.length - 1) / 2;
              return (
                <text key={s.name} x={x} y={y + 4} textAnchor={side} className={i === spoke ? "is-on" : undefined}>
                  {words.map((w, k) => (
                    <tspan key={k} x={x} dy={k ? "1.1em" : `${-lift * 1.1}em`}>{w}</tspan>
                  ))}
                </text>
              );
            })}
            {spokes.map((s, i) => {
              const [a, b] = [spot(i - 0.5, n, 150), spot(i + 0.5, n, 150)];
              return <path key={s.name} d={`M${CX} ${CY}L${a.join(" ")}L${b.join(" ")}Z`} fill="transparent" onPointerEnter={() => setSpoke(i)} onPointerDown={() => setSpoke(i)} />;
            })}
          </svg>
          {tip && spoke != null && on.length > 0 && (
            <div className="ar-tip" style={{ left: `${(tip[0] / W) * 100}%`, top: `${(tip[1] / H) * 100}%` }} data-side={tip[0] > CX - 5 ? "left" : "right"}>
              <strong>{spokes[spoke].name}</strong>
              {[...on].sort((a, b) => (b.values[spoke] ?? -1) - (a.values[spoke] ?? -1)).map((s) => (
                <span key={s.name}>
                  <b className="ar-num">{text(s.values[spoke])}</b> {s.name}
                </span>
              ))}
            </div>
          )}
        </div>
        <ul className="ar-toggles" aria-label="Show or hide">
          {all.map((s) => (
            <li key={s.name}>
              <button type="button" aria-pressed={s.on} onClick={() => flip(s.name)} onPointerEnter={() => setHover(s.name)} onPointerLeave={() => setHover(null)} onFocus={() => setHover(s.name)} onBlur={() => setHover(null)}>
                {s.slug ? <Mark i={s.i} /> : <i className="ar-dash" aria-hidden />}
                <span>{s.name}</span>
              </button>
            </li>
          ))}
        </ul>
      </div>
      <figcaption className="s-muted">
        {wheel.note} The middle is 0, the edge is 100. {series.length > 1 && "Press a name to switch it on or off. "}
        {series.some((s) => !s.slug) && "The dashed line is the middle of all tested models, spoke by spoke."}
      </figcaption>
      <details className="ar-more">
        <summary>The same numbers as a table</summary>
        <div className="s-itable-wrap">
          <table className="s-itable">
            <thead>
              <tr>
                <th>{wheel.name}</th>
                {series.map((s) => <th key={s.name}>{s.name}</th>)}
              </tr>
            </thead>
            <tbody>
              {spokes.map((s, i) => (
                <tr key={s.name}>
                  <td>{s.href ? <Link className="s-link" href={s.href}>{s.name}</Link> : s.name}</td>
                  {series.map((x) => <td key={x.name} className="ar-num">{text(x.values[i])}</td>)}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </details>
    </figure>
  );
}
