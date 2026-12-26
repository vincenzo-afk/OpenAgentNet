import type { Metadata } from "next";
import Link from "next/link";
import { Unavailable } from "@/components/catalogue/Unavailable";
import { Chips, Pager, ResultsBar, SearchForm } from "@/components/intel/Pager";
import { day, first, getConferences, pages, qs, type Conference, type Search } from "@/lib/intel";

export const metadata: Metadata = {
  title: "AI conference deadlines — InterAgent Protocol",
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
      <p className="s-item-top">
        <span>{place || "Place not announced"}</span>
        {c.dates && <span>{c.dates}</span>}
      </p>
      <h3 className="s-feed-title">
        {c.url ? (
          <a href={c.url} rel="noopener noreferrer" target="_blank">
            {c.name}
          </a>
        ) : (
          c.name
        )}
      </h3>
      {c.full_name && <p className="s-item-text">{c.full_name}</p>}
      {next && (
        <dl className="s-item-dates">
          <div>
            <dt>{next.label}</dt>
            <dd>
              {day(next.date)}, {next.time} {next.timezone}
              {left(next.at)}
            </dd>
          </div>
        </dl>
      )}
      {c.deadlines.length > (next ? 1 : 0) && (
        <details className="s-more-filters">
          <summary>All {c.deadlines.length} dates</summary>
          <dl className="s-item-dates">
            {c.deadlines.map((d) => (
              <div key={`${d.kind}-${d.label}-${d.date}`}>
                <dt>{d.label}</dt>
                <dd>
                  {day(d.date)}, {d.time} {d.timezone}
                </dd>
              </div>
            ))}
          </dl>
        </details>
      )}
      {c.topics.length > 0 && (
        <div className="s-res-meta s-item-facts">
          {c.topics.map((t) => (
            <span key={t}>{t}</span>
          ))}
        </div>
      )}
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
          {data.total.toLocaleString("en-GB")} AI, vision and graphics conferences. The dates come from the volunteer-kept lists{" "}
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
        <SearchForm base="/conferences" params={p} placeholder="Name, topic, city or country" keep={["view"]} />
      </section>
      <Chips
        look="tabs"
        base="/conferences"
        params={p}
        name="view"
        label="When"
        allLabel={null}
        options={[["open", "Open for submissions"], ["upcoming", "Taking place soon"], ["past", "Past"]]}
      />
      <ResultsBar total={data.total} noun="conferences" />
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
