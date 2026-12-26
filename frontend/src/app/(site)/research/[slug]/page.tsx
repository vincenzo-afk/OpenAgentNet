import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";
import { Unavailable } from "@/components/catalogue/Unavailable";
import { FollowButton, ReadingStatus, SaveButton } from "@/components/intel/Tracking";
import { day, getPaper } from "@/lib/intel";
import { PaperRow } from "@/components/intel/Rows";

type Props = { params: Promise<{ slug: string }> };

export async function generateMetadata({ params }: Props): Promise<Metadata> {
  const p = await getPaper((await params).slug);
  if (!p) return { title: "Paper — InterAgent Protocol", robots: { index: false } };
  return {
    title: `${p.title} — InterAgent Protocol Research`,
    description: p.abstract.slice(0, 200),
    alternates: { canonical: `/research/${p.slug}` },
  };
}

const safe = (u: string | null | undefined) => (u && /^https:\/\//.test(u) ? u : null);

export default async function PaperPage({ params }: Props) {
  const p = await getPaper((await params).slug);
  if (p === undefined) return <Unavailable />;
  if (!p) notFound();
  const facts: [string, React.ReactNode][] = [
    ["Submitted", day(p.published_at)],
    ["Latest version", day(p.source_updated_at)],
    ["Added to InterAgent Protocol", day(p.discovered_at)],
    ["Type", p.paper_type === "journal" ? "Journal / conference" : "Preprint"],
    ["Access", "Open access (arXiv)"],
    ["Venue", p.venue ? <Link key="v" href={`/research?venue=${encodeURIComponent(p.venue)}`}>{p.venue}</Link> : "Not stated"],
    ["arXiv", p.arxiv_id || "—"],
    ["DOI", p.doi || "—"],
    ["arXiv categories", p.source_categories.join(", ")],
    ["Citations", p.citation_count !== null ? `${p.citation_count.toLocaleString("en-GB")} (${p.citation_source}, checked ${day(p.last_checked_at)})` : "Not known yet"],
    ...(p.scholar && !p.scholar.not_found
      ? ([
          [
            "Semantic Scholar",
            <span key="s2">
              {p.scholar.citations?.toLocaleString("en-GB") ?? "?"} citations, {p.scholar.influential_citations?.toLocaleString("en-GB") ?? "?"} marked
              influential by Semantic Scholar
              {p.scholar.url && (
                <>
                  {" "}
                  (<a className="s-link" href={p.scholar.url} rel="noopener noreferrer" target="_blank">source</a>, checked {day(p.scholar.checked_at || null)})
                </>
              )}
            </span>,
          ],
        ] as [string, React.ReactNode][])
      : []),
  ];
  return (
    <div className="s-page">
      <nav className="s-crumbs">
        <Link href="/research">Research</Link> /
      </nav>
      <section className="s-page-head">
        <span className="s-eyebrow">{Object.values(p.topic_names).join(" · ") || "Paper"}</span>
        <h1 className="s-h1-sm">{p.title}</h1>
        <p className="s-lead">
          {p.authors.map((a, i) => (
            <span key={a}>
              {i > 0 && ", "}
              <Link href={`/research?author=${encodeURIComponent(a)}`} className="s-link">
                {a}
              </Link>
            </span>
          ))}
        </p>
        {p.affiliations.length > 0 && (
          <p className="s-muted">
            {p.affiliations.map((a, i) => (
              <span key={a}>
                {i > 0 && " · "}
                <Link href={`/research?institution=${encodeURIComponent(a)}`}>{a}</Link>
              </span>
            ))}
          </p>
        )}
        <div className="s-toolbar">
          {safe(p.url) && (
            <a className="s-btn" href={p.url} target="_blank" rel="noreferrer">
              Paper page
            </a>
          )}
          {safe(p.pdf_url) && (
            <a className="s-btn s-btn-ghost" href={p.pdf_url!} target="_blank" rel="noreferrer">
              PDF
            </a>
          )}
          <SaveButton kind="paper" slug={p.slug} title={p.title} />
          {p.authors[0] && <FollowButton kind="author" value={p.authors[0]} label={`Follow ${p.authors[0]}`} />}
        </div>
        <ReadingStatus slug={p.slug} />
      </section>

      <section className="s-res-section">
        <h2>Abstract</h2>
        <p className="s-muted">The authors&apos; abstract, unchanged. InterAgent Protocol does not generate paper summaries.</p>
        <p className="s-prose">{p.abstract}</p>
      </section>

      <section className="s-res-section">
        <h2>Details</h2>
        <dl className="s-facts">
          {facts.map(([k, v]) => (
            <div key={k}>
              <dt>{k}</dt>
              <dd>{v}</dd>
            </div>
          ))}
        </dl>
      </section>

      {(p.code_urls.length > 0 || p.resources.length > 0) && (
        <section className="s-res-section">
          <h2>Code, models and datasets</h2>
          <ul className="s-feed s-rows">
            {p.code_urls.map((u) => (
              <li key={u}>
                <a href={u} target="_blank" rel="noreferrer" className="s-link">
                  {u.replace("https://", "")}
                </a>{" "}
                <span className="s-muted">linked by the authors in the abstract or comments</span>
              </li>
            ))}
            {p.resources.map((r) => (
              <li key={r.slug}>
                <Link href={`/r/${r.slug}`} className="s-link">
                  {r.name}
                </Link>{" "}
                <span className="s-muted">
                  {r.resource_type.replace(/-/g, " ")} · {r.evidence}
                </span>
              </li>
            ))}
          </ul>
        </section>
      )}

      {p.by_same_authors.length > 0 && (
        <section className="s-res-section">
          <h2>More by these authors</h2>
          <ul className="s-feed">
            {p.by_same_authors.map((x) => (
              <PaperRow key={x.slug} p={x} />
            ))}
          </ul>
        </section>
      )}
      {(p.cited_by_tracked?.length || 0) > 0 && (
        <section className="s-res-section">
          <h2>Follow-up research</h2>
          <p className="s-muted">Papers tracked here whose reference list (from Semantic Scholar) includes this paper.</p>
          <ul className="s-feed">
            {p.cited_by_tracked!.map((x) => (
              <PaperRow key={x.slug} p={x} />
            ))}
          </ul>
        </section>
      )}
      {(p.references?.length || 0) > 0 && (
        <section className="s-res-section">
          <h2>References</h2>
          <p className="s-muted">
            {p.scholar?.reference_count && p.scholar.reference_count > p.references!.length
              ? `The first ${p.references!.length} of ${p.scholar.reference_count}, from Semantic Scholar.`
              : "From Semantic Scholar."}
          </p>
          <ul className="s-acct-list">
            {p.references!.map((r, i) => (
              <li key={i}>
                {r.slug ? (
                  <Link className="s-link" href={`/research/${r.slug}`}>{r.title}</Link>
                ) : r.arxiv_id ? (
                  <a className="s-link" href={`https://arxiv.org/abs/${r.arxiv_id}`} rel="noopener noreferrer" target="_blank">{r.title}</a>
                ) : r.doi ? (
                  <a className="s-link" href={`https://doi.org/${r.doi}`} rel="noopener noreferrer" target="_blank">{r.title}</a>
                ) : (
                  r.title
                )}
                {r.year ? ` (${r.year})` : ""}
              </li>
            ))}
          </ul>
        </section>
      )}
      {p.later_on_same_topics.length > 0 && (
        <section className="s-res-section">
          <h2>Later papers on the same topics</h2>
          <p className="s-muted">Published afterwards and sharing a topic. Not necessarily citing this paper.</p>
          <ul className="s-feed">
            {p.later_on_same_topics.map((x) => (
              <PaperRow key={x.slug} p={x} />
            ))}
          </ul>
        </section>
      )}
      <p className="s-muted">Metadata: arXiv API (CC0). Citations: OpenAlex (CC0){p.scholar && !p.scholar.not_found ? "; references and influential citations: Semantic Scholar" : ""}.</p>
    </div>
  );
}
