import type { Metadata } from "next";
import Link from "next/link";
import { Unavailable } from "@/components/catalogue/Unavailable";
import { Chips, Pager, SearchForm } from "@/components/intel/Pager";
import { PaperRow, ReleaseItem } from "@/components/intel/Rows";
import { day, first, getFeed, pages, qs, type FeedItem, type PaperCard, type ReleaseRow, type Search } from "@/lib/intel";

export const metadata: Metadata = {
  title: "New this week in AI — OpenAgentNet",
  description: "New AI models, agents, tools, MCP servers, datasets, papers and releases, by their real release dates.",
  alternates: { canonical: "/new" },
};

type Props = { searchParams: Promise<Search> };

const VIEWS: [string, string][] = [
  ["released", "Newly released"],
  ["listed", "Newly listed"],
  ["updated", "Updated"],
  ["releases", "Releases"],
  ["papers", "Papers"],
  ["community", "Community submissions"],
];
const CATS: [string, string][] = [
  ["models", "Models"],
  ["agents", "Agents"],
  ["tools", "Tools"],
  ["mcp-servers", "MCP servers"],
  ["skills", "Skills"],
  ["workflows", "Workflows"],
  ["coding-agents", "Coding agents"],
  ["frameworks", "Frameworks"],
  ["sdks", "SDKs"],
  ["datasets", "Datasets"],
  ["local-inference", "Local inference"],
];

function ResourceItem({ r }: { r: FeedItem }) {
  return (
    <li className="s-feed-item">
      <Link href={`/r/${r.slug}`} className="s-feed-title">
        {r.name}
      </Link>
      <p className="s-muted">
        {r.resource_type.replace(/-/g, " ")}
        {r.publisher && ` · ${r.publisher}`} · source: {r.source}
      </p>
      <p className="s-muted">
        {r.feed_kind === "updated"
          ? `New version ${r.version ?? ""} seen ${day(r.version_seen_at)}`
          : r.feed_kind === "newly-listed"
            ? `Released ${day(r.released_at)}, first listed here ${day(r.discovered_at)}`
            : `Released ${day(r.released_at)}`}
      </p>
      {r.summary && <p>{r.summary}</p>}
    </li>
  );
}

export default async function NewPage({ searchParams }: Props) {
  const params = await searchParams;
  const view = first(params.view) || "released";
  const window = first(params.window) || "week";
  const data = await getFeed(
    qs(params, ["category", "source", "publisher", "license_class", "pricing", "q", "sort", "page"], { view, window }),
  );
  if (!data) return <Unavailable />;
  const p = { ...params, view, window };
  return (
    <div className="s-page">
      <section className="s-page-head">
        <span className="s-eyebrow">New this {window === "today" ? "day" : window}</span>
        <h1>What just appeared.</h1>
        <p className="s-lead">
          {data.counts.released.toLocaleString()} listings released and {data.counts.listed.toLocaleString()} older ones newly listed
          since {day(data.since)}. &quot;Newly released&quot; uses each source&apos;s own release date; something we only just found is
          shown under &quot;Newly listed&quot; with both dates.
        </p>
      </section>
      <Chips base="/new" params={p} name="window" allLabel={null} options={[["today", "Today"], ["week", "This week"], ["month", "This month"]]} />
      <Chips base="/new" params={p} name="view" allLabel={null} options={VIEWS} />
      {!["papers"].includes(view) && <Chips base="/new" params={p} name="category" options={CATS} allLabel="Every category" />}
      {["released", "listed", "community"].includes(view) && (
        <>
          <Chips base="/new" params={p} name="license_class" allLabel="Any licence" options={[["open-source", "Open source"], ["open-weight", "Open weight"], ["proprietary", "Proprietary"]]} />
          <Chips base="/new" params={p} name="pricing" allLabel="Any price" options={[["free", "Free"], ["freemium", "Freemium"], ["paid", "Paid"]]} />
          <Chips base="/new" params={p} name="sort" allLabel={null} options={[["newest", "Newest"], ["popular", "Most popular"]]} />
        </>
      )}
      {view !== "releases" && <SearchForm base="/new" params={p} placeholder="Search recent items" keep={["view", "window", "category"]} />}
      {data.items.length ? (
        <ul className="s-feed">
          {data.items.map((item) =>
            view === "papers" ? (
              <PaperRow key={(item as PaperCard).slug} p={item as PaperCard} />
            ) : view === "releases" ? (
              <ReleaseItem key={(item as ReleaseRow).id} r={item as ReleaseRow} />
            ) : (
              <ResourceItem key={(item as FeedItem).slug} r={item as FeedItem} />
            ),
          )}
        </ul>
      ) : (
        <p className="s-empty">Nothing in this window yet.</p>
      )}
      <Pager base="/new" params={p} page={data.page} pages={pages(data)} />
    </div>
  );
}
