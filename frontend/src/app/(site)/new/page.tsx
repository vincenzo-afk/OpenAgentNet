import type { Metadata } from "next";
import { Unavailable } from "@/components/catalogue/Unavailable";
import { Browse, Chips, Pager, ResultsBar, SearchForm } from "@/components/intel/Pager";
import { Endless } from "@/components/site/Endless";
import { day, first, getFeed, pages, qs, type Search } from "@/lib/intel";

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

export default async function NewPage({ searchParams }: Props) {
  const params = await searchParams;
  const view = first(params.view) || "released";
  const window = first(params.window) || "week";
  const data = await getFeed(
    qs(params, ["category", "source", "publisher", "license_class", "pricing", "q", "sort", "page"], { view, window }),
  );
  if (!data) return <Unavailable />;
  const path = `/intel/new${qs(params, ["category", "source", "publisher", "license_class", "pricing", "q", "sort"], { view, window })}`;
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
        {view !== "releases" && <SearchForm base="/new" params={p} placeholder="Search recent items" keep={["view", "window", "category"]} />}
      </section>
      <Browse
        base="/new"
        params={p}
        names={["category", "license_class", "pricing"]}
        keep={["q", "view", "window", "sort"]}
        filters={
          <>
            <Chips base="/new" params={p} name="window" label="Period" allLabel={null} options={[["today", "Today"], ["week", "This week"], ["month", "This month"]]} />
            {view !== "papers" && <Chips base="/new" params={p} name="category" label="Category" options={CATS} allLabel="Every category" />}
            {["released", "listed", "community"].includes(view) && (
              <>
                <Chips base="/new" params={p} name="license_class" label="Licence" allLabel="Any licence" options={[["open-source", "Open source"], ["open-weight", "Open weight"], ["proprietary", "Proprietary"]]} />
                <Chips base="/new" params={p} name="pricing" label="Price" allLabel="Any price" options={[["free", "Free"], ["freemium", "Freemium"], ["paid", "Paid"]]} />
              </>
            )}
          </>
        }
      >
      <Chips look="tabs" base="/new" params={p} name="view" label="What to show" allLabel={null} options={VIEWS} />
      <ResultsBar total={data.total} noun="in this period">
        {["released", "listed", "community"].includes(view) && (
          <Chips look="sort" base="/new" params={{ ...p, sort: first(params.sort) || "newest" }} name="sort" label="Order" allLabel={null} options={[["newest", "Newest"], ["popular", "Most popular"]]} />
        )}
      </ResultsBar>
      <Endless
        key={path}
        kind={view === "papers" ? "papers" : view === "releases" ? "releases" : "recent"}
        initial={data.items}
        page={data.page}
        pages={pages(data)}
        more={path}
        empty={<p className="s-empty">Nothing in this window yet.</p>}
      />
      <noscript>
        <Pager base="/new" params={p} page={data.page} pages={pages(data)} />
      </noscript>
      </Browse>
    </div>
  );
}
