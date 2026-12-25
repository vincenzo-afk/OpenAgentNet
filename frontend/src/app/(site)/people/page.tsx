import type { Metadata } from "next";
import { FollowList } from "@/components/intel/FollowList";
import Link from "next/link";
import { Unavailable } from "@/components/catalogue/Unavailable";
import { Chips, Pager, ResultsBar, SearchForm } from "@/components/intel/Pager";
import { YouTabs } from "@/components/intel/YouTabs";
import { EntryRow, PersonRow } from "@/components/profiles/Rows";
import { first, pages, qs, type Search } from "@/lib/intel";
import { getEntries, getPeople } from "@/lib/profiles";

export const metadata: Metadata = {
  title: "People and what they publish — OpenAgentNet",
  description: "Agents, MCP servers, tools and skills that people published on their OpenAgentNet profiles.",
  alternates: { canonical: "/people" },
};

export default async function PeoplePage({ searchParams }: { searchParams: Promise<Search> }) {
  const params = await searchParams;
  const people = first(params.show) === "people";
  const query = qs(params, ["q", "page", ...(people ? [] : ["kind"])]);
  const [entries, persons] = await Promise.all([people ? null : getEntries(query), people ? getPeople(query) : null]);
  const data = people ? persons : entries;
  if (!data) return <Unavailable />;
  return (
    <div className="s-page">
      <section className="s-page-head">
        <span className="s-eyebrow">People</span>
        <h1>Built by people here.</h1>
        <p className="s-lead">
          What members published on their own pages, newest first. Nobody reviews these before they appear, so look at who made something
          before you run it.
        </p>
        <SearchForm base="/people" params={params} placeholder={people ? "Search people" : "Search what people published"} keep={["show", "kind"]} />
        <FollowList />
      </section>
      <YouTabs />
      <Chips look="tabs" base="/people" params={{ q: params.q, show: params.show }} name="show" label="Show" allLabel="Published" options={[["people", "People"]]} />
      {entries && entries.kinds && (
        <ResultsBar total={data.total} noun="published">
          <Chips look="sort" base="/people" params={params} name="kind" label="What it is" options={Object.entries(entries.kinds)} />
        </ResultsBar>
      )}
      {data.items.length ? (
        <ul className="s-feed">
          {entries?.items.map((e) => <EntryRow key={e.id} e={e} />)}
          {persons?.items.map((p) => <PersonRow key={p.handle} p={p} />)}
        </ul>
      ) : (
        <p className="s-empty">
          {first(params.q) || first(params.kind) ? "Nothing matches. " : "Nobody has published anything yet. "}
          <Link href="/profile">Create a profile and publish the first</Link>
        </p>
      )}
      <Pager base="/people" params={params} page={data.page} pages={pages(data)} />
    </div>
  );
}
