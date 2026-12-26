import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";
import { CompareLink, NotEvaluated, Score, setupText, Source, Tier } from "@/components/arena/Bits";
import { Wheel } from "@/components/arena/Wheel";
import { Unavailable } from "@/components/catalogue/Unavailable";
import { getModel, money, score, type ModelPage, type Place } from "@/lib/arena";
import { SITE_URL } from "@/lib/catalogue";
import { day } from "@/lib/intel";

type Props = { params: Promise<{ slug: string }> };

export async function generateMetadata({ params }: Props): Promise<Metadata> {
  const m = await getModel((await params).slug);
  if (!m) return { title: "Not found — InterAgent Protocol" };
  return {
    title: `${m.name}: test results — InterAgent Protocol`,
    description: `How ${m.name}${m.maker ? ` by ${m.maker}` : ""} does in ${m.tracks} published tests, with the source of every number.`,
    alternates: { canonical: `/models/${m.slug}` },
    robots: m.paper ? { index: false, follow: true } : undefined, // a method from one paper: too little for a search result
  };
}

function Facts({ m }: { m: ModelPage }) {
  const rows: [string, React.ReactNode][] = [
    ["Maker", m.maker],
    ["Released", m.released && day(m.released)],
    ["Weights", m.open == null ? null : m.open ? "Open: you can download it" : "Closed: only through its maker or a host"],
    ["Licence", m.license],
    ["Size", m.params_b && `${m.params_b.toLocaleString("en-GB", { maximumSignificantDigits: 3 })} billion parameters`],
    ["Context", m.context && `${m.context.toLocaleString("en-GB")} tokens`],
    ["Memory", m.vram_gb && `About ${m.vram_gb} GB of graphics memory (estimated from its size)`],
    ["Works with", m.modalities?.join(", ")],
    ["Tools", m.tools && "Can call tools"],
    ["Hardware", m.hardware?.map((h) => h.replace(/-/g, " ")).join(", ")],
    ["Formats", m.formats?.join(", ")],
    [
      "Price",
      m.price && (
        <>
          {money(m.price.input)} in, {money(m.price.output)} out per million tokens{" "}
          <a className="s-link" href={m.price.url} target="_blank" rel="noopener noreferrer">
            OpenRouter
          </a>
        </>
      ),
    ],
    [
      "Paper",
      m.paper?.url ? (
        <a className="s-link" href={m.paper.url} target="_blank" rel="noopener noreferrer">
          {m.paper.title || "Open"}
        </a>
      ) : (
        m.paper?.title
      ),
    ],
  ];
  return (
    <dl className="ar-facts">
      {rows
        .filter(([k, v]) => v || (k !== "Paper" && !m.paper))
        .map(([k, v]) => (
          <div key={k}>
            <dt>{k}</dt>
            <dd>{v || <span className="s-muted">Unknown</span>}</dd>
          </div>
        ))}
    </dl>
  );
}

function PlaceList({ title, items, empty }: { title: string; items: Place[]; empty: string }) {
  return (
    <div>
      <h3>{title}</h3>
      {items.length ? (
        <ul className="ar-places">
          {items.map((p) => (
            <li key={p.track.id}>
              <Link className="s-link" href={`/benchmarks/${p.track.benchmark}?track=${encodeURIComponent(p.track.id)}`}>
                {p.track.name}
              </Link>
              <span className="s-muted">
                #{p.best.rank} of {p.of}
              </span>
            </li>
          ))}
        </ul>
      ) : (
        <p className="s-muted">{empty}</p>
      )}
    </div>
  );
}

