import type { Metadata } from "next";
import Link from "next/link";
import { Unavailable } from "@/components/catalogue/Unavailable";
import { Chips, Pager, SearchForm } from "@/components/intel/Pager";
import { day, first, getPrompts, pages, qs, type Search } from "@/lib/intel";

export const metadata: Metadata = {
  title: "AI prompt library — OpenAgentNet",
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
          {data.total.toLocaleString()} prompts. Each one is reviewed by a moderator before it appears, keeps every earlier
          version, and lists its fill-in variables. A model named on a prompt is what its author wrote it for, not a test
          result.{" "}
          <Link href="/prompts/submit" className="s-link">
            Submit a prompt
          </Link>
          .
        </p>
      </section>
      <SearchForm base="/prompts" params={params} placeholder="Describe what you need, e.g. review a pull request" keep={["category"]} />
      <Chips base="/prompts" params={params} name="category" options={used.map((c) => [c.slug, `${c.name} (${c.count})`])} />
      <Chips base="/prompts" params={params} name="complexity" allLabel="Any level" options={[["basic", "Basic"], ["intermediate", "Intermediate"], ["advanced", "Advanced"]]} />
      <Chips base="/prompts" params={params} name="output_format" allLabel="Any output" options={[["text", "Text"], ["markdown", "Markdown"], ["json", "JSON"], ["code", "Code"]]} />
      <Chips base="/prompts" params={params} name="sort" allLabel={null} options={[["updated", "Recently updated"], ["newest", "Recently added"], ["helpful", "Most helpful"]]} />
      {data.items.length ? (
        <ul className="s-feed">
          {data.items.map((p) => (
            <li key={p.slug} className="s-feed-item">
              <Link href={`/prompts/${p.slug}`} className="s-feed-title">
                {p.title}
              </Link>
              <p className="s-muted">
                {p.category_name} · {p.complexity} · by {p.author} · v{p.version} · updated {day(p.updated_at)}
                {p.helpful > 0 && ` · ${p.helpful} found it helpful`}
                {p.variables.length > 0 && ` · variables: ${p.variables.join(", ")}`}
              </p>
              <p>{p.description}</p>
            </li>
          ))}
        </ul>
      ) : (
        <p className="s-empty">No prompts match.</p>
      )}
      <Pager base="/prompts" params={params} page={data.page} pages={pages(data)} />
    </div>
  );
}
