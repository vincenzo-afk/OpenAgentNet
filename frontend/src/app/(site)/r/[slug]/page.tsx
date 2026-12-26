import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";
import { CopyButton } from "@/components/site/Effects";
import { ResourceGrid } from "@/components/catalogue/ResourceCard";
import { Flags } from "@/components/intel/Rows";
import { Spark } from "@/components/intel/Spark";
import { findModel } from "@/lib/arena";
import { day, getPricesForHf, getResourceTrend, usd } from "@/lib/intel";
import { FollowButton, SaveButton } from "@/components/intel/Tracking";
import { Unavailable } from "@/components/catalogue/Unavailable";
import { plainValue, topicName } from "@/lib/plain";
import { getCategory, getResource, label, publisherSlug, SITE_URL, type ResourceDetail } from "@/lib/catalogue";

type Props = { params: Promise<{ slug: string }> };

const REGISTRY_URL: Record<string, (name: string) => string> = {
  npm: (n) => `https://www.npmjs.com/package/${n}`,
  pypi: (n) => `https://pypi.org/project/${n}/`,
};

const RELATION_TEXT: Record<string, [string, string]> = {
  // relation: [as seen from the source, as seen from the target]
  built_on: ["Built on", "Used by"],
  runs_model: ["Runs", "Runs on"],
  integrates_with: ["Integrates with", "Integrated by"],
  uses_model: ["Uses model", "Used by"],
  hosted_by: ["Hosted by", "Hosts"],
  evaluated_by: ["Evaluated by", "Evaluates"],
};

