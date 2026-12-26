import type { Metadata } from "next";
import Link from "next/link";
import { ArenaTabs, Model, MODEL_FILTERS, ModelFilters } from "@/components/arena/Bits";
import { Unavailable } from "@/components/catalogue/Unavailable";
import { Browse, Chips, Pager, ResultsBar, SearchForm } from "@/components/intel/Pager";
import { getArena, getModels, money } from "@/lib/arena";
import { day, first, pages, type Search } from "@/lib/intel";

export const metadata: Metadata = {
  title: "AI models with test results — InterAgent Protocol",
  description: "Every AI model with published benchmark results or speed measurements, with size, price, weights and release date where known.",
  alternates: { canonical: "/models" },
};

export default async function ModelsPage({ searchParams }: { searchParams: Promise<Search> }) {
  const params = await searchParams;
  const [data, arena] = await Promise.all([getModels(params), getArena()]);
  if (!data) return <Unavailable />;
  const base = "/models";
  const category = first(params.category);
  return (
    <div className="s-page">
      <section className="s-page-head">
        <span className="s-eyebrow">Models</span>
        <h1>Every model with a result.</h1>
        <p className="s-lead">
          Models that somebody tested, and what is known about them. A dash means nobody told us. Looking for models to download? See <Link href="/explore/models">all models</Link>.
        </p>
        <SearchForm base={base} params={params} placeholder="Name or maker, e.g. qwen, mistral" keep={["category", "sort", ...MODEL_FILTERS]} />
      </section>
      <ArenaTabs here="/models" />
      <Browse
        base={base}
        params={params}
        names={["category", ...MODEL_FILTERS]}
        keep={["q", "sort"]}
        filters={
          <>
            <Chips base={base} params={params} name="category" label="Kind" options={(arena?.categories || []).filter((c) => c.benchmarks).map((c) => [c.slug, c.name, data.counts ? (data.counts.category?.[c.slug] ?? 0) : undefined])} />
            <ModelFilters base={base} params={params} makers={data.makers} counts={data.counts} />
          </>
        }
      >
        <ResultsBar total={data.total} noun="models">
          <Chips
            look="sort"
            base={base}
            params={{ ...params, sort: first(params.sort) || "results" }}
            name="sort"
            label="Order"
            allLabel={null}
            options={[["results", "Most tested"], ["new", "Newest"], ["price", "Cheapest"], ["size", "Smallest"], ["name", "Name"]]}
          />
        </ResultsBar>
        {data.items.length === 0 ? (
          <p className="s-empty">No model fits. Try fewer filters{category ? " or another kind" : ""}.</p>
        ) : (
          <div className="s-itable-wrap">
            <table className="s-itable">
              <thead>
                <tr>
                  <th>Model</th>
                  <th>Tests</th>
                  <th>Weights</th>
                  <th>Size</th>
                  <th>Price</th>
                  <th>Released</th>
                </tr>
              </thead>
              <tbody>
                {data.items.map((m) => (
                  <tr key={m.slug}>
                    <td>
                      <Model m={m} />
                    </td>
                    <td className="ar-num">{m.tracks || "Speed only"}</td>
                    <td>{m.open == null ? "—" : m.open ? "Open" : "Closed"}</td>
                    <td className="ar-num">{m.params_b ? `${m.params_b.toLocaleString("en-GB", { maximumSignificantDigits: 3 })} B` : "—"}</td>
                    <td className="ar-num">{m.price ? money(m.price.output) : "—"}</td>
                    <td>{m.released ? day(m.released) : "—"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        <Pager base={base} params={params} page={data.page} pages={pages(data)} />
        <p className="s-muted">Size: billion parameters. Price: US$ per million output tokens at OpenRouter.</p>
      </Browse>
    </div>
  );
}
