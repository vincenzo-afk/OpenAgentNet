import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";
import { CopyButton } from "@/components/site/Effects";
import { ResourceGrid } from "@/components/catalogue/ResourceCard";
import { Flags } from "@/components/intel/Rows";
import { Spark } from "@/components/intel/Spark";
import { day, getPricesForHf, getResourceTrend, usd } from "@/lib/intel";
import { FollowButton, SaveButton } from "@/components/intel/Tracking";
import { Unavailable } from "@/components/catalogue/Unavailable";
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
  if (r === undefined) return { title: "Explore — OpenAgentNet", robots: { index: false } };
  if (!r) return { title: "Resource not found — OpenAgentNet" };
  const title = `${r.name}${r.publisher ? ` by ${r.publisher}` : ""} — OpenAgentNet`;
  return {
    title,
    description: r.summary || `${r.name}: ${r.resource_type.replace(/-/g, " ")} in the OpenAgentNet catalogue.`,
    alternates: { canonical: `/r/${r.slug}` },
    openGraph: { title, description: r.summary, type: "article", url: `${SITE_URL}/r/${r.slug}` },
    robots: r.maintenance_status === "archived" ? { index: true, follow: true } : undefined,
  };
}

function formatValue(v: unknown): string {
  if (typeof v === "boolean") return v ? "Yes" : "No";
  if (Array.isArray(v)) return v.map((x) => label(String(x))).join(", ");
  if (typeof v === "number") return v.toLocaleString();
  return label(String(v));
}

function OfficialLinks({ r }: { r: ResourceDetail }) {
  const links: [string, string | null][] = [
    ["Website", safe(r.website_url)],
    ["Source code", safe(r.repo_url)],
    ["Documentation", safe(r.docs_url)],
    ["API", safe(r.api_url)],
    ["Download", safe(r.download_url)],
    ...Object.entries(r.package || {}).map(
      ([reg, name]) => [`${reg} package`, REGISTRY_URL[reg]?.(name) ?? null] as [string, string | null],
    ),
  ];
  const shown = links.filter(([, url]) => url);
  if (!shown.length) return null;
  return (
    <div className="s-res-links">
      {shown.map(([text, url]) => (
        <a key={text} href={url!} target="_blank" rel="noopener noreferrer" className="s-btn s-btn-ghost">
          {text} ↗
        </a>
      ))}
    </div>
  );
}

