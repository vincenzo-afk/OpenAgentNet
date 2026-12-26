import type { Metadata } from "next";
import Link from "next/link";
import { Unavailable } from "@/components/catalogue/Unavailable";
import { getQuality } from "@/lib/catalogue";

export const metadata: Metadata = {
  title: "Catalogue quality — InterAgent Protocol",
  description: "How complete, current and verified the catalogue is, counted from the data itself.",
  alternates: { canonical: "/explore/quality" },
};

const pct = (v: number | null) => (v === null ? "—" : `${v}%`);

export default async function QualityPage() {
  const q = await getQuality();
  if (!q) return <Unavailable />;
  const tiles: [string, string, string][] = [
    ["Resources", q.resources.toLocaleString("en-GB"), "Visible listings"],
    ["Source attribution", pct(q.source_attribution_pct), "Link to an official source"],
    ["Licence identified", pct(q.license_identified_pct), "Licence class known"],
    ["Metadata completeness", pct(q.metadata_completeness_pct), "Summary, publisher, licence, version, docs, link"],
    ["Checked in 30 days", pct(q.checked_last_30_days_pct), "Re-read from its sources recently"],
    ["Links working", pct(q.links.working_pct), `${q.links.working} of ${q.links.checked} checked`],
    ["Search success", pct(q.search_last_30_days.success_pct), `${q.search_last_30_days.searches} searches in 30 days`],
    ["Search click-through", pct(q.search_last_30_days.click_through_pct), "Results opened per search"],
  ];
  return (
    <div className="s-page">
      <section className="s-page-head">
        <span className="s-eyebrow">Transparency</span>
        <h1>Catalogue quality.</h1>
        <p className="s-lead">
          Counted from the data on {new Date(q.generated_at).toUTCString().slice(0, 16)}. A listing being here does not
          mean it is safe or endorsed; the checks below say exactly what was verified.
        </p>
      </section>

      <div className="s-quality-tiles">
        {tiles.map(([title, value, note]) => (
          <div key={title} className="s-quality-tile">
            <span className="s-muted">{title}</span>
            <strong>{value}</strong>
            <small>{note}</small>
          </div>
        ))}
      </div>

      <section className="s-res-section">
        <h2>Verification coverage</h2>
        <table className="s-compare s-quality-table">
          <thead>
            <tr>
              <th scope="col">Check</th>
              <th scope="col">Checked</th>
              <th scope="col">Passed</th>
            </tr>
          </thead>
          <tbody>
            {q.verification.map((c) => (
              <tr key={c.key}>
                <th scope="row">{c.label}</th>
                <td>{c.checked.toLocaleString("en-GB")}</td>
                <td>{c.passed.toLocaleString("en-GB")}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </section>

      <section className="s-res-section">
        <h2>Sources and duplicates</h2>
        <ul className="s-plain-list">
          {Object.entries(q.by_source)
            .sort((a, b) => b[1] - a[1])
            .map(([source, n]) => (
              <li key={source}>
                <span>{source}</span> <span className="s-muted">{n.toLocaleString("en-GB")} listings</span>
              </li>
            ))}
          <li>
            <span>Listings combining several sources</span>{" "}
            <span className="s-muted">{q.duplicates.merged_from_several_sources}</span>
          </li>
          <li>
            <span>Names listed more than once (possible duplicates to review)</span>{" "}
            <span className="s-muted">{q.duplicates.names_listed_more_than_once}</span>
          </li>
          <li>
            <span>New versions recorded in 30 days</span> <span className="s-muted">{q.version_updates_last_30_days}</span>
          </li>
          <li>
            <span>Submissions</span>{" "}
            <span className="s-muted">
              {Object.entries(q.submissions)
                .map(([k, v]) => `${v} ${k}`)
                .join(" · ") || "none yet"}
            </span>
          </li>
        </ul>
        <p className="s-note">
          Found a problem? <Link href="/explore/submit">Report it</Link>.
        </p>
      </section>
    </div>
  );
}
