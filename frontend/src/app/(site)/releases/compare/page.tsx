import type { Metadata } from "next";
import Link from "next/link";
import { Unavailable } from "@/components/catalogue/Unavailable";
import { Flags } from "@/components/intel/Rows";
import { compareReleases, day, first, type Search } from "@/lib/intel";

export const metadata: Metadata = { title: "Compare releases — InterAgent Protocol", robots: { index: false } };

export default async function CompareReleases({ searchParams }: { searchParams: Promise<Search> }) {
  const p = await searchParams;
  const a = first(p.a);
  const b = first(p.b);
  if (!a || !b)
    return (
      <div className="s-page">
        <p className="s-empty">Pick two releases from a listing&apos;s release history to compare them.</p>
      </div>
    );
  const data = await compareReleases(a, b);
  if (data === undefined) return <Unavailable />;
  if (!data)
    return (
      <div className="s-page">
        <p className="s-empty">These two releases cannot be compared (they must belong to the same resource).</p>
      </div>
    );
  const all = [data.newer, ...[...data.between].reverse()];
  return (
    <div className="s-page">
      <section className="s-page-head">
        <span className="s-eyebrow">Compare releases</span>
        <h1 className="s-mono">
          {data.older.tag} → {data.newer.tag}
        </h1>
        <p className="s-lead">
          {data.older.resource?.name}: {data.between.length + 1} release(s) from {day(data.older.published_at)} to {day(data.newer.published_at)}.
        </p>
        {data.flags_since.length > 0 && (
          <p>
            Across these releases: <Flags flags={data.flags_since} />
          </p>
        )}
      </section>
      {all.map((r) => (
        <section key={r.id} className="s-res-section">
          <h2 className="s-mono">
            <Link href={`/releases/${r.id}`}>{r.tag}</Link> <span className="s-muted">{day(r.published_at)}</span>
          </h2>
          <Flags flags={r.flags} />
          {r.notes ? <pre className="s-code s-notes">{r.notes}</pre> : <p className="s-empty">No notes.</p>}
        </section>
      ))}
    </div>
  );
}