export default async function ResourcePage({ params }: Props) {
  const { slug } = await params;
  const r = await getResource(slug);
  if (r === undefined) return <Unavailable />;
  if (!r) notFound();
  const cat = await getCategory(r.resource_type);
  const facetLabels = new Map((cat?.facets || []).map((f) => [f.key, f.unit ? `${f.label} (${f.unit})` : f.label]));
  const [trend, hosted] = await Promise.all([
    getResourceTrend(r.slug),
    r.source === "huggingface" && r.source_id ? getPricesForHf(r.source_id) : Promise.resolve(null),
  ]);
  const board = r.attributes?.leaderboard as Board | undefined;
  const derived = Array.isArray(r.attributes?.derived) ? (r.attributes.derived as string[]) : [];
  const specs = Object.entries(r.attributes).filter(([k, v]) => !["hf_id", "arxiv_ids", "base_model", "base_relation", "benchmarks", "leaderboard", "derived"].includes(k) && v !== null && v !== "" && !(Array.isArray(v) && !v.length));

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
        <Link href="/explore">Explore</Link> <span>/</span>{" "}
        <Link href={`/explore/${r.resource_type}`}>{cat?.name || r.resource_type}</Link>
      </nav>

      <header className="s-res-head">
        <div className="s-res-badges">
          {r.categories.map((c) => (
            <Link key={c} href={`/explore/${c}`}>
              {c.replace(/-/g, " ")}
            </Link>
          ))}
          {r.maintenance_status === "archived" && <span className="s-res-flag">archived</span>}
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
          <FollowButton kind="resource" value={r.slug} label="Follow releases" />
          {r.publisher && <FollowButton kind="publisher" value={r.publisher} label={`Follow ${r.publisher}`} />}
          {r.resource_type === "datasets" && <SaveButton kind="dataset" slug={r.slug} title={r.name} />}
        </p>
        {r.network_agent_id && (
          <p className="s-note">
            This is also a live agent on the OpenAgentNet network:{" "}
            <Link href={`/hub?agent=${r.network_agent_id}`}>try it in the hub →</Link>
          </p>
        )}
      </header>

      <div className="s-res-body">
        <div>
          {r.description && (
            <section className="s-res-section">
              <h2>About</h2>
              <p className="s-prose">{r.description}</p>
            </section>
          )}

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

          {board && (
            <section className="s-res-section">
              <h2>Independent benchmark scores</h2>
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
              <h2>Hosted prices</h2>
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
              <h2>Reported benchmark results</h2>
              <p className="s-muted">
                As the publisher states them in the model card. OpenAgentNet does not run evaluations; &ldquo;verified&rdquo; is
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
              <h2>Measured over time</h2>
              <p className="s-muted">Daily snapshots taken when OpenAgentNet refreshes this listing.</p>
              {Object.entries(trend.series).map(([metric, points]) => (
                <Spark key={metric} points={points} label={trend.metrics[metric] || metric} />
              ))}
            </section>
          )}

          {(r.releases?.length ?? 0) > 0 && (
            <section className="s-res-section">
              <h2>Releases</h2>
              <p className="s-muted">Published releases from the source repository. Flags come from the notes&apos; wording.</p>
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
              <h2>Technical details</h2>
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

        <aside className="s-res-side">
          <section className="s-res-card">
            <h2>License & pricing</h2>
            <dl className="s-specs is-compact">
              <div>
                <dt>License</dt>
                <dd>{r.license ? r.license : "Not identified"}</dd>
              </div>
              <div>
                <dt>Type</dt>
                <dd>{label(r.license_class)}</dd>
              </div>
              <div>
                <dt>Pricing</dt>
                <dd>{label(r.pricing)}</dd>
              </div>
              {r.version && (
                <div>
                  <dt>Version</dt>
                  <dd>{r.version}</dd>
                </div>
              )}
              {(r.versions?.length ?? 0) > 1 && (
                <div>
                  <dt>Earlier versions seen</dt>
                  <dd>
                    {r.versions
                      .filter((v) => v.version !== r.version)
                      .slice(0, 6)
                      .map((v) => `${v.version}${v.seen_at ? ` (${v.seen_at.slice(0, 10)})` : ""}`)
                      .join(", ")}
                  </dd>
                </div>
              )}
              <div>
                <dt>Maintenance</dt>
                <dd>{label(r.maintenance_status)}</dd>
              </div>
            </dl>
            {r.license_class === "open-weight" && (
              <p className="s-hint">Weights are public, but the license limits how they may be used. Read it before shipping.</p>
            )}
          </section>

          <section className="s-res-card">
            <h2>Verification</h2>
            <p className="s-hint">
              {r.verification.passed} of {r.verification.total} checks done. Being listed does not mean a resource is safe,
              endorsed or production-ready.{" "}
              <Link href={`/security/${r.slug}`}>Security report</Link>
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
            <p className="s-hint">{label(r.information_status)}</p>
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
                <li>{r.source === "editorial" ? "OpenAgentNet editors, from the publisher's pages" : r.source}</li>
              )}
            </ul>
            <p>
              <Link href={`/explore/submit?kind=correction&slug=${r.slug}`} className="s-link">
                Report a problem
              </Link>{" "}
              ·{" "}
              <Link href={`/explore/claim?slug=${r.slug}`} className="s-link">
                I publish this — claim it
              </Link>
            </p>
          </section>
        </aside>
      </div>

      {(r.works_with?.length ?? 0) > 0 && (
        <section className="s-res-section">
          <h2>Often used with</h2>
          <p className="s-muted">From curated collections that include {r.name}.</p>
          <ResourceGrid items={r.works_with} />
        </section>
      )}

      {r.alternatives.length > 0 && (
        <section className="s-res-section">
          <h2>Alternatives</h2>
          <p>
            <Link
              className="s-link"
              href={`/compare?slugs=${[r.slug, ...r.alternatives.slice(0, 3).map((a) => a.slug)].join(",")}`}
            >
              Compare with alternatives →
            </Link>
          </p>
          <ResourceGrid items={r.alternatives} />
        </section>
      )}
    </div>
  );
}
