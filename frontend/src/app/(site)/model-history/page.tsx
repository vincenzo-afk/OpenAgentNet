import type { Metadata } from "next";
import Link from "next/link";
import { Unavailable } from "@/components/catalogue/Unavailable";
import { SearchForm } from "@/components/intel/Pager";
import { FollowButton } from "@/components/intel/Tracking";
import { day, first, getFamilies, getFamily, type Search } from "@/lib/intel";

export const metadata: Metadata = {
  title: "Model release history — OpenAgentNet",
  description: "How AI model families evolved: base models, official variants, fine-tunes and quantizations over time.",
  alternates: { canonical: "/model-history" },
};

async function Family({ base }: { base: string }) {
  const f = await getFamily(base);
  if (f === undefined) return <Unavailable />;
  if (!f) return <p className="s-empty">No family found for {base}.</p>;
  return (
    <>
      <section className="s-page-head">
        <span className="s-eyebrow">Model family</span>
        <h1 className="s-h1-sm s-mono">{f.base_model}</h1>
        <p className="s-lead">
          {f.official_count} entries from the original publisher, {f.community_count} community derivatives.
        </p>
        <FollowButton kind="family" value={f.base_model} />
        {f.root && (
          <p>
            <Link href={`/r/${f.root.slug}`} className="s-link">
              Base model listing
            </Link>{" "}
            ·{" "}
            <Link href={`/compare?slugs=${encodeURIComponent([f.root.slug, ...f.events.filter((e) => e.official && e.slug !== f.root!.slug).map((e) => e.slug)].slice(0, 4).join(","))}`} className="s-link">
              Compare official versions
            </Link>
          </p>
        )}
        <p className="s-note">{f.completeness}</p>
      </section>
      <ol className="s-timeline">
        {f.events.map((e, i) => (
          <li key={`${e.slug}-${e.kind}-${i}`} className={e.official ? "is-official" : ""}>
            <span className="s-muted">{day(e.date)}</span>
            <span>
              <strong>{e.label}</strong> · <Link href={`/r/${e.slug}`}>{e.name}</Link>
              {e.publisher && <span className="s-muted"> by {e.publisher}</span>}
              <span className="s-muted"> · {e.official ? "official" : "community"} · source: {e.source}</span>
            </span>
          </li>
        ))}
      </ol>
    </>
  );
}

export default async function ModelHistory({ searchParams }: { searchParams: Promise<Search> }) {
  const params = await searchParams;
  const base = first(params.base);
  if (base)
    return (
      <div className="s-page">
        <nav className="s-crumbs">
          <Link href="/model-history">Model history</Link> /
        </nav>
        <Family base={base} />
      </div>
    );
  const data = await getFamilies(params.q ? `?q=${encodeURIComponent(first(params.q))}` : "");
  if (!data) return <Unavailable />;
  return (
    <div className="s-page">
      <section className="s-page-head">
        <span className="s-eyebrow">Model history</span>
        <h1>How models evolve.</h1>
        <p className="s-lead">
          Families are built from what Hugging Face model cards state about their base model. Official entries come from
          the base model&apos;s publisher; everything else is labelled community. Timelines are incomplete where sources are.
        </p>
      </section>
      <SearchForm base="/model-history" params={params} placeholder="Base model, e.g. llama-3.1-8b" />
      {data.items.length ? (
        <table className="s-itable">
          <thead>
            <tr>
              <th>Base model</th>
              <th>Derivatives listed</th>
              <th>First – latest</th>
            </tr>
          </thead>
          <tbody>
            {data.items.map((f) => (
              <tr key={f.base_model}>
                <td>
                  <Link href={`/model-history?base=${encodeURIComponent(f.base_model)}`}>{f.base_model}</Link>
                </td>
                <td>{f.derivatives}</td>
                <td className="s-muted">
                  {day(f.first_derivative_at)} – {day(f.latest_derivative_at)}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      ) : (
        <p className="s-empty">No model families yet. They appear after Hugging Face models are ingested.</p>
      )}
    </div>
  );
}
