import type { Metadata } from "next";
import Link from "next/link";
import { Unavailable } from "@/components/catalogue/Unavailable";
import { Chips } from "@/components/intel/Pager";
import { PaperRow, ReleaseItem } from "@/components/intel/Rows";
import { heading } from "@/lib/catalogue";
import { day, first, getReport, type Search } from "@/lib/intel";

export const metadata: Metadata = {
  title: "AI ecosystem report — OpenAgentNet",
  description: "The week or month in AI: new releases, breaking and security releases, research topics and growth.",
  alternates: { canonical: "/reports" },
};

export default async function ReportPage({ searchParams }: { searchParams: Promise<Search> }) {
  const params = await searchParams;
  const period = first(params.period) === "month" ? "month" : "week";
  const r = await getReport(period);
  if (!r) return <Unavailable />;
  const p = { ...params, period };
  return (
    <div className="s-page">
      <section className="s-page-head">
        <span className="s-eyebrow">{period === "month" ? "Monthly" : "Weekly"} report</span>
        <h1>The {period} in AI.</h1>
        <p className="s-lead">
          {day(r.since)} – {day(r.until)}. Every figure is counted from the catalogue, papers and releases OpenAgentNet
          tracks; nothing here is estimated or written by a model.
        </p>
      </section>
      <Chips look="tabs" base="/reports" params={p} name="period" label="Period" allLabel={null} options={[["week", "This week"], ["month", "This month"]]} />

      <div className="s-quality-tiles">
        <div className="s-quality-tile">
          <span className="s-muted">listings released</span>
          <strong>{r.released_by_type.reduce((a, b) => a + b.count, 0).toLocaleString()}</strong>
        </div>
        <div className="s-quality-tile">
          <span className="s-muted">published releases</span>
          <strong>{r.releases.toLocaleString()}</strong>
        </div>
        <div className="s-quality-tile">
          <span className="s-muted">papers submitted</span>
          <strong>{r.papers.toLocaleString()}</strong>
        </div>
      </div>

      {r.released_by_type.length > 0 && (
        <section className="s-res-section">
          <h2>Released, by type</h2>
          <div className="s-count-grid">
            {r.released_by_type.map((t) => (
              <Link key={t.resource_type} href={`/new?window=${period}&category=${t.resource_type}`}>
                <span>{heading(t.resource_type)}</span>
                <strong>{t.count.toLocaleString("en-GB")}</strong>
              </Link>
            ))}
          </div>
        </section>
      )}

      {r.most_popular_new.length > 0 && (
        <section className="s-res-section">
          <h2>Most popular new releases</h2>
          <ul className="s-feed s-rows">
            {r.most_popular_new.map((x) => (
              <li key={x.slug}>
                <Link href={`/r/${x.slug}`}>{x.name}</Link>{" "}
                <span className="s-muted">
                  {x.resource_type.replace(/-/g, " ")} · released {day(x.released_at)}
                </span>
              </li>
            ))}
          </ul>
        </section>
      )}

      {r.breaking_releases.length > 0 && (
        <section className="s-res-section">
          <h2>Releases whose notes mention breaking changes</h2>
          <ul className="s-feed">
            {r.breaking_releases.map((x) => (
              <ReleaseItem key={x.id} r={x} />
            ))}
          </ul>
        </section>
      )}
      {r.security_releases.length > 0 && (
        <section className="s-res-section">
          <h2>Releases whose notes mention security</h2>
          <ul className="s-feed">
            {r.security_releases.map((x) => (
              <ReleaseItem key={x.id} r={x} />
            ))}
          </ul>
        </section>
      )}

      {r.rising_stars.length > 0 && (
        <section className="s-res-section">
          <h2>Fastest GitHub star growth</h2>
          <ul className="s-feed s-rows">
            {r.rising_stars.map((m) => (
              <li key={m.slug}>
                <Link href={`/r/${m.slug}`}>{m.name}</Link>{" "}
                <span className="s-muted">
                  +{m.change.toLocaleString()} ({m.change_pct}%) between {day(m.measured_from)} and {day(m.measured_to)}
                </span>
              </li>
            ))}
          </ul>
        </section>
      )}

      {r.research_topics.length > 0 && (
        <section className="s-res-section">
          <h2>Research topics</h2>
          <ul className="s-feed s-rows">
            {r.research_topics.map((t) => (
              <li key={t.topic}>
                <Link href={`/research?topic=${t.topic}`}>{t.name}</Link>{" "}
                <span className="s-muted">
                  {t.papers} papers (previous {period}: {t.previous_window})
                </span>
              </li>
            ))}
          </ul>
        </section>
      )}

      {r.papers_most_cited.length > 0 && (
        <section className="s-res-section">
          <h2>Most-cited new papers</h2>
          <ul className="s-feed">
            {r.papers_most_cited.map((x) => (
              <PaperRow key={x.slug} p={x} />
            ))}
          </ul>
        </section>
      )}
    </div>
  );
}
