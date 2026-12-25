import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";
import { cache } from "react";
import { Unavailable } from "@/components/catalogue/Unavailable";
import { FollowButton } from "@/components/intel/Tracking";
import { ReportProfile } from "@/components/profiles/ReportProfile";
import { UGC } from "@/components/profiles/Rows";
import { day } from "@/lib/intel";
import { getEntry, hostOf, kindName } from "@/lib/profiles";

type Props = { params: Promise<{ id: string }> };
const load = cache(async (id: string) => (/^[0-9a-f-]{36}$/i.test(id) ? getEntry(id) : null));

export async function generateMetadata({ params }: Props): Promise<Metadata> {
  const e = await load((await params).id);
  if (!e) return { title: "Published — OpenAgentNet", robots: { index: false } };
  return { title: `${e.name} by ${e.by || e.handle} — OpenAgentNet`, description: e.summary, alternates: { canonical: `/p/${e.id}` } };
}

/** One thing somebody published, with its full text. Everything on it is plain text written by them. */
export default async function PublishedThing({ params }: Props) {
  const e = await load((await params).id);
  if (e === null) notFound();
  if (e === undefined) return <Unavailable />;
  return (
    <div className="s-page">
      <section className="s-page-head">
        <span className="s-eyebrow">{kindName(e.kind)}</span>
        <h1>{e.name}</h1>
        <p className="s-lead">{e.summary}</p>
        <p className="s-count">
          By{" "}
          <Link href={`/u/${e.handle}`} className="s-link">
            {e.by || e.handle}
          </Link>{" "}
          · {day(e.created_at)}
        </p>
        <div className="s-toolbar">
          {e.agent_id ? (
            <Link href={`/hub?agent=${e.agent_id}`} className="s-btn s-btn-sm">
              Try it
            </Link>
          ) : (
            e.url && (
              <a href={e.url} rel={UGC} target="_blank" className="s-btn s-btn-sm">
                Open {hostOf(e.url).split("/")[0]}
              </a>
            )
          )}
          {e.repo && (
            <a href={e.repo} rel={UGC} target="_blank" className="s-btn s-btn-sm s-btn-ghost">
              Source code
            </a>
          )}
          <FollowButton kind="person" value={e.handle} label={`Follow ${e.by || e.handle}`} />
        </div>
        {e.tags.length > 0 && (
          <div className="s-res-meta s-item-facts">
            {e.tags.map((t) => (
              <span key={t}>{t}</span>
            ))}
          </div>
        )}
      </section>
      {e.details && (
        <section className="s-res-section">
          <p className="s-prose s-story">{e.details}</p>
        </section>
      )}
      <p className="s-note">A visitor wrote this and nobody here checked it. Look at what something is before you run it.</p>
      <ReportProfile handle={e.handle} />
    </div>
  );
}
