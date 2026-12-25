import type { Metadata } from "next";
import { Unavailable } from "@/components/catalogue/Unavailable";
import { Chips, MoreFilters, Pager, SearchForm } from "@/components/intel/Pager";
import { Endless } from "@/components/site/Endless";
import { first, getAnnouncements, pages, qs, type Search } from "@/lib/intel";

export const metadata: Metadata = {
  title: "AI news — OpenAgentNet",
  description: "The latest AI headlines from the labs' own blogs and from independent press, linked to the original.",
  alternates: { canonical: "/news" },
};

export default async function NewsPage({ searchParams }: { searchParams: Promise<Search> }) {
  const params = await searchParams;
  const kind = first(params.kind);
  const saved = kind === "official" || kind === "press" ? kind : undefined;
  const data = await getAnnouncements(params, saved);
  if (!data) return <Unavailable />;
  const path = `/intel/announcements${qs(params, ["publisher", "q"], { kind: saved })}`;
  // Community stories follow the saved headlines unless one publisher or kind was picked.
  const open = kind === "community" || (!saved && !first(params.publisher));
  return (
    <div className="s-page">
      <section className="s-page-head">
        <span className="s-eyebrow">News</span>
        <h1>What happened in AI.</h1>
        <p className="s-lead">
          {data.total.toLocaleString("en-GB")} headlines, newest first. Each one opens the original article. Posts from
          labs and projects are marked official, reporting by independent outlets press, and links shared on
          Hacker News and DEV community.
        </p>
      </section>
      <SearchForm base="/news" params={params} placeholder="Search headlines" />
      <Chips base="/news" params={{ ...params, publisher: undefined }} name="kind" allLabel="All news" options={[["official", "Official"], ["press", "Press"], ["community", "Community"]]} />
      <MoreFilters label="Sources" active={first(params.publisher) ? 1 : 0}>
        <Chips base="/news" params={params} name="publisher" allLabel="Every source" options={data.publishers.map((p) => [p, p])} />
      </MoreFilters>
      <Endless
        key={path}
        kind="news"
        initial={kind === "community" ? [] : data.items}
        page={kind === "community" ? 1 : data.page}
        pages={kind === "community" ? 1 : pages(data)}
        more={path}
        live={open ? `/intel/news/live${qs(params, ["q"])}` : undefined}
        empty={<p className="s-empty">No headline matches.</p>}
      />
      <noscript>
        <Pager base="/news" params={params} page={data.page} pages={pages(data)} />
      </noscript>
    </div>
  );
}
