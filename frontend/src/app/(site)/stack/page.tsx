import type { Metadata } from "next";
import Link from "next/link";
import { ResourceCard } from "@/components/catalogue/ResourceCard";
import { Unavailable } from "@/components/catalogue/Unavailable";
import { getStack, type Params } from "@/lib/catalogue";

export const metadata: Metadata = {
  title: "Build an AI stack — OpenAgentNet",
  description:
    "Pick a goal, such as RAG, a coding setup or a voice agent, and get a model, runtime, tools and guardrails for each layer.",
  alternates: { canonical: "/stack" },
};

const one = (v: string | string[] | undefined) => (typeof v === "string" ? v : "");

export default async function StackPage({ searchParams }: { searchParams: Promise<Params> }) {
  const params = await searchParams;
  const goal = one(params.goal) || "rag";
  const qs = new URLSearchParams({ goal });
  if (one(params.open_source) === "true") qs.set("open_source", "true");
  if (one(params.self_hosted) === "true") qs.set("self_hosted", "true");
  const data = await getStack(qs);
  if (data === undefined) return <Unavailable />;
  if (data === null)
    return (
      <div className="s-page">
        <p className="s-empty">
          Unknown goal. <Link href="/stack">Start again</Link>.
        </p>
      </div>
    );

  const href = (patch: Record<string, string | null>) => {
    const next = new URLSearchParams(qs);
    for (const [k, v] of Object.entries(patch)) (v ? next.set(k, v) : next.delete(k));
    return `/stack?${next}`;
  };

  return (
    <div className="s-page">
      <section className="s-page-head">
        <span className="s-eyebrow">Stack builder</span>
        <h1>{data.title}.</h1>
        <p className="s-lead">
          One pick per layer, most popular first, from the catalogue as it stands. These are starting points, not
          tested combinations: check each listing&apos;s compatibility before you build.
        </p>
        <div className="s-chips" role="group" aria-label="Goal">
          {Object.entries(data.goals).map(([key, title]) => (
            <Link key={key} href={href({ goal: key })} className={key === data.goal ? "is-on" : ""} aria-current={key === data.goal ? "page" : undefined}>
              {title}
            </Link>
          ))}
        </div>
        <div className="s-chips s-stack-opts" role="group" aria-label="Constraints">
          <Link href={href({ open_source: data.open_source ? null : "true" })} className={data.open_source ? "is-on" : ""} aria-pressed={data.open_source}>
            Open source only
          </Link>
          <Link href={href({ self_hosted: data.self_hosted ? null : "true" })} className={data.self_hosted ? "is-on" : ""} aria-pressed={data.self_hosted}>
            Self-hosted only
          </Link>
        </div>
      </section>

      <ol className="s-stack">
        {data.layers.map((layer, i) => (
          <li key={layer.key} className="s-stack-layer">
            <div className="s-stack-label">
              <span className="s-step-n">{String(i + 1).padStart(2, "0")}</span>
              <div>
                <h2>{layer.label}</h2>
                <p className="s-muted">{layer.why}</p>
                <Link href={`/explore/${layer.category}`} className="s-link">
                  More options →
                </Link>
              </div>
            </div>
            {layer.items.length ? (
              <div className="s-res-grid">
                {layer.items.map((r) => (
                  <ResourceCard key={r.slug} r={r} />
                ))}
              </div>
            ) : (
              <p className="s-empty">Nothing listed matches these constraints yet.</p>
            )}
          </li>
        ))}
      </ol>
      {data.layers.length > 1 && (
        <p>
          <Link
            className="s-link"
            href={`/compare?slugs=${data.layers[0].items.slice(0, 3).map((r) => r.slug).join(",")}`}
          >
            Compare the options for “{data.layers[0].label}” →
          </Link>
        </p>
      )}
    </div>
  );
}