const safe = (url: string | null | undefined) => (url && /^https?:\/\//i.test(url) ? url : null);

type Board = { average: number | null; scores: Record<string, number>; precision?: string; submitted?: string; url: string };
type Bench = { dataset: string; dataset_id: string | null; split: string | null; task: string | null; metric: string; value: number; verified: boolean };

export async function generateMetadata({ params }: Props): Promise<Metadata> {
  const { slug } = await params;
  const r = await getResource(slug);
  if (r === undefined) return { title: "Explore — InterAgent Protocol", robots: { index: false } };
  if (!r) return { title: "Resource not found — InterAgent Protocol" };
  const title = `${r.name}${r.publisher ? ` by ${r.publisher}` : ""} — InterAgent Protocol`;
  return {
    title,
    description: r.summary || `${r.name}: ${r.resource_type.replace(/-/g, " ")} in the InterAgent Protocol catalogue.`,
    alternates: { canonical: `/r/${r.slug}` },
    openGraph: { title, description: r.summary, type: "article", url: `${SITE_URL}/r/${r.slug}` },
    robots: r.maintenance_status === "archived" ? { index: true, follow: true } : undefined,
  };
}

function formatValue(v: unknown): string {
  if (typeof v === "boolean") return v ? "Yes" : "No";
  if (Array.isArray(v)) return v.map((x) => label(String(x))).join(", ");
  if (typeof v === "number") return v.toLocaleString("en-GB");
  return label(String(v));
}

/** The one obvious thing to do first, then the other official pages. */
function OfficialLinks({ r }: { r: ResourceDetail }) {
  const code = safe(r.repo_url);
  const links: [string, string | null][] = [
    ["Open the official website", safe(r.website_url)],
    ["Download", safe(r.download_url)],
    [/^https?:\/\/(www\.)?github\.com\//.test(code ?? "") ? "Code on GitHub" : "Source code", code],
    ["Instructions", safe(r.docs_url)],
    ["For developers (API)", safe(r.api_url)],
    ...Object.entries(r.package || {}).map(
      ([reg, name]) => [`${reg} package`, REGISTRY_URL[reg]?.(name) ?? null] as [string, string | null],
    ),
    ["Where we found it", r.sources.map((x) => safe(x.source_url)).find(Boolean) ?? null],
  ];
  const shown = links.filter(([, url], i) => url && links.findIndex(([, u]) => u === url) === i);
  if (!shown.length) return null;
  const [[first, main], ...others] = shown;
  return (
    <div className="s-res-links">
      <a href={main!} target="_blank" rel="noopener noreferrer" className="s-btn">
        {first} ↗
      </a>
      {others.map(([text, url]) => (
        <a key={text} href={url!} target="_blank" rel="noopener noreferrer" className="s-btn s-btn-ghost">
          {text} ↗
        </a>
      ))}
    </div>
  );
}

const PRICE: Record<string, string> = {
  free: "Free to use.",
  freemium: "Free to start. Some features cost money.",
  paid: "You have to pay to use it.",
  "usage-based": "You pay for what you use.",
};
const REUSE: Record<string, string> = {
  "open-source": "Yes. It is open source: you may use, change and share it under its licence.",
  "open-weight": "Partly. You can download it, but its licence sets limits. Read it first.",
  "source-available": "With limits. The code is public, but the licence restricts its use.",
  proprietary: "No. It belongs to a company, and their terms apply.",
};
const UPKEEP: Record<string, string> = {
  active: "Yes, it is updated regularly.",
  maintained: "Yes, it is still looked after.",
  unmaintained: "It does not look like it.",
  archived: "No. Its maker has closed the project.",
};

export default async function ResourcePage({ params }: Props) {
  const { slug } = await params;
  const r = await getResource(slug);
  if (r === undefined) return <Unavailable />;
  if (!r) notFound();
  const cat = await getCategory(r.resource_type);
  const facetLabels = new Map((cat?.facets || []).map((f) => [f.key, f.unit ? `${f.label} (${f.unit})` : f.label]));
  const [trend, hosted, tested] = await Promise.all([
    getResourceTrend(r.slug),
    r.source === "huggingface" && r.source_id ? getPricesForHf(r.source_id) : Promise.resolve(null),
    r.resource_type === "models" && typeof r.attributes?.hf_id === "string" ? findModel(r.attributes.hf_id) : Promise.resolve(null),
  ]);
  const board = r.attributes?.leaderboard as Board | undefined;
  const derived = Array.isArray(r.attributes?.derived) ? (r.attributes.derived as string[]) : [];
  const specs = Object.entries(r.attributes).filter(([k, v]) => !["hf_id", "arxiv_ids", "base_model", "base_relation", "benchmarks", "leaderboard", "derived"].includes(k) && v !== null && v !== "" && !(Array.isArray(v) && !v.length));

  // Everything a visitor can do without is drawn, but folded away.
  const benchmarks = Array.isArray(r.attributes?.benchmarks) && r.attributes.benchmarks.length > 0;
  const lineage = Array.isArray(r.attributes?.arxiv_ids) || typeof r.attributes?.base_model === "string";
  const measured = Boolean(trend && Object.values(trend.series).some((x) => x.length > 1));
  const deep = Boolean(r.install || board || tested?.slug || hosted?.models.length || benchmarks || measured || lineage || specs.length || r.relations.length);

  const jsonLd = {
    "@context": "https://schema.org",
    "@type": r.resource_type === "models" || r.resource_type === "datasets" ? "CreativeWork" : "SoftwareApplication",
    name: r.name,
    description: r.summary,
    url: `${SITE_URL}/r/${r.slug}`,
    ...(r.publisher ? { publisher: { "@type": "Organization", name: r.publisher } } : {}),
    ...(r.license ? { license: r.license } : {}),
    ...(r.version ? { softwareVersion: r.version } : {}),
    ...(safe(r.repo_url) ? { codeRepository: r.repo_url } : {}),
    ...(r.resource_type !== "models" ? { applicationCategory: cat?.name } : {}),
  };

  return (
    <div className="s-page s-resource">
      <script type="application/ld+json" dangerouslySetInnerHTML={{ __html: JSON.stringify(jsonLd).replace(/</g, "\\u003c") }} />
      <nav className="s-crumbs" aria-label="Breadcrumb">
        <Link href="/explore">Find AI</Link> <span>/</span>{" "}
        <Link href={`/explore/${r.resource_type}`}>{topicName(r.resource_type)}</Link>
      </nav>

      <header className="s-res-head">
        <div className="s-res-badges">
          {r.categories.map((c) => (
            <Link key={c} href={`/explore/${c}`}>
              {topicName(c)}
            </Link>
          ))}
          {r.maintenance_status === "archived" && <span className="s-res-flag">No longer updated</span>}
        </div>
        <h1>{r.name}</h1>
        {r.publisher && (
          <p className="s-res-pub">
            by{" "}
            {publisherSlug(r.publisher) ? (
              <Link href={`/publishers/${publisherSlug(r.publisher)}`} className="s-link">
                {r.publisher}
              </Link>
            ) : (
              r.publisher
            )}
          </p>
        )}
        <p className="s-lead">{r.summary}</p>
        <OfficialLinks r={r} />
        <p className="s-toolbar">
          <FollowButton kind="resource" value={r.slug} label="Tell me about updates" />
          {r.publisher && <FollowButton kind="publisher" value={r.publisher} label={`Follow ${r.publisher}`} />}
          <SaveButton kind="resource" slug={r.slug} title={r.name} category={r.resource_type} />
        </p>
        {r.network_agent_id && (
          <p className="s-note">
            You can try this one here:{" "}
            <Link href={`/hub?agent=${r.network_agent_id}`}>send it a task →</Link>
          </p>
        )}
      </header>

      <div className="s-res-body">
        <div>
          {r.description && (
            <section className="s-res-section">
              <h2>What it is</h2>
              <p className="s-prose">{r.description}</p>
            </section>
          )}

          {(r.releases?.length ?? 0) > 0 && (
            <section className="s-res-section">
              <h2>Latest versions</h2>
              <p className="s-muted">Open one to read what changed.</p>
              <ul className="s-feed s-rows">
                {r.releases.map((rel, i) => (
                  <li key={rel.id}>
                    <Link href={`/releases/${rel.id}`} className="s-mono s-item-tag">
                      {rel.tag}
                    </Link>
                    <span className="s-muted">
                      {rel.published_at ? day(rel.published_at) : "Undated"}
                      {rel.kind === "prerelease" && " · pre-release"}
                    </span>
                    <Flags flags={rel.flags} />
                    {i > 0 && (
                      <Link className="s-link s-muted" href={`/releases/compare?a=${r.releases[i].id}&b=${r.releases[0].id}`}>
                        Changes since →
                      </Link>
                    )}
                  </li>
                ))}
              </ul>
            </section>
          )}

          {deep && (
            <details className="s-under">
              <summary>
                <span>
                  <b>Technical details</b>
                  <small>How to install it, what it needs, test results and what it connects to.</small>
                </span>
              </summary>
              <div className="s-under-body">
          {r.install && (
            <section className="s-res-section">
              <h2>Install</h2>
              <div className="s-code">
                <CopyButton value={r.install} />
                <pre>{r.install}</pre>
              </div>
              <p className="s-hint">From the publisher&apos;s instructions. Check the official documentation before running it.</p>
            </section>
          )}

          {tested?.slug && (
            <section className="s-res-section">
              <h2>In the Arena</h2>
              <p>
                <Link className="s-link" href={`/models/${tested.slug}`}>See every published test result</Link> of this model, or{" "}
                <Link className="s-link" href={`/compare/models?ids=${encodeURIComponent(tested.slug)}`}>compare it with others</Link>.
              </p>
            </section>
          )}

          {board && (
            <section className="s-res-section">
              <h2>Independent test scores</h2>
              <p className="s-muted">
                Measured by Hugging Face for the{" "}
                <a className="s-link" href={board.url} rel="noopener noreferrer" target="_blank">Open LLM Leaderboard v2</a>, which
                stopped taking submissions; results as archived in March 2025
                {board.submitted ? `, evaluated ${board.submitted}` : ""}{board.precision ? ` at ${board.precision}` : ""}. Scores are
                normalised 0–100.
              </p>
              <div className="s-itable-wrap">
                <table className="s-itable">
                  <thead>
                    <tr>
                      {board.average !== null && <th>Average</th>}
                      {Object.keys(board.scores).map((k) => (
                        <th key={k}>{k}</th>
                      ))}
                    </tr>
                  </thead>
                  <tbody>
                    <tr>
                      {board.average !== null && <td>{board.average}</td>}
                      {Object.values(board.scores).map((v, i) => (
                        <td key={i}>{v}</td>
                      ))}
                    </tr>
                  </tbody>
                </table>
              </div>
            </section>
          )}

          {hosted && hosted.models.length > 0 && (
            <section className="s-res-section">
              <h2>Price when used online</h2>
              <p className="s-muted">OpenRouter list prices per million tokens for endpoints serving these weights.</p>
              <ul className="s-acct-list">
                {hosted.models.map((m) => {
                  const last = m.history[m.history.length - 1];
                  return (
                    <li key={m.model_id}>
                      <Link className="s-link" href={`/pricing/${m.model_id}`}>{last.name}</Link>:{" "}
                      {last.available
                        ? `${usd(last.prompt_usd_per_mtok)} in / ${usd(last.completion_usd_per_mtok)} out`
                        : "no longer listed"}
                      {m.history.length > 1 ? ` · ${m.history.length - 1} recorded change${m.history.length > 2 ? "s" : ""}` : ""}
                    </li>
                  );
                })}
              </ul>
            </section>
          )}

          {Array.isArray(r.attributes?.benchmarks) && r.attributes.benchmarks.length > 0 && (
            <section className="s-res-section">
              <h2>Test results from the maker</h2>
              <p className="s-muted">
                As the publisher states them in the model card. InterAgent Protocol does not run evaluations; &ldquo;verified&rdquo; is
                Hugging Face&apos;s own flag.
              </p>
              <div className="s-itable-wrap">
                <table className="s-itable">
                  <thead>
                    <tr>
                      <th>Dataset</th>
                      <th>Task</th>
                      <th>Metric</th>
                      <th>Value</th>
                      <th>Verified</th>
                    </tr>
                  </thead>
                  <tbody>
                    {(r.attributes.benchmarks as Bench[]).map((b, i) => (
                      <tr key={i}>
                        <td>
                          {b.dataset_id ? (
                            <a className="s-link" href={`https://huggingface.co/datasets/${b.dataset_id}`} rel="noopener noreferrer" target="_blank">
                              {b.dataset}
                            </a>
                          ) : (
                            b.dataset
                          )}
                          {b.split ? ` (${b.split})` : ""}
                        </td>
                        <td>{b.task || "—"}</td>
                        <td>{b.metric}</td>
                        <td>{b.value}</td>
                        <td>{b.verified ? "Yes" : "No"}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </section>
          )}

          {trend && Object.values(trend.series).some((s) => s.length > 1) && (
            <section className="s-res-section">
              <h2>Popularity over time</h2>
              <p className="s-muted">Counted each time we refresh this page.</p>
              {Object.entries(trend.series).map(([metric, points]) => (
                <Spark key={metric} points={points} label={trend.metrics[metric] || metric} />
              ))}
            </section>
          )}

          {(Array.isArray(r.attributes?.arxiv_ids) || typeof r.attributes?.base_model === "string") && (
            <section className="s-res-section">
              <h2>Papers and lineage</h2>
              <ul className="s-feed s-rows">
                {(Array.isArray(r.attributes.arxiv_ids) ? (r.attributes.arxiv_ids as string[]) : []).map((id) => (
                  <li key={id}>
                    <span>
                      Cites arXiv{" "}
                      <a className="s-link" href={`https://arxiv.org/abs/${encodeURIComponent(id)}`} target="_blank" rel="noreferrer">
                        {id}
                      </a>
                    </span>
                    <Link className="s-link s-muted" href={`/research/arxiv-${id}`}>
                      Details here if tracked →
                    </Link>
                  </li>
                ))}
                {typeof r.attributes.base_model === "string" && (
                  <li>
                    <span>
                      {String(r.attributes.base_relation || "derived").replace(/^./, (c) => c.toUpperCase())} from{" "}
                      <Link className="s-link" href={`/model-history?base=${encodeURIComponent(r.attributes.base_model)}`}>{r.attributes.base_model}</Link>
                    </span>
                    <span className="s-muted">Stated on the source card</span>
                  </li>
                )}
              </ul>
            </section>
          )}

          {specs.length > 0 && (
            <section className="s-res-section">
              <h2>Specifications</h2>
              <dl className="s-specs">
                {specs.map(([k, v]) => (
                  <div key={k}>
                    <dt>
                      {facetLabels.get(k) || k.replace(/_/g, " ")}
                      {derived.includes(k) && "*"}
                    </dt>
                    <dd>{formatValue(v)}</dd>
                  </div>
                ))}
              </dl>
              {derived.length > 0 && (
                <p className="s-note">
                  * Worked out by us from the listing&apos;s name, description, size or registry, not stated by the source as data. It can be
                  wrong; check the official page.
                </p>
              )}
            </section>
          )}

          {r.relations.length > 0 && (
            <section className="s-res-section">
              <h2>Connections</h2>
              <p className="s-muted">
                <Link className="s-link" href={`/graph/${r.slug}`}>See the wider ecosystem graph</Link>
              </p>
              <ul className="s-rel">
                {r.relations.map((rel, i) => {
                  const [outText, inText] = RELATION_TEXT[rel.relation] || [rel.relation, rel.relation];
                  return (
                    <li key={i}>
                      <span>{rel.direction === "out" ? outText : inText}</span>
                      <Link href={`/r/${rel.resource.slug}`}>{rel.resource.name}</Link>
                      {safe(rel.evidence_url) && (
                        <a href={rel.evidence_url!} target="_blank" rel="noopener noreferrer" className="s-rel-ev">
                          evidence ↗
                        </a>
                      )}
                    </li>
                  );
                })}
              </ul>
            </section>
          )}
              </div>
            </details>
          )}
        </div>

        <aside className="s-res-side">
          <section className="s-res-card">
            <h2>Good to know</h2>
            <dl className="s-know">
              <div>
                <dt>What does it cost?</dt>
                <dd>{PRICE[r.pricing] ?? "The maker does not say. Check the official page."}</dd>
              </div>
              <div>
                <dt>May I reuse it?</dt>
                <dd>
                  {REUSE[r.license_class] ?? "We could not tell. Check the licence on the official page."}
                  {r.license && <small>Licence: {r.license}</small>}
                </dd>
              </div>
              <div>
                <dt>Is it kept up to date?</dt>
                <dd>
                  {UPKEEP[r.maintenance_status] ?? "We do not know."}
                  {r.version && <small>Latest version we saw: {r.version}</small>}
                </dd>
              </div>
            </dl>
            {(r.versions?.length ?? 0) > 1 && (
              <details className="s-more-filters">
                <summary>Earlier versions</summary>
                <p className="s-hint">
                  {r.versions
                    .filter((v) => v.version !== r.version)
                    .slice(0, 6)
                    .map((v) => `${v.version}${v.seen_at ? ` (${v.seen_at.slice(0, 10)})` : ""}`)
                    .join(", ")}
                </p>
              </details>
            )}
          </section>

          <section className="s-res-card">
            <h2>What we checked</h2>
            <p className="s-hint">
              {r.verification.passed} of {r.verification.total} checks done. Being listed here does not mean it is safe or that we recommend
              it. <Link href={`/security/${r.slug}`}>See the safety checks</Link>
            </p>
            <ul className="s-checks">
              {r.verification.checks.map((c) => (
                <li key={c.key} className={c.passed ? "is-ok" : ""}>
                  <span aria-hidden>{c.passed ? "✓" : "·"}</span>
                  {c.label}
                  <span className="sr-only">{c.passed ? ": done" : ": not checked"}</span>
                </li>
              ))}
            </ul>
          </section>

          <section className="s-res-card">
            <h2>Where this comes from</h2>
            <p className="s-hint">Details from: {(plainValue("information_status", r.information_status) ?? label(r.information_status)).toLowerCase()}</p>
            <ul className="s-sources">
              {r.sources.length ? (
                r.sources.map((s) => (
                  <li key={`${s.source}-${s.source_id}`}>
                    {safe(s.source_url) ? (
                      <a href={s.source_url!} target="_blank" rel="noopener noreferrer">
                        {s.source} ↗
                      </a>
                    ) : (
                      s.source
                    )}
                    {s.fetched_at && <small> · checked {new Date(s.fetched_at).toLocaleDateString("en")}</small>}
                  </li>
                ))
              ) : (
                <li>{r.source === "editorial" ? "InterAgent Protocol editors, from the publisher's pages" : r.source}</li>
              )}
            </ul>
            <p>
              <Link href={`/explore/submit?kind=correction&slug=${r.slug}`} className="s-link">
                Report a problem
              </Link>{" "}
              ·{" "}
              <Link href={`/explore/claim?slug=${r.slug}`} className="s-link">
                I made this
              </Link>
            </p>
          </section>
        </aside>
      </div>

      {(r.works_with?.length ?? 0) > 0 && (
        <section className="s-res-section">
          <h2>Often used with</h2>
          <p className="s-muted">People often pick these together with {r.name}.</p>
          <ResourceGrid items={r.works_with} />
        </section>
      )}

      {r.alternatives.length > 0 && (
        <section className="s-res-section">
          <h2>Similar things</h2>
          <p>
            <Link
              className="s-link"
              href={`/compare?slugs=${[r.slug, ...r.alternatives.slice(0, 3).map((a) => a.slug)].join(",")}`}
            >
              Compare them side by side →
            </Link>
          </p>
          <ResourceGrid items={r.alternatives} />
        </section>
      )}
    </div>
  );
}
