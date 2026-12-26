import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";
import { ArenaTabs, Model, MODEL_FILTERS, ModelFilters, NotEvaluated, PICKS, setupText, Tier } from "@/components/arena/Bits";
import { CostChart } from "@/components/arena/CostChart";
import { Unavailable } from "@/components/catalogue/Unavailable";
import { Browse, Pager, ResultsBar } from "@/components/intel/Pager";
import { compareHref, getCosts, getRanking, money, score } from "@/lib/arena";
import { first, pages, type Search } from "@/lib/intel";

type Props = { params: Promise<{ category: string }>; searchParams: Promise<Search> };

export async function generateMetadata({ params }: Props): Promise<Metadata> {
  const { category } = await params;
  const r = await getRanking(category, {});
  if (!r) return { title: "Not found — InterAgent Protocol" };
  return { title: `Best AI models: ${r.category.name} — InterAgent Protocol`, description: `${r.category.about} ${r.method}`, alternates: { canonical: `/arena/${category}` } };
}

export default async function CategoryPage({ params, searchParams }: Props) {
  const [{ category }, search] = await Promise.all([params, searchParams]);
  const data = await getRanking(category, search);
  if (data === undefined) return <Unavailable />;
  if (!data) notFound();
  const base = `/arena/${category}`;
  const single = data.core.length === 1;
  const costs = data.status === "ranked" && single ? await getCosts(data.core[0].id) : null;
  const chosen = [...MODEL_FILTERS, "value"].filter((k) => first(search[k]));
  const pick = PICKS.find(([, set]) => chosen.length === Object.keys(set).length && chosen.every((k) => set[k] === first(search[k])));
  const leaders = data.page === 1 ? data.items.slice(0, 3).map((x) => x.model.slug) : [];
  return (
    <div className="s-page">
      <nav className="s-crumbs" aria-label="Breadcrumb">
        <Link href="/arena">Arena</Link> / <span>{data.category.name}</span>
      </nav>
      <section className="s-page-head">
        <span className="s-eyebrow">{data.category.family}</span>
        <h1>{data.category.name}</h1>
        <p className="s-lead">{data.category.about}</p>
      </section>
      <ArenaTabs here="" />

      {data.status === "not-evaluated" ? (
        <NotEvaluated>{data.method} We would rather show nothing than a guess.</NotEvaluated>
      ) : (
        <>
          <section className="s-res-section">
            <h2>How it is ranked</h2>
            <p>{data.method}</p>
            {data.core.length > 0 && (
              <ul className="ar-core">
                {data.core.map((t) => (
                  <li key={t.id}>
                    <Link className="s-link" href={`/benchmarks/${t.benchmark}?track=${encodeURIComponent(t.id)}`}>
                      {t.name}
                    </Link>{" "}
                    <Tier id={t.tier} />
                    <span className="s-muted">
                      {t.metric}, {t.source_name}, {t.models} models
                    </span>
                  </li>
                ))}
              </ul>
            )}
          </section>

          {data.status === "ranked" && (
            <Browse base={base} params={search} names={[...MODEL_FILTERS, "value"]} keep={["q"]} filters={<ModelFilters base={base} params={search} makers={data.makers} counts={data.counts} />}>
              <nav className="s-viewtabs" aria-label="Lists">
                {PICKS.map(([name, set]) => (
                  <Link key={name} href={`${base}${Object.keys(set).length ? `?${new URLSearchParams(set)}` : ""}`} className={pick?.[0] === name ? "is-on" : ""} aria-current={pick?.[0] === name ? "true" : undefined} rel="nofollow" scroll={false}>
                    {name}
                  </Link>
                ))}
              </nav>
              {pick?.[2] && <p className="s-muted">{pick[2]} The place is the one among all models.</p>}
              <ResultsBar total={data.total} noun="models">
                {leaders.length > 1 && (
                  <Link className="s-link" href={compareHref(leaders)} rel="nofollow">
                    Compare the first {leaders.length}
                  </Link>
                )}
              </ResultsBar>
              {data.items.length === 0 ? (
                <p className="s-empty">No model fits these filters. A model whose price, size or date is unknown is left out when you filter by it.</p>
              ) : (
                <div className="s-itable-wrap">
                  <table className="s-itable">
                    <thead>
                      <tr>
                        <th>Place</th>
                        <th>Model</th>
                        {!single && <th title="0 is last, 100 is first">Average place</th>}
                        {data.core.map((t) => (
                          <th key={t.id}>{t.name}</th>
                        ))}
                        <th>Price</th>
                      </tr>
                    </thead>
                    <tbody>
                      {data.items.map((x) => (
                        <tr key={x.model.slug}>
                          <td className="ar-num">{x.rank}</td>
                          <td>
                            <Model m={x.model} sub={x.model.open == null ? undefined : x.model.open ? "Open weights" : "Closed"} />
                          </td>
                          {!single && (
                            <td>
                              <strong className="ar-num">{x.score}</strong>
                            </td>
                          )}
                          {data.core.map((t) => {
                            const r = x.results[t.id];
                            return (
                              <td key={t.id}>
                                {r ? (
                                  <>
                                    <span className="ar-num">{score(r.score, t.unit)}</span>
                                    <div className="s-muted">{[single ? "" : `#${r.rank}`, setupText(r)].filter(Boolean).join(" · ")}</div>
                                  </>
                                ) : (
                                  <span className="s-muted">Not tested</span>
                                )}
                              </td>
                            );
                          })}
                          <td className="ar-num">{x.model.price ? money(x.model.price.output) : "—"}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
              <Pager base={base} params={search} page={data.page} pages={pages(data)} />
              <p className="s-muted">Price: US$ per million output tokens at OpenRouter.</p>
            </Browse>
          )}

          {costs && costs.points.length >= 5 && (
            <section className="s-res-section">
              <h2>Score and cost</h2>
              <CostChart data={costs} />
            </section>
          )}

          <section className="s-res-section">
            <h2>All tests</h2>
            <div className="s-itable-wrap">
              <table className="s-itable">
                <thead>
                  <tr>
                    <th>Test</th>
                    <th>Evidence</th>
                    <th>Models</th>
                    <th>Best result</th>
                  </tr>
                </thead>
                <tbody>
                  {data.tracks.map((t) => (
                    <tr key={t.id}>
                      <td>
                        <Link className="s-link" href={`/benchmarks/${t.benchmark}?track=${encodeURIComponent(t.id)}`}>
                          {t.name}
                        </Link>
                        <div className="s-muted">
                          {t.metric}, {t.source_name}
                        </div>
                      </td>
                      <td>
                        <Tier id={t.tier} />
                      </td>
                      <td className="ar-num">{t.models}</td>
                      <td>
                        {t.ranked && t.top[0]?.rank ? (
                          <>
                            <Link className="s-link" href={`/models/${t.top[0].model.slug}`}>
                              {t.top[0].model.name}
                            </Link>{" "}
                            <span className="ar-num">{score(t.top[0].score, t.unit)}</span>
                          </>
                        ) : (
                          <span className="s-muted">Not ranked</span>
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </section>
        </>
      )}
    </div>
  );
}
