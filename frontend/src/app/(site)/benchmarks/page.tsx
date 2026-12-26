import type { Metadata } from "next";
import Link from "next/link";
import { ArenaTabs, Tier } from "@/components/arena/Bits";
import { Unavailable } from "@/components/catalogue/Unavailable";
import { Browse, Chips, Pager, ResultsBar, SearchForm } from "@/components/intel/Pager";
import { getArena, getBenchmarks } from "@/lib/arena";
import { first, pages, type Search } from "@/lib/intel";

export const metadata: Metadata = {
  title: "AI benchmarks explained — InterAgent Protocol",
  description: "What each AI benchmark tests, who made it, how big it is, its licence and its limits, with the results.",
  alternates: { canonical: "/benchmarks" },
};

export default async function BenchmarksPage({ searchParams }: { searchParams: Promise<Search> }) {
  const params = await searchParams;
  const [data, arena] = await Promise.all([getBenchmarks(params), getArena()]);
  if (!data) return <Unavailable />;
  const base = "/benchmarks";
  const names = new Map((arena?.categories || []).map((c) => [c.slug, c.name]));
  return (
    <div className="s-page">
      <section className="s-page-head">
        <span className="s-eyebrow">Benchmarks</span>
        <h1>What the tests really test.</h1>
        <p className="s-lead">A benchmark is an exam for AI. Each page says what is asked, where the exam comes from, what it cannot tell you, and who did how well.</p>
        <SearchForm base={base} params={params} placeholder="e.g. maths, photos, speech" keep={["category", "tier", "sort"]} />
      </section>
      <ArenaTabs here="/benchmarks" />
      <Browse
        base={base}
        params={params}
        names={["category", "tier"]}
        keep={["q", "sort"]}
        filters={
          <>
            <Chips
              base={base}
              params={params}
              name="tier"
              label="Evidence"
              options={[["independent", "Independent"], ["collected", "Collected"], ["community", "Community"], ["official", "Claimed"], ["estimated", "Estimated"]]}
            />
            <Chips base={base} params={params} name="category" label="Kind" options={(arena?.categories || []).filter((c) => c.benchmarks).map((c) => [c.slug, c.name])} />
          </>
        }
      >
        <ResultsBar total={data.total} noun="benchmarks">
          <Chips look="sort" base={base} params={{ ...params, sort: first(params.sort) || "models" }} name="sort" label="Order" allLabel={null} options={[["models", "Most models"], ["new", "Newest"], ["name", "Name"]]} />
        </ResultsBar>
        {data.items.length === 0 && <p className="s-empty">No benchmark fits.</p>}
        <ul className="ar-benches">
          {data.items.map((b) => (
            <li key={b.slug}>
              <h2>
                <Link href={`/benchmarks/${b.slug}`}>{b.name}</Link>
              </h2>
              <p>{b.about}</p>
              <p className="s-muted">
                {b.categories.map((c) => names.get(c) || c).join(", ")} · {b.status === "evaluated" ? `${b.models.toLocaleString("en-GB")} models` : "NOT EVALUATED"}
              </p>
              <span className="ar-marks">
                {b.tiers.map((t) => (
                  <Tier key={t} id={t} />
                ))}
              </span>
            </li>
          ))}
        </ul>
        <Pager base={base} params={params} page={data.page} pages={pages(data)} />
      </Browse>
    </div>
  );
}
