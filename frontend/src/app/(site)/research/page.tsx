import type { Metadata } from "next";
import { FollowList } from "@/components/intel/FollowList";
import Link from "next/link";
import { Unavailable } from "@/components/catalogue/Unavailable";
import { Browse, Chips, Pager, ResultsBar, SearchForm } from "@/components/intel/Pager";
import { Endless } from "@/components/site/Endless";
import { FollowButton } from "@/components/intel/Tracking";
import { first, getPapers, pages, qs, type Search } from "@/lib/intel";

export const metadata: Metadata = {
  title: "AI research papers — InterAgent Protocol",
  description: "Recent AI papers from arXiv by topic, with the authors' code links and citation counts from OpenAlex.",
  alternates: { canonical: "/research" },
};

type Props = { searchParams: Promise<Search> };

export default async function ResearchPage({ searchParams }: Props) {
  const params = await searchParams;
  const keep = ["q", "topic", "author", "institution", "venue", "new_code", "has_code", "since_days", "sort", "paper_type"];
  const data = await getPapers(qs(params, [...keep, "page"]));
  const path = `/intel/papers${qs(params, keep)}`;
  if (!data) return <Unavailable />;
  const topic = first(params.topic);
  return (
    <div className="s-page">
      <section className="s-page-head">
        <span className="s-eyebrow">Research</span>
        <h1>What scientists just published.</h1>
        <p className="s-lead">
          {data.total.toLocaleString("en-GB")} research papers about AI, free to read, with the authors&apos; own summaries. They come from arXiv, and most are written
          for specialists.
        </p>
        <SearchForm base="/research" params={params} placeholder="Title, author or topic words" keep={["topic"]} />
        <FollowList />
      </section>
      <Browse
        base="/research"
        params={params}
        names={["topic", "since_days", "has_code", "new_code", "paper_type"]}
        keep={["q", "sort", "author", "institution", "venue"]}
        filters={
          <>
            <Chips base="/research" params={params} name="topic" label="Topic" options={data.topics.map((t) => [t.slug, t.name])} allLabel="All topics" />
            <Chips base="/research" params={params} name="since_days" label="Submitted" allLabel="Any date" options={[["7", "Past week"], ["30", "Past month"], ["365", "Past year"]]} />
            <Chips base="/research" params={params} name="has_code" label="Code" allLabel="With or without" options={[["true", "Has code"], ["false", "No code linked"]]} />
            <Chips base="/research" params={params} name="new_code" label="Code released later" allLabel="All papers" options={[["true", "Only these"]]} />
            <Chips base="/research" params={params} name="paper_type" label="Type" allLabel="Any type" options={[["preprint", "Preprints"], ["journal", "Journal / conference"]]} />
          </>
        }
      >
      <ResultsBar total={data.total} noun="papers">
        <Chips look="sort" base="/research" params={{ ...params, sort: first(params.sort) || "newest" }} name="sort" label="Order" allLabel={null} options={[["newest", "Newest"], ["citations", "Most cited"], ["relevance", "Best match"]]} />
      </ResultsBar>
      {(first(params.institution) || first(params.author) || first(params.venue)) && (
        <p className="s-muted">
          Showing {first(params.author) && `author “${first(params.author)}” `}
          {first(params.institution) && `institution “${first(params.institution)}” `}
          {first(params.venue) && `venue “${first(params.venue)}”`}
          {" · "}
          <Link href="/research" className="s-link">clear</Link>
        </p>
      )}
      {topic && (
        <p>
          <FollowButton kind="topic" value={topic} label="Follow this topic" />
        </p>
      )}
      <Endless
        key={path}
        kind="papers"
        initial={data.items}
        page={data.page}
        pages={pages(data)}
        more={path}
        live={keep.some((k) => !["q", "topic", "sort"].includes(k) && first(params[k])) ? undefined : `/intel/papers/live${qs(params, ["q", "topic"])}`}
        startLiveAt={!first(params.sort) || first(params.sort) === "newest" ? "last-date" : ""}
        empty={<p className="s-empty">No papers match.</p>}
      />
      <noscript>
        <Pager base="/research" params={params} page={data.page} pages={pages(data)} />
      </noscript>
      </Browse>
      <p className="s-muted">
        <a href="/feeds/papers.xml" className="s-link">Atom feed</a> of new papers{topic ? " on this topic" : ""}:{" "}
        <code>/feeds/papers.xml{topic ? `?topic=${topic}` : ""}</code>
      </p>
    </div>
  );
}
