import type { Metadata } from "next";
import Link from "next/link";
import { Unavailable } from "@/components/catalogue/Unavailable";
import { Chips, Pager, SearchForm } from "@/components/intel/Pager";
import { day, first, getConferences, pages, qs, type Conference, type Search } from "@/lib/intel";

export const metadata: Metadata = {
  title: "AI conference deadlines — OpenAgentNet",
  description: "Submission deadlines, dates and places of AI, machine learning, vision, language and robotics conferences.",
  alternates: { canonical: "/conferences" },
};

function left(at: string | null): string {
  if (!at) return "";
  const hours = Math.floor((Date.parse(at) - Date.now()) / 3_600_000);
  if (hours < 0) return "";
  if (hours < 48) return ` · ${hours} ${hours === 1 ? "hour" : "hours"} left`;
  return ` · ${Math.floor(hours / 24)} days left`;
}

function Row({ c }: { c: Conference }) {
  const next = c.next_deadline;
  const place = [c.city, c.country].filter(Boolean).join(", ");
  return (
    <li className="s-feed-item">
      {c.url ? (
        <a className="s-feed-title" href={c.url} rel="noopener noreferrer" target="_blank">
          {c.name}
        </a>
      ) : (
        <span className="s-feed-title">{c.name}</span>
      )}
      <p className="s-muted">{[c.full_name, place, c.dates].filter(Boolean).join(" · ")}</p>
      {next && (
        <p>
          <strong>
            {next.label}: {day(next.date)}, {next.time} {next.timezone}
          </strong>
          {left(next.at)}
        </p>
      )}
      {c.deadlines.length > (next ? 1 : 0) && (
        <details className="s-more-filters">
          <summary>All {c.deadlines.length} dates</summary>
          <ul>
            {c.deadlines.map((d) => (
              <li key={`${d.kind}-${d.label}-${d.date}`} className="s-muted">
                {d.label}: {day(d.date)}, {d.time} {d.timezone}
              </li>
            ))}
          </ul>
        </details>
      )}
      {c.topics.length > 0 && <p className="s-muted">{c.topics.join(", ")}</p>}
    </li>
  );
}

export default async function ConferencesPage({ searchParams }: { searchParams: Promise<Search> }) {
  const params = await searchParams;
  const view = first(params.view) || "open";
  const data = await getConferences(qs(params, ["q", "page"], { view }));
  if (!data) return <Unavailable />;
  const p = { ...params, view };
  return (
    <div className="s-page">
      <section className="s-page-head">
        <span className="s-eyebrow">Conferences</span>
        <h1>Submit before it closes.</h1>
        <p className="s-lead">
          {data.total.toLocaleString()} AI, vision and graphics conferences. The dates come from the volunteer-kept lists{" "}
          {data.sources.map((s, i) => (
            <span key={s.name}>
              {i > 0 && " and "}
              <a href={s.url} className="s-link" rel="noopener noreferrer" target="_blank">
                {s.name}
              </a>
            </span>
          ))}{" "}
          and can change, so check the conference&apos;s own site before you plan. AoE means the day ends when it has
          ended everywhere on Earth. Looking for something to build? See{" "}
          <Link href="/hackathons" className="s-link">
            hackathons
          </Link>
          .
        </p>
      </section>
      <Chips
        base="/conferences"
        params={p}
        name="view"
        allLabel={null}
        options={[["open", "Open for submissions"], ["upcoming", "Taking place soon"], ["past", "Past"]]}
      />
      <SearchForm base="/conferences" params={p} placeholder="Name, topic, city or country" keep={["view"]} />
      {data.items.length ? (
        <div className="s-endless"><ul className="s-feed">
          {data.items.map((c) => (
            <Row key={c.slug} c={c} />
          ))}
        </ul></div>
      ) : (
        <p className="s-empty">No conference matches. Try another word or list.</p>
      )}
      <Pager base="/conferences" params={p} page={data.page} pages={pages(data)} />
    </div>
  );
}
