import type { Metadata } from "next";
import Link from "next/link";
import { ArenaTabs, Profile, Score, setupText, Tier } from "@/components/arena/Bits";
import { Mark } from "@/components/arena/Mark";
import { Wheel } from "@/components/arena/Wheel";
import { Unavailable } from "@/components/catalogue/Unavailable";
import { compareHref, compareModels, getModels, money } from "@/lib/arena";
import { day, first, type Search } from "@/lib/intel";

export const metadata: Metadata = {
  title: "Compare AI models — InterAgent Protocol",
  description: "Put up to six AI models side by side: the same tests, the same source, with price, size and margin of error.",
  alternates: { canonical: "/compare/models" },
};
const MAX = 6;
const plainWord = (s: string) => s.replace(/-/g, " ");

export default async function CompareModelsPage({ searchParams }: { searchParams: Promise<Search> }) {
  const params = await searchParams;
  const ids = [...new Set(first(params.ids).split(",").filter(Boolean))].slice(0, MAX);
  const add = first(params.add).trim().slice(0, 100);
  const all = Boolean(first(params.all));
  const [data, found] = await Promise.all([
    ids.length ? compareModels(ids) : null,
    ids.length < MAX ? getModels(add ? { q: add } : { sort: "results" }, { per_page: 12 }) : null,
  ]);
  if (data === undefined || found === undefined) return <Unavailable />;
  const models = data?.models || [];
  const have = models.map((m) => m.slug);
  const rows = (data?.rows || []).filter((r) => all || models.length < 2 || r.shared > 1);
  const hidden = (data?.rows.length || 0) - rows.length;
  const facts: [string, (m: (typeof models)[number]) => React.ReactNode][] = [
    ["Maker", (m) => m.maker],
    ["Released", (m) => m.released && day(m.released)],
    ["Weights", (m) => (m.open == null ? null : m.open ? "Open" : "Closed")],
    ["Licence", (m) => m.license],
    ["Size", (m) => m.params_b && `${m.params_b.toLocaleString("en-GB", { maximumSignificantDigits: 3 })} billion`],
    ["Context", (m) => m.context && `${m.context.toLocaleString("en-GB")} tokens`],
    ["Memory", (m) => m.vram_gb && `About ${m.vram_gb} GB`],
    ["Works with", (m) => m.modalities?.join(", ")],
    ["Tools", (m) => m.tools && "Can call tools"],
    ["Hardware", (m) => m.hardware?.map(plainWord).join(", ")],
    ["Formats", (m) => m.formats?.join(", ")],
    ["Price in", (m) => m.price && money(m.price.input)],
    ["Price out", (m) => m.price && money(m.price.output)],
    ["Clear leads", (m) => (models.length > 1 ? `${m.leads} of ${data?.shared}` : null)],
  ];
  return (
    <div className="s-page">
      <section className="s-page-head">
        <span className="s-eyebrow">Compare</span>
        <h1>Which model fits you?</h1>
        <p className="s-lead">Up to six, side by side. Each row is one test by one source, so its numbers can be compared.</p>
      </section>
      <ArenaTabs here="/compare/models" />

      {ids.length < MAX && (
        <section className="s-res-section">
          <h2>{models.length ? "Add another" : "Choose the first"}</h2>
          <form action="/compare/models" className="s-inline-form s-intel-search" role="search">
            {have.length > 0 && <input type="hidden" name="ids" value={have.join(",")} />}
            <input name="add" defaultValue={add} placeholder="e.g. claude, gpt, llama" aria-label="Find a model to add" />
            <button className="s-btn s-btn-sm">Search</button>
          </form>
          <ul className="ar-picks">
            {(found?.items || [])
              .filter((m) => !have.includes(m.slug))
              .slice(0, 10)
              .map((m) => (
                <li key={m.slug}>
                  <Link href={compareHref([...have, m.slug])} rel="nofollow" scroll={false}>
                    <span aria-hidden>+</span> {m.name}
                    <small className="s-muted">{m.maker}</small>
                  </Link>
                </li>
              ))}
          </ul>
          {add && !found?.items.length && <p className="s-empty">No tested model has this name.</p>}
        </section>
      )}

      {data && models.length > 0 && (
        <>
          <div className="s-compare-wrap">
            <table className="s-compare">
              <thead>
                <tr>
                  <th scope="col">
                    <span className="sr-only">Fact</span>
                  </th>
                  {models.map((m, i) => (
                    <th key={m.slug} scope="col">
                      <Mark i={i} /> <Link href={`/models/${m.slug}`}>{m.name}</Link>
                      <Link className="ar-drop" href={compareHref(have.filter((x) => x !== m.slug))} rel="nofollow" scroll={false} aria-label={`Remove ${m.name}`}>
                        Remove
                      </Link>
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {facts.map(([label, of]) => (
                  <tr key={label}>
                    <th scope="row">{label}</th>
                    {models.map((m) => (
                      <td key={m.slug}>{of(m) || <span className="s-muted">Unknown</span>}</td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {models.length > 1 && <p className="s-muted">Clear leads: tests that more than one of them took and where the best is ahead by more than the margin of error. Prices are per million tokens at OpenRouter.</p>}

          {data.wheels && data.wheels.length > 0 ? (
            <section className="s-res-section">
              <h2>At a glance</h2>
              <Wheel key={have.join()} wheels={data.wheels} />
            </section>
          ) : (
            data.profile.length > 0 && (
              <section className="s-res-section">
                <h2>At a glance</h2>
                <Profile rows={data.profile} models={models} />
              </section>
            )
          )}

          <section className="s-res-section">
            <h2>Test by test</h2>
            {rows.length === 0 && <p className="s-empty">No source tested these models in the same way, so nothing can be compared fairly.</p>}
            {rows.length > 0 && (
              <div className="s-compare-wrap">
                <table className="s-compare ar-versus">
                  <thead>
                    <tr>
                      <th scope="col">Test</th>
                      {models.map((m, i) => (
                        <th key={m.slug} scope="col">
                          <Mark i={i} /> {m.name}
                        </th>
                      ))}
                    </tr>
                  </thead>
                  <tbody>
                    {rows.map((r) => (
                      <tr key={r.track.id}>
                        <th scope="row">
                          <Link href={`/benchmarks/${r.track.benchmark}?track=${encodeURIComponent(r.track.id)}`}>{r.track.name}</Link>
                          <small className="s-muted">
                            {r.track.metric}
                            {r.track.better === "low" ? ", lower is better" : ""} · {r.track.source_name}
                          </small>
                          <Tier id={r.track.tier} />
                        </th>
                        {models.map((m) => {
                          const x = r.results[m.slug];
                          const lead = r.leader === m.slug;
                          return (
                            <td key={m.slug} className={lead && !r.close ? "ar-lead" : undefined}>
                              {x ? (
                                <>
                                  <Score r={x} unit={r.track.unit} />
                                  {lead && <small>{r.close ? "Ahead, within the margin" : "Best"}</small>}
                                  <small className="s-muted">{setupText(x)}</small>
                                </>
                              ) : (
                                <span className="s-muted">Not tested</span>
                              )}
                            </td>
                          );
                        })}
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
            {models.length > 1 && (hidden > 0 || all) && (
              <p>
                <Link className="s-link" href={compareHref(have) + (all ? "" : "&all=1")} rel="nofollow" scroll={false}>
                  {all ? "Only tests they share" : `Show ${hidden} more tests that only one of them took`}
                </Link>
              </p>
            )}
          </section>

          {data.speeds.length > 0 && (
            <section className="s-res-section">
              <h2>Speed</h2>
              <div className="s-compare-wrap">
                <table className="s-compare">
                  <thead>
                    <tr>
                      <th scope="col">Hardware</th>
                      {models.map((m) => (
                        <th key={m.slug} scope="col">
                          {m.name}
                        </th>
                      ))}
                    </tr>
                  </thead>
                  <tbody>
                    {data.speeds.map((s) => (
                      <tr key={s.setup}>
                        <th scope="row">{s.setup}</th>
                        {models.map((m) => (
                          <td key={m.slug} className="ar-num">
                            {s.results[m.slug] ? `${s.results[m.slug].rate.toLocaleString("en-GB", { maximumFractionDigits: 1 })} ${s.results[m.slug].unit}` : <span className="s-muted">Not tested</span>}
                          </td>
                        ))}
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </section>
          )}
        </>
      )}
    </div>
  );
}
