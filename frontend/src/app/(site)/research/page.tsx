import type { Metadata } from "next";
import Link from "next/link";
import { Unavailable } from "@/components/catalogue/Unavailable";
import { Chips, Pager, SearchForm } from "@/components/intel/Pager";
import { PaperRow } from "@/components/intel/Rows";
import { FollowButton } from "@/components/intel/Tracking";
import { first, getPapers, pages, qs, type Search } from "@/lib/intel";

export const metadata: Metadata = {
  title: "AI research papers — OpenAgentNet",
  description: "Recent AI papers from arXiv by topic, with the authors' code links and citation counts from OpenAlex.",
  alternates: { canonical: "/research" },
};

type Props = { searchParams: Promise<Search> };

export default async function ResearchPage({ searchParams }: Props) {
  const params = await searchParams;
  const data = await getPapers(qs(params, ["q", "topic", "author", "institution", "venue", "new_code", "has_code", "since_days", "sort", "page", "paper_type"]));
  if (!data) return <Unavailable />;
  const topic = first(params.topic);
  return (
    <div className="s-page">
      <section className="s-page-head">
        <span className="s-eyebrow">Research</span>
        <h1>AI papers, as published.</h1>
        <p className="s-lead">
          {data.total.toLocaleString()} papers from the arXiv API. Abstracts are the authors&apos; own. Topics are matched from
          each paper&apos;s arXiv categories and wording, so a paper can sit under several. Citation counts come from OpenAlex
          where it has them.
        </p>
      </section>
      <SearchForm base="/research" params={params} placeholder="Title, author or topic words" keep={["topic"]} />
      <Chips base="/research" params={params} name="topic" options={data.topics.map((t) => [t.slug, t.name])} allLabel="All topics" />
      <Chips
        base="/research"
        params={params}
        name="since_days"
        allLabel="Any date"
        options={[["7", "Past week"], ["30", "Past month"], ["365", "Past year"]]}
      />
      <Chips base="/research" params={params} name="has_code" allLabel="Code or not" options={[["true", "Has code"], ["false", "No code linked"]]} />
      <Chips base="/research" params={params} name="new_code" allLabel="All papers" options={[["true", "Code released later"]]} />
      <Chips base="/research" params={params} name="paper_type" allLabel="Any type" options={[["preprint", "Preprints"], ["journal", "Journal / conference"]]} />
      {(first(params.institution) || first(params.author) || first(params.venue)) && (
        <p className="s-muted">
          Showing {first(params.author) && `author “${first(params.author)}” `}
          {first(params.institution) && `institution “${first(params.institution)}” `}
          {first(params.venue) && `venue “${first(params.venue)}”`}
          {" · "}
          <Link href="/research" className="s-link">clear</Link>
        </p>
      )}
      <Chips base="/research" params={params} name="sort" allLabel={null} options={[["newest", "Newest"], ["citations", "Most cited"], ["relevance", "Best match"]]} />
      {topic && (
        <p>
          <FollowButton kind="topic" value={topic} label="Follow this topic" />
        </p>
      )}
      {data.items.length ? (
        <ul className="s-feed">
          {data.items.map((p) => (
            <PaperRow key={p.slug} p={p} />
          ))}
        </ul>
      ) : (
        <p className="s-empty">No papers match. Papers are loaded with <code>python -m app.catalogue papers</code>.</p>
      )}
      <Pager base="/research" params={params} page={data.page} pages={pages(data)} />
      <p className="s-muted">
        <a href="/feeds/papers.xml" className="s-link">Atom feed</a> of new papers{topic ? " on this topic" : ""}:{" "}
        <code>/feeds/papers.xml{topic ? `?topic=${topic}` : ""}</code>
      </p>
    </div>
  );
}
