import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";
import { Unavailable } from "@/components/catalogue/Unavailable";
import { getGraph, label } from "@/lib/catalogue";

type Props = { params: Promise<{ slug: string }>; searchParams: Promise<{ depth?: string }> };

export async function generateMetadata({ params }: Props): Promise<Metadata> {
  const { slug } = await params;
  return { title: `Ecosystem graph: ${slug} — InterAgent Protocol`, robots: { index: false } };
}

const W = 720;
const H = 520;

export default async function GraphPage({ params, searchParams }: Props) {
  const { slug } = await params;
  const depth = Math.min(3, Math.max(1, Number((await searchParams).depth) || 2));
  const g = await getGraph(slug, depth);
  if (g === undefined) return <Unavailable />;
  if (!g) notFound();
  const root = g.nodes.find((n) => n.slug === g.root);

  // Rings by distance: root in the middle, each hop further out.
  const pos = new Map<string, { x: number; y: number }>();
  const rings = new Map<number, typeof g.nodes>();
  for (const n of g.nodes) rings.set(n.distance, [...(rings.get(n.distance) || []), n]);
  for (const [d, ns] of rings) {
    const r = d === 0 ? 0 : (Math.min(W, H) / 2 - 60) * (d / Math.max(...rings.keys()));
    ns.forEach((n, i) => {
      const a = (2 * Math.PI * i) / ns.length + d * 0.4;
      pos.set(n.slug, { x: W / 2 + r * Math.cos(a), y: H / 2 + r * Math.sin(a) });
    });
  }

  return (
    <div className="s-page">
      <section className="s-page-head">
        <span className="s-eyebrow">Ecosystem graph</span>
        <h1>{root?.name || slug}</h1>
        <p className="s-lead">
          Resources linked to <Link className="s-link" href={`/r/${slug}`}>{root?.name || slug}</Link> through recorded
          relations, up to {depth} step{depth > 1 ? "s" : ""} away. Every line below comes from a stored relation with its
          source; nothing is inferred.
        </p>
        <p>
          {[1, 2, 3].map((d) => (
            <Link key={d} href={`/graph/${slug}?depth=${d}`} className={`s-btn s-btn-sm ${d === depth ? "" : "s-btn-ghost"}`} style={{ marginRight: 8 }}>
              {d} step{d > 1 ? "s" : ""}
            </Link>
          ))}
        </p>
      </section>

      {g.edges.length === 0 ? (
        <p className="s-muted">No relations are recorded for this resource yet.</p>
      ) : (
        <>
          <svg className="s-graph" viewBox={`0 0 ${W} ${H}`} role="img" aria-label={`Graph of ${g.nodes.length} resources`}>
            {g.edges.map((e, i) => {
              const a = pos.get(e.from);
              const b = pos.get(e.to);
              return a && b ? <line key={i} x1={a.x} y1={a.y} x2={b.x} y2={b.y} className="s-graph-edge" /> : null;
            })}
            {g.nodes.map((n) => {
              const p = pos.get(n.slug)!;
              return (
                <a key={n.slug} href={n.slug === g.root ? `/r/${n.slug}` : `/graph/${n.slug}?depth=${depth}`}>
                  <circle cx={p.x} cy={p.y} r={n.distance === 0 ? 9 : 6} className={n.distance === 0 ? "s-graph-root" : "s-graph-node"} />
                  <text x={p.x} y={p.y - 12} textAnchor="middle" className="s-graph-label">
                    {n.name.length > 22 ? n.name.slice(0, 21) + "…" : n.name}
                  </text>
                </a>
              );
            })}
          </svg>
          {g.truncated && <p className="s-muted">Showing the first 60 resources; more are linked.</p>}
          <div className="s-itable-wrap">
            <table className="s-itable">
              <thead>
                <tr>
                  <th>From</th>
                  <th>Relation</th>
                  <th>To</th>
                  <th>Source</th>
                </tr>
              </thead>
              <tbody>
                {g.edges.map((e, i) => (
                  <tr key={i}>
                    <td><Link className="s-link" href={`/r/${e.from}`}>{g.nodes.find((n) => n.slug === e.from)?.name || e.from}</Link></td>
                    <td>{label(e.relation)}</td>
                    <td><Link className="s-link" href={`/r/${e.to}`}>{g.nodes.find((n) => n.slug === e.to)?.name || e.to}</Link></td>
                    <td>
                      {e.evidence_url ? (
                        <a className="s-link" href={e.evidence_url} rel="noopener noreferrer" target="_blank">{e.source}</a>
                      ) : (
                        e.source
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      )}
    </div>
  );
}
