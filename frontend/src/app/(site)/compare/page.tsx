import type { Metadata } from "next";
import Link from "next/link";
import { Unavailable } from "@/components/catalogue/Unavailable";
import { cell, compareResources, type Params } from "@/lib/catalogue";

export const metadata: Metadata = {
  title: "Compare AI resources — InterAgent Protocol",
  description: "Compare models, agents, tools and more side by side: licence, pricing, maintenance and specs.",
  robots: { index: false, follow: true },
};

export default async function ComparePage({ searchParams }: { searchParams: Promise<Params> }) {
  const params = await searchParams;
  const raw = typeof params.slugs === "string" ? params.slugs : "";
  const slugs = raw.split(",").map((s) => (/[A-Z\s]/.test(s.trim()) ? s.trim().toLowerCase().replace(/[^a-z0-9]+/g, "-") : s.trim())).filter(Boolean).slice(0, 4);
  const data = slugs.length >= 2 ? await compareResources(slugs) : null;
  if (data === undefined) return <Unavailable />;

  return (
    <div className="s-page">
      <section className="s-page-head">
        <span className="s-eyebrow">Side by side</span>
        <h1>Which one suits you?</h1>
        <p className="s-lead">
          Put up to four side by side. Differences are marked. The easy way: open anything you like and choose{" "}
          <em>Compare them side by side</em>. Or type their names here, separated by commas. For test scores of models, use <Link href="/compare/models">the model comparison</Link>.
        </p>
        <form action="/compare" className="s-inline-form">
          <label htmlFor="slugs" className="sr-only">
            Names, separated by commas
          </label>
          <input id="slugs" name="slugs" defaultValue={raw} placeholder="ollama, llama-cpp, vllm" />
          <button type="submit" className="s-btn">
            Compare
          </button>
        </form>
      </section>

      {data && data.missing.length > 0 && <p className="s-empty">Not found: {data.missing.join(", ")}</p>}

      {data && data.resources.length >= 2 && (
        <div className="s-compare-wrap">
          <table className="s-compare">
            <thead>
              <tr>
                <th scope="col">
                  <span className="sr-only">Field</span>
                </th>
                {data.resources.map((r) => (
                  <th key={r.slug} scope="col">
                    <Link href={`/r/${r.slug}`}>{r.name}</Link>
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              <tr>
                <th scope="row">Summary</th>
                {data.resources.map((r) => (
                  <td key={r.slug}>{r.summary}</td>
                ))}
              </tr>
              {data.rows.map((row) => (
                <tr key={row.key} className={row.differs ? "s-differs" : undefined}>
                  <th scope="row">
                    {row.label}
                    {row.differs && <span className="sr-only"> (differs)</span>}
                  </th>
                  {row.values.map((v, i) => (
                    <td key={i}>{cell(v)}</td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
