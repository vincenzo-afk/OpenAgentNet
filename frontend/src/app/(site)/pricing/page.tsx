import type { Metadata } from "next";
import Link from "next/link";
import { Unavailable } from "@/components/catalogue/Unavailable";
import { Chips, ResultsBar, SearchForm } from "@/components/intel/Pager";
import { day, first, getPriceChanges, getPrices, usd, type Search } from "@/lib/intel";

export const metadata: Metadata = {
  title: "Hosted model prices and availability — InterAgent Protocol",
  description: "List prices per million tokens for hosted AI models, with the history of every change and withdrawal.",
  alternates: { canonical: "/pricing" },
};

type Props = { searchParams: Promise<Search> };

export default async function PricingPage({ searchParams }: Props) {
  const params = await searchParams;
  const [data, changes] = await Promise.all([getPrices(params), getPriceChanges()]);
  if (!data) return <Unavailable />;
  return (
    <div className="s-page">
      <section className="s-page-head">
        <span className="s-eyebrow">Pricing</span>
        <h1>What hosted models cost, and when it changed.</h1>
        <p className="s-lead">
          {data.total.toLocaleString("en-GB")} models as listed by OpenRouter, in US dollars per million tokens. These are
          OpenRouter&apos;s list prices; the provider&apos;s own price can differ. A new row is recorded only when a price,
          context length or listing changes, so the history below is a change log.
        </p>
        <SearchForm base="/pricing" params={params} placeholder="Model name, e.g. llama, gpt, mistral" keep={["sort"]} />
      </section>

      {changes && changes.items.length > 0 && (
        <section className="s-res-section">
          <h2>Recent changes</h2>
          <ul className="s-feed s-rows">
            {changes.items.slice(0, 12).map((c, i) => (
              <li key={i}>
                <Link href={`/pricing/${c.model_id}`}>{c.name}</Link>
                <span className="s-muted">
                  {c.available ? `${usd(c.prompt_usd_per_mtok)} in / ${usd(c.completion_usd_per_mtok)} out` : "No longer listed"} · {day(c.at)}
                </span>
              </li>
            ))}
          </ul>
        </section>
      )}

      <h2 className="s-block-title">All models</h2>
      <ResultsBar total={data.total} noun="models">
        <Chips
          look="sort"
          base="/pricing"
          params={{ ...params, sort: first(params.sort) || "name" }}
          name="sort"
          label="Order"
          allLabel={null}
          options={[["name", "Name"], ["input", "Cheapest input"], ["output", "Cheapest output"], ["context", "Longest context"]]}
        />
      </ResultsBar>
      <div className="s-itable-wrap">
        <table className="s-itable">
          <thead>
            <tr>
              <th>Model</th>
              <th>Input / 1M tokens</th>
              <th>Output / 1M tokens</th>
              <th>Context</th>
              <th>Status</th>
            </tr>
          </thead>
          <tbody>
            {data.items.map((m) => (
              <tr key={m.model_id}>
                <td>
                  <Link className="s-link" href={`/pricing/${m.model_id}`}>{m.name}</Link>
                  <div className="s-muted s-mono">{m.model_id}</div>
                </td>
                <td>{usd(m.prompt_usd_per_mtok)}</td>
                <td>{usd(m.completion_usd_per_mtok)}</td>
                <td>{m.context_length ? m.context_length.toLocaleString("en-GB") : "—"}</td>
                <td>{m.available ? "Listed" : `Withdrawn ${day(m.at)}`}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {data.total > data.items.length && <p className="s-muted">Showing {data.items.length} of {data.total}. Search to narrow down.</p>}
      <p className="s-muted">Source: openrouter.ai/api/v1/models, checked daily.</p>
    </div>
  );
}
