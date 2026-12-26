import type { Metadata } from "next";
import Link from "next/link";
import { ArenaTabs, NotEvaluated, StatusLine, Tier } from "@/components/arena/Bits";
import { Unavailable } from "@/components/catalogue/Unavailable";
import { getArena, score } from "@/lib/arena";
import { day } from "@/lib/intel";

export const metadata: Metadata = {
  title: "Model Arena — InterAgent Protocol",
  description: "Which AI model is best at what: rankings from published benchmark results, each with its source and how far it can be trusted.",
  alternates: { canonical: "/arena" },
};

export default async function ArenaPage() {
  const data = await getArena();
  if (!data) return <Unavailable />;
  const { counts } = data;
  const families = [...new Set(data.categories.map((c) => c.family))];
  return (
    <div className="s-page">
      <section className="s-page-head">
        <span className="s-eyebrow">Arena</span>
        <h1>Which model is best at what?</h1>
        <p className="s-lead">
          {counts.results.toLocaleString("en-GB")} published results of {counts.models.toLocaleString("en-GB")} models in {counts.benchmarks} tests. Every number shows where it comes from. We run no
          tests ourselves, and there is no overall winner: a model that writes well may be bad at maths.
        </p>
        <form action="/models" className="s-inline-form s-intel-search" role="search">
          <input name="q" placeholder="A model, e.g. claude, qwen, whisper" aria-label="Find a model" />
          <button className="s-btn s-btn-sm">Search</button>
        </form>
      </section>
      <ArenaTabs here="/arena" />
      <p className="s-muted">
        A number in the thousands is a rating from people&apos;s votes. A number without a sign, up to 100, is the average place in several tests: 100 is first. Open a card to see the tests.
      </p>

      {families.map((f) => (
        <section key={f} className="s-res-section">
          <h2>{f}</h2>
          <div className="ar-cats">
            {data.categories
              .filter((c) => c.family === f)
              .map((c) => (
                <article key={c.slug} className="ar-cat">
                  <h3>
                    <Link href={`/arena/${c.slug}`}>{c.name}</Link>
                  </h3>
                  <p className="s-muted">{c.about}</p>
                  {c.status === "ranked" ? (
                    <ol>
                      {c.top.map((t) => (
                        <li key={t.slug}>
                          <Link href={`/models/${t.slug}`}>{t.name}</Link>
                          <span className="ar-num">{score(t.score, t.unit)}</span>
                        </li>
                      ))}
                    </ol>
                  ) : c.status === "results" ? (
                    <p>No fair ranking yet. The single tests are listed.</p>
                  ) : (
                    <NotEvaluated />
                  )}
                  {c.status !== "not-evaluated" && <StatusLine status={c.status} benchmarks={c.benchmarks} models={c.models} />}
                </article>
              ))}
          </div>
        </section>
      ))}

      <section className="s-res-section" id="evidence">
        <h2>Evidence</h2>
        <p className="s-muted">Not every number is worth the same. Each result carries one of these marks.</p>
        <dl className="ar-tiers">
          {data.tiers.map((t) => (
            <div key={t.slug}>
              <dt>
                <Tier id={t.slug} />
              </dt>
              <dd>
                {t.about} <span className="s-muted">{(counts.tiers[t.slug] || 0).toLocaleString("en-GB")} results</span>
              </dd>
            </div>
          ))}
        </dl>
      </section>

      <section className="s-res-section" id="method">
        <h2>Method</h2>
        <ul className="ar-rules">
          <li>Scores are ranked only within one test, run by one source, with one metric. Different tests are never added up.</li>
          <li>Where a ranking uses several tests, it is the average place in them, and a model needs results in more than half.</li>
          <li>What makers claim about their own models is shown, but never decides a ranking.</li>
          <li>What is not known stays empty. A missing result is never a zero.</li>
          <li>Each model counts with its best setting, and that setting is named.</li>
          <li>When a source changes a number, the old one is kept as history.</li>
        </ul>
      </section>

      <section className="s-res-section" id="sources">
        <h2>Sources</h2>
        <div className="s-itable-wrap">
          <table className="s-itable">
            <thead>
              <tr>
                <th>Source</th>
                <th>Results</th>
                <th>Licence</th>
                <th>Last read</th>
              </tr>
            </thead>
            <tbody>
              {data.sources.map((s) => (
                <tr key={s.slug}>
                  <td>
                    <a className="s-link" href={s.url} target="_blank" rel="noopener noreferrer">
                      {s.name}
                    </a>
                    <div className="s-muted">{s.about}</div>
                  </td>
                  <td className="ar-num">{s.results.toLocaleString("en-GB")}</td>
                  <td>{s.license || "Not stated"}</td>
                  <td>
                    {s.read_at ? day(s.read_at) : "—"}
                    {s.error && <div className="s-muted">The last try failed</div>}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <p className="s-muted">Changes made to the data: selected columns, one spelling for each model, and fractions shown as per cent. Prices are OpenRouter&apos;s list prices.</p>
      </section>
    </div>
  );
}
