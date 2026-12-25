import Link from "next/link";
import { formatCount, label, type ResourceCard as Card } from "@/lib/catalogue";

const HIGHLIGHT_KEYS = ["parameters_b", "context_window", "transports", "surfaces", "platform", "hardware", "tasks"];

function highlight(attrs: Record<string, unknown>): string[] {
  const out: string[] = [];
  for (const key of HIGHLIGHT_KEYS) {
    const v = attrs[key];
    if (v === undefined || v === null) continue;
    if (key === "parameters_b") out.push(`${v}B params`);
    else if (key === "context_window") out.push(`${formatCount(Number(v))} ctx`);
    else if (Array.isArray(v)) out.push(...v.slice(0, 2).map(String));
    if (out.length >= 3) break;
  }
  return out.slice(0, 3);
}

/** Name the popularity number by what the source actually counts. */
export function popularityText(r: Card): string | null {
  const stars = Number(r.attributes?.github_stars);
  const unit: Record<string, string> = {
    huggingface: "downloads",
    "huggingface-datasets": "downloads",
    npm: "downloads / month",
    smithery: "uses",
    "n8n-templates": "views",
  };
  if (unit[r.source] && r.popularity > 0) return `${formatCount(r.popularity)} ${unit[r.source]}`;
  if (stars > 0) return `${formatCount(stars)} GitHub stars`;
  return null;
}

export function ResourceCard({ r }: { r: Card }) {
  const pop = popularityText(r);
  const chips = highlight(r.attributes);
  return (
    <Link href={`/r/${r.slug}`} className="s-res" data-hover>
      <div className="s-res-top">
        <span className="s-res-type">{r.resource_type.replace(/-/g, " ")}</span>
        {r.maintenance_status === "archived" && <span className="s-res-flag">archived</span>}
        {r.network_agent_id && <span className="s-res-flag is-net">network agent</span>}
      </div>
      <h3>
        {r.logo_url && (
          // eslint-disable-next-line @next/next/no-img-element -- served by GitHub, never mirrored
          <img src={r.logo_url} alt="" width={22} height={22} loading="lazy" className="s-res-logo" />
        )}
        {r.name}
      </h3>
      {r.publisher && <p className="s-res-pub">{r.publisher}</p>}
      <p className="s-res-sum">{r.summary}</p>
      <div className="s-res-meta">
        <span>{label(r.license_class)}</span>
        {r.pricing !== "unknown" && <span>{r.pricing}</span>}
        {chips.map((c) => (
          <span key={c}>{c}</span>
        ))}
      </div>
      <div className="s-res-foot">
        <span title="Where this information comes from">{label(r.information_status)}</span>
        {pop && <span>{pop}</span>}
      </div>
    </Link>
  );
}

export function ResourceGrid({ items }: { items: Card[] }) {
  return (
    <div className="s-res-grid">
      {items.map((r) => (
        <ResourceCard key={r.slug} r={r} />
      ))}
    </div>
  );
}