export default async function ArenaModelPage({ params }: Props) {
  const m = await getModel((await params).slug);
  if (m === undefined) return <Unavailable />;
  if (!m) notFound();
  const pick = (ids: string[]) => ids.map((id) => m.standing.find((p) => p.track.id === id)).filter((p): p is Place => Boolean(p));
  const jsonLd = { "@context": "https://schema.org", "@type": "SoftwareApplication", applicationCategory: "AI model", name: m.name, url: `${SITE_URL}/models/${m.slug}`, ...(m.maker ? { creator: { "@type": "Organization", name: m.maker } } : {}) };
  return (
    <div className="s-page">
      <script type="application/ld+json" dangerouslySetInnerHTML={{ __html: JSON.stringify(jsonLd).replace(/</g, "\\u003c") }} />
      <nav className="s-crumbs" aria-label="Breadcrumb">
        <Link href="/arena">Arena</Link> / <Link href="/models">Models</Link> / <span>{m.name}</span>
      </nav>
      <section className="s-page-head">
        <span className="s-eyebrow">{m.maker || (m.paper ? "Method from a paper" : "Model")}</span>
        <h1 className="s-h1-sm">{m.name}</h1>
        <p className="s-lead">
          {m.results
            ? `${m.results.toLocaleString("en-GB")} published ${m.results === 1 ? "result" : "results"} in ${m.tracks} ${m.tracks === 1 ? "test" : "tests"}.`
            : "Only its speed was measured. Nobody we trust published how good its answers are."}
        </p>
        <div className="ar-actions">
          <CompareLink ids={[m.slug]} label="Compare with others" />
          {m.catalogue && (
            <Link className="s-btn s-btn-sm s-btn-ghost" href={`/r/${m.catalogue}`}>
              How to get it
            </Link>
          )}
          {m.hf && (
            <a className="s-btn s-btn-sm s-btn-ghost" href={`https://huggingface.co/${m.hf}`} target="_blank" rel="noopener noreferrer">
              Hugging Face
            </a>
          )}
        </div>
      </section>

      <Facts m={m} />

      {m.wheels && m.wheels.length > 0 && (
        <section className="s-res-section">
          <h2>At a glance</h2>
          <Wheel wheels={m.wheels} />
        </section>
      )}

      {(m.strengths.length > 0 || m.weaknesses.length > 0) && (
        <section className="s-res-section">
          <h2>Strong and weak</h2>
          <div className="ar-two">
            <PlaceList title="Among the best fifth" items={pick(m.strengths)} empty="In no test so far." />
            <PlaceList title="Among the last third" items={pick(m.weaknesses)} empty="In no test so far." />
          </div>
          <p className="s-muted">Compared with all models in the same test, older ones too. Only tests with at least ten models count, and never what makers claim.</p>
        </section>
      )}

      <section className="s-res-section">
        <h2>Results</h2>
        {m.standing.length === 0 ? (
          <NotEvaluated>No published result that we trust and may use.</NotEvaluated>
        ) : (
          <div className="s-itable-wrap">
            <table className="s-itable">
              <thead>
                <tr>
                  <th>Test</th>
                  <th>Score</th>
                  <th>Place</th>
                  <th>Evidence</th>
                  <th>Source</th>
                </tr>
              </thead>
              <tbody>
                {m.standing.map((p) => (
                  <tr key={p.track.id}>
                    <td>
                      <Link className="s-link" href={`/benchmarks/${p.track.benchmark}?track=${encodeURIComponent(p.track.id)}`}>
                        {p.track.name}
                      </Link>
                      <div className="s-muted">{[p.track.metric + (p.track.better === "low" ? ", lower is better" : ""), setupText(p.best)].filter(Boolean).join(" · ")}</div>
                      {p.others.length > 0 && (
                        <details className="ar-more">
                          <summary>
                            {p.others.length} more {p.others.length === 1 ? "run" : "runs"}
                          </summary>
                          <ul>
                            {p.others.map((r, i) => (
                              <li key={i}>
                                <span className="ar-num">{score(r.score, p.track.unit)}</span> <span className="s-muted">{[setupText(r) || r.name, r.date && day(r.date)].filter(Boolean).join(" · ")}</span>
                              </li>
                            ))}
                          </ul>
                        </details>
                      )}
                    </td>
                    <td>
                      <Score r={p.best} unit={p.track.unit} />
                    </td>
                    <td className="ar-num">{p.track.ranked && p.best.rank ? `${p.best.rank} of ${p.of}` : "—"}</td>
                    <td>
                      <Tier id={p.best.tier} />
                    </td>
                    <td>
                      <Source r={p.best} fallback={p.track.source_name} />
                      {p.best.date && <div className="s-muted">{day(p.best.date)}</div>}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        {m.missing.length > 0 && (
          <p className="ar-gaps">
            <strong>NOT EVALUATED</strong> in: {m.missing.join(", ")}.
          </p>
        )}
      </section>

      {m.speeds.length > 0 && (
        <section className="s-res-section">
          <h2>Speed</h2>
          <div className="s-itable-wrap">
            <table className="s-itable">
              <thead>
                <tr>
                  <th>Hardware</th>
                  <th>Speed</th>
                  <th>Settings</th>
                  <th>Source</th>
                </tr>
              </thead>
              <tbody>
                {m.speeds.map((s, i) => (
                  <tr key={i}>
                    <td>{s.hardware}</td>
                    <td className="ar-num">
                      {s.rate.toLocaleString("en-GB", { maximumFractionDigits: 1 })} {s.unit}
                    </td>
                    <td className="s-muted">
                      {Object.entries(s.setup)
                        .map(([k, v]) => `${k} ${v}`)
                        .join(" · ")}
                    </td>
                    <td>
                      <a className="s-link" href={s.url} target="_blank" rel="noopener noreferrer">
                        Open
                      </a>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      )}

      {m.history.length > 0 && (
        <section className="s-res-section">
          <h2>History</h2>
          <p className="s-muted">Numbers that a source replaced or took away.</p>
          <ul className="s-feed s-rows">
            {m.history.map((h, i) => (
              <li key={i}>
                <span>
                  {h.benchmark}: <span className="ar-num">{score(h.score, h.unit)}</span>
                </span>
                <span className="s-muted">until {day(h.gone_at)}</span>
              </li>
            ))}
          </ul>
        </section>
      )}
    </div>
  );
}
