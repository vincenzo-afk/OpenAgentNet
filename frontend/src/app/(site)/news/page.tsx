import type { Metadata } from "next";
import { Unavailable } from "@/components/catalogue/Unavailable";
import { Chips, Pager, SearchForm } from "@/components/intel/Pager";
import { ago, first, getAnnouncements, pages, type Search } from "@/lib/intel";

export const metadata: Metadata = {
  title: "AI news — OpenAgentNet",
  description: "The latest AI headlines from the labs' own blogs and from independent press, linked to the original.",
  alternates: { canonical: "/news" },
};

export default async function NewsPage({ searchParams }: { searchParams: Promise<Search> }) {
  const params = await searchParams;
  const kind = first(params.kind);
  const data = await getAnnouncements(params, kind === "official" || kind === "press" ? kind : undefined);
  if (!data) return <Unavailable />;
  return (
    <div className="s-page">
      <section className="s-page-head">
        <span className="s-eyebrow">News</span>
        <h1>What happened in AI.</h1>
        <p className="s-lead">
          {data.total.toLocaleString("en-GB")} headlines, newest first. Each one opens the original article. Posts from
          labs and projects are marked official; reporting by independent outlets is marked press.
        </p>
      </section>
      <SearchForm base="/news" params={params} placeholder="Search headlines" />
      <Chips base="/news" params={{ ...params, publisher: undefined }} name="kind" allLabel="All news" options={[["official", "Official"], ["press", "Press"]]} />
      <Chips base="/news" params={params} name="publisher" allLabel="Every source" options={data.publishers.map((p) => [p, p])} />
      <ul className="s-feed">
        {data.items.map((a) => (
          <li key={a.url}>
            <a className="s-feed-title" href={a.url} rel="noopener noreferrer" target="_blank">
              {a.title}
            </a>
            <p className="s-muted">
              {a.publisher} · {a.published_at ? ago(a.published_at) : `seen ${ago(a.discovered_at)}`}{" "}
              <span className="s-tag">{a.kind === "press" ? "Press" : "Official"}</span>
            </p>
          </li>
        ))}
        {data.items.length === 0 && <li className="s-empty">No headline matches.</li>}
      </ul>
      <Pager base="/news" params={params} page={data.page} pages={pages(data)} />
    </div>
  );
}
