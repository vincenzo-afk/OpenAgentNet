import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";
import { Unavailable } from "@/components/catalogue/Unavailable";
import { HelpfulVote, PromptFiller, ReportPrompt } from "@/components/intel/PromptTools";
import { SaveButton } from "@/components/intel/Tracking";
import { day, getPrompt } from "@/lib/intel";

type Props = { params: Promise<{ slug: string }> };

export async function generateMetadata({ params }: Props): Promise<Metadata> {
  const p = await getPrompt((await params).slug);
  if (!p) return { title: "Prompt — InterAgent Protocol", robots: { index: false } };
  return { title: `${p.title} — prompt — InterAgent Protocol`, description: p.description, alternates: { canonical: `/prompts/${p.slug}` } };
}

export default async function PromptPage({ params }: Props) {
  const p = await getPrompt((await params).slug);
  if (p === undefined) return <Unavailable />;
  if (!p) notFound();
  const facts: [string, string][] = [
    ["Category", p.category_name],
    ["Complexity", p.complexity],
    ["Output", p.output_format || "Not stated"],
    ["Language", p.language],
    ["Author", p.author],
    ["Licence", p.license],
    ["Written for", p.stated_models.length ? `${p.stated_models.join(", ")} (author's statement, not tested)` : "Any model (not tested)"],
    ["Created", day(p.created_at)],
    ["Updated", `${day(p.updated_at)} (version ${p.version})`],
  ];
  return (
    <div className="s-page">
      <nav className="s-crumbs">
        <Link href="/prompts">Prompts</Link> / <Link href={`/prompts?category=${p.category}`}>{p.category_name}</Link> /
      </nav>
      <section className="s-page-head">
        <span className="s-eyebrow">Prompt</span>
        <h1>{p.title}</h1>
        <p className="s-lead">{p.description}</p>
        <div className="s-toolbar">
          <SaveButton kind="prompt" slug={p.slug} title={p.title} />
          <HelpfulVote slug={p.slug} count={p.helpful} />
          <Link className="s-btn s-btn-sm s-btn-ghost" href={`/prompts/submit?fork=${p.slug}`}>
            Fork and modify
          </Link>
        </div>
        {p.forked_from && (
          <p className="s-muted">
            Forked from <Link href={`/prompts/${p.forked_from}`}>{p.forked_from}</Link>
          </p>
        )}
      </section>
      <section className="s-res-section">
        <h2>Prompt</h2>
        <p className="s-muted">Fill in the variables to preview the result. Everything stays in your browser.</p>
        <PromptFiller content={p.content} variables={p.variables} />
      </section>
      {(p.usage || p.limitations) && (
        <section className="s-res-section">
          <h2>How to use it</h2>
          {p.usage && <p>{p.usage}</p>}
          {p.limitations && (
            <p>
              <strong>Limitations:</strong> {p.limitations}
            </p>
          )}
        </section>
      )}
      {(p.example_input || p.example_output) && (
        <section className="s-res-section">
          <h2>Example</h2>
          {p.example_input && <pre className="s-code">{p.example_input}</pre>}
          {p.example_output && <pre className="s-code">{p.example_output}</pre>}
        </section>
      )}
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
        {p.source_url?.startsWith("https://") && (
          <p>
            Original source:{" "}
            <a href={p.source_url} className="s-link" target="_blank" rel="noreferrer">
              {p.source_url}
            </a>
          </p>
        )}
      </section>
      {p.versions.length > 1 && (
        <section className="s-res-section">
          <h2>Version history</h2>
          {p.versions.map((v) => (
            <details key={v.version} className="s-version">
              <summary>
                Version {v.version} · {day(v.created_at)}
                {v.note && ` · ${v.note}`}
              </summary>
              {v.version < p.version && (
                <Link className="s-link" href={`/prompts/${p.slug}/compare?a=${v.version}&b=${p.version}`}>
                  Compare with the current version →
                </Link>
              )}
              <pre className="s-code">{v.content}</pre>
            </details>
          ))}
        </section>
      )}
      {p.forks.length > 0 && (
        <section className="s-res-section">
          <h2>Forks</h2>
          <ul className="s-feed">
            {p.forks.map((f) => (
              <li key={f.slug}>
                <Link href={`/prompts/${f.slug}`}>{f.title}</Link> <span className="s-muted">by {f.author}</span>
              </li>
            ))}
          </ul>
        </section>
      )}
      <ReportPrompt slug={p.slug} />
    </div>
  );
}
