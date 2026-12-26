/** A tiny line chart of one metric's daily snapshots (server-rendered SVG, no client JS). */
export function Spark({ points, label }: { points: { day: string; value: number }[]; label: string }) {
  if (points.length < 2) return null;
  const vals = points.map((p) => p.value);
  const min = Math.min(...vals);
  const max = Math.max(...vals);
  const w = 400;
  const h = 60;
  const x = (i: number) => (i / (points.length - 1)) * w;
  const y = (v: number) => (max === min ? h / 2 : h - 4 - ((v - min) / (max - min)) * (h - 8));
  const d = points.map((p, i) => `${i ? "L" : "M"}${x(i).toFixed(1)},${y(p.value).toFixed(1)}`).join(" ");
  const first = points[0];
  const last = points[points.length - 1];
  return (
    <figure>
      <svg className="s-spark" viewBox={`0 0 ${w} ${h}`} preserveAspectRatio="none" role="img"
        aria-label={`${label}: ${first.value.toLocaleString("en-GB")} on ${first.day}, ${last.value.toLocaleString("en-GB")} on ${last.day}`}>
        <path d={d} fill="none" stroke="currentColor" strokeWidth="2" vectorEffect="non-scaling-stroke" />
      </svg>
      <figcaption className="s-muted">
        {label}: {first.value.toLocaleString("en-GB")} ({first.day}) → {last.value.toLocaleString("en-GB")} ({last.day})
      </figcaption>
    </figure>
  );
}
