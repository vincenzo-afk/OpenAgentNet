import type { Metadata } from "next";
import { FollowList } from "@/components/intel/FollowList";
import Link from "next/link";
import { Unavailable } from "@/components/catalogue/Unavailable";
import { Browse, Chips, Pager, ResultsBar, SearchForm } from "@/components/intel/Pager";
import { day, first, getPrompts, pages, qs, type Search } from "@/lib/intel";

export const metadata: Metadata = {
  title: "AI prompt library — InterAgent Protocol",
  description: "Reusable prompts for coding, research, RAG, agents and structured output, with versions and fill-in variables.",
  alternates: { canonical: "/prompts" },
};

export default async function PromptsPage({ searchParams }: { searchParams: Promise<Search> }) {
  const params = await searchParams;
  const data = await getPrompts(qs(params, ["q", "category", "complexity", "output_format", "model", "author", "license", "sort", "min_helpful", "page"]));
  if (!data) return <Unavailable />;
  const used = data.categories.filter((c) => c.count > 0 || c.slug === first(params.category));
  return (
    <div className="s-page">
      <section className="s-page-head">
        <span className="s-eyebrow">Prompts</span>
        <h1>Prompts worth reusing.</h1>
        <p className="s-lead">
          {data.total.toLocaleString("en-GB")} prompts. Each one is reviewed by a moderator before it appears, keeps every earlier
          version, and lists its fill-in variables. A model named on a prompt is what its author wrote it for, not a test
          result.{" "}
          <Link href="/prompts/submit" className="s-link">
            Submit a prompt
          </Link>
          .
        </p>
        <SearchForm base="/prompts" params={params} placeholder="Describe what you need, e.g. review a pull request" keep={["category"]} />
        <FollowList />
      </section>
      <Browse
        base="/prompts"
        params={params}
        names={["category", "complexity", "output_format"]}
        keep={["q", "sort"]}
        filters={
          <>
            <Chips base="/prompts" params={params} name="category" label="Category" allLabel="Every category" options={used.map((c) => [c.slug, `${c.name} (${c.count})`])} />
            <Chips base="/prompts" params={params} name="complexity" label="Level" allLabel="Any level" options={[["basic", "Basic"], ["intermediate", "Intermediate"], ["advanced", "Advanced"]]} />
            <Chips base="/prompts" params={params} name="output_format" label="Output" allLabel="Any output" options={[["text", "Text"], ["markdown", "Markdown"], ["json", "JSON"], ["code", "Code"]]} />
          </>
        }
      >
      <ResultsBar total={data.total} noun="prompts">
        <Chips look="sort" base="/prompts" params={{ ...params, sort: first(params.sort) || "updated" }} name="sort" label="Order" allLabel={null} options={[["updated", "Recently updated"], ["newest", "Recently added"], ["helpful", "Most helpful"]]} />
      </ResultsBar>
      {data.items.length ? (
        <div className="s-endless">
        <ul className="s-feed">
          {data.items.map((p) => (
            <li key={p.slug} className="s-feed-item">
              <p className="s-item-top">
                <span>{p.category_name}</span>
                <span>Updated {day(p.updated_at)}</span>
              </p>
              <h3 className="s-feed-title">
                <Link href={`/prompts/${p.slug}`}>{p.title}</Link>
              </h3>
              <p className="s-item-text">{p.description}</p>
              {p.variables.length > 0 && <p className="s-item-sub">Fill in: {p.variables.join(", ")}</p>}
              <div className="s-res-meta s-item-facts">
                <span>{p.complexity}</span>
                <span>By {p.author}</span>
                <span>Version {p.version}</span>
                {p.helpful > 0 && <span>{p.helpful} found it helpful</span>}
              </div>
            </li>
          ))}
        </ul>
        </div>
      ) : (
        <p className="s-empty">No prompts match.</p>
      )}
      <Pager base="/prompts" params={params} page={data.page} pages={pages(data)} />
      </Browse>
    </div>
  );
}
