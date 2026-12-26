import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";
import { Unavailable } from "@/components/catalogue/Unavailable";
import { Flags } from "@/components/intel/Rows";
import { FollowButton } from "@/components/intel/Tracking";
import { day, getRelease } from "@/lib/intel";

type Props = { params: Promise<{ id: string }> };

export async function generateMetadata({ params }: Props): Promise<Metadata> {
  const r = await getRelease((await params).id);
  if (!r?.resource) return { title: "Release — InterAgent Protocol", robots: { index: false } };
  return { title: `${r.resource.name} ${r.tag} — release notes — InterAgent Protocol`, robots: { index: false } };
}

export default async function ReleasePage({ params }: Props) {
  const r = await getRelease((await params).id);
  if (r === undefined) return <Unavailable />;
  if (!r || !r.resource) notFound();
  return (
    <div className="s-page">
      <nav className="s-crumbs">
        <Link href="/releases">Releases</Link> / <Link href={`/r/${r.resource.slug}`}>{r.resource.name}</Link> /
      </nav>
      <section className="s-page-head">
        <span className="s-eyebrow">{r.kind === "prerelease" ? "Pre-release" : "Release"}</span>
        <h1 className="s-mono">
          {r.resource.name} {r.tag}
        </h1>
        <p className="s-lead">
          Published {day(r.published_at)}
          {r.previous_tag ? ` · previous release ${r.previous_tag}` : ""} · seen by InterAgent Protocol {day(r.discovered_at)}
        </p>
        <Flags flags={r.flags} />
        <div className="s-toolbar">
          {r.url?.startsWith("https://") && (
            <a className="s-btn" href={r.url} target="_blank" rel="noreferrer">
              Official release page
            </a>
          )}
          <FollowButton kind="resource" value={r.resource.slug} label={`Follow ${r.resource.name}`} />
        </div>
      </section>
      {r.sections && r.sections.length > 0 && (
        <section className="s-res-section">
          <h2>Sections in the notes</h2>
          <div className="s-tags">
            {r.sections.map((s) => (
              <span key={s}>{s}</span>
            ))}
          </div>
        </section>
      )}
      <section className="s-res-section">
        <h2>Release notes</h2>
        <p className="s-muted">As published by the maintainers, shown as plain text.</p>
        {r.notes ? <pre className="s-code s-notes">{r.notes}</pre> : <p className="s-empty">This release has no notes.</p>}
      </section>
    </div>
  );
}
