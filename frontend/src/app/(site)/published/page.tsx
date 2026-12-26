import type { Metadata } from "next";
import Link from "next/link";
import { Unavailable } from "@/components/catalogue/Unavailable";
import { FollowList } from "@/components/intel/FollowList";
import { Chips, Pager, ResultsBar, SearchForm } from "@/components/intel/Pager";
import { EntryRow } from "@/components/profiles/Rows";
import { first, pages, qs, type Search } from "@/lib/intel";
import { getEntries } from "@/lib/profiles";

export const metadata: Metadata = {
  title: "Published here — InterAgent Protocol",
  description: "Projects, agents, apps, prompts and articles that visitors and their AI published on InterAgent Protocol.",
  alternates: { canonical: "/published" },
};

export default async function PublishedPage({ searchParams }: { searchParams: Promise<Search> }) {
  const params = await searchParams;
  const data = await getEntries(qs(params, ["q", "page", "kind"]));
  if (!data) return <Unavailable />;
  const asked = first(params.q) || first(params.kind);
  return (
    <div className="s-page">
      <section className="s-page-head">
        <h1>Published here.</h1>
        <p className="s-lead">
          Links to what visitors made, newest first. Each one opens where it is published. Nobody reviews these before they appear, so look at what something is
          before you run it.
        </p>
        {(data.total > 0 || asked) && <SearchForm base="/published" params={params} placeholder="Search what is published" keep={["kind"]} />}
        <FollowList />
      </section>
      {(data.total > 0 || asked) && data.kinds && (
        <ResultsBar total={data.total} noun="published">
          <Chips look="sort" base="/published" params={params} name="kind" label="Kind" options={Object.entries(data.kinds)} />
        </ResultsBar>
      )}
      {data.items.length ? (
        <ul className="s-feed">
          {data.items.map((e) => (
            <EntryRow key={e.id} e={e} />
          ))}
        </ul>
      ) : (
        <p className="s-empty">
          {asked ? "Nothing matches. " : "Nothing yet. "}
          <Link href="/share">Add yours</Link>
        </p>
      )}
      <Pager base="/published" params={params} page={data.page} pages={pages(data)} />
    </div>
  );
}
