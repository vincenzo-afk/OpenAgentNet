import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";
import { cache } from "react";
import { Unavailable } from "@/components/catalogue/Unavailable";
import { FollowButton } from "@/components/intel/Tracking";
import { ReportProfile } from "@/components/profiles/ReportProfile";
import { EntryRow, UGC } from "@/components/profiles/Rows";
import { topicName } from "@/lib/plain";
import { day } from "@/lib/intel";
import { getProfile, hostOf } from "@/lib/profiles";

type Props = { params: Promise<{ handle: string }> };
const load = cache(getProfile);

export async function generateMetadata({ params }: Props): Promise<Metadata> {
  const p = await load((await params).handle);
  if (!p) return { title: "Profile — InterAgent Protocol", robots: { index: false } };
  return {
    title: `${p.name} (@${p.handle}) — InterAgent Protocol`,
    description: p.bio || `What ${p.name} published on InterAgent Protocol.`,
    alternates: { canonical: `/u/${p.handle}` },
    robots: p.items.length ? undefined : { index: false },
  };
}

export default async function ProfilePage({ params }: Props) {
  const p = await load((await params).handle);
  if (p === null) notFound();
  if (p === undefined) return <Unavailable />;
  return (
    <div className="s-page">
      <section className="s-page-head">
        <span className="s-eyebrow">@{p.handle}</span>
        <h1>{p.name}</h1>
        {p.bio && <p className="s-lead">{p.bio}</p>}
        <div className="s-toolbar">
          <FollowButton kind="person" value={p.handle} label={`Follow ${p.name}`} />
          <Link href={`/friends?add=${p.handle}`} className="s-btn s-btn-sm s-btn-ghost">
            Add friend
          </Link>
          {p.chat_key && (
            <Link href={`/chat?to=${p.handle}`} className="s-btn s-btn-sm s-btn-ghost">
              Send a message
            </Link>
          )}
        </div>
        <p className="s-count">
          Joined {day(p.created_at)}
          {p.links.map((u) => (
            <span key={u}>
              {" · "}
              <a href={u} rel={UGC} target="_blank">
                {hostOf(u)}
              </a>
            </span>
          ))}
        </p>
        {p.interests.length > 0 && (
          <div className="s-res-meta s-item-facts">
            {p.interests.map((c) => (
              <span key={c}>
                <Link href={`/explore/${c}`}>{topicName(c)}</Link>
              </span>
            ))}
          </div>
        )}
      </section>
      <section className="s-res-section">
        <h2>
          Published <span className="s-muted">{p.items.length}</span>
        </h2>
        {p.items.length ? (
          <ul className="s-feed">
            {p.items.map((e) => (
              <EntryRow key={e.id} e={e} by={false} />
            ))}
          </ul>
        ) : (
          <p className="s-empty">{p.name} has not published anything yet.</p>
        )}
      </section>
      <p className="s-note">
        People write their own profiles, and names are not checked. Look at what something is before you run it.
      </p>
      <ReportProfile handle={p.handle} />
    </div>
  );
}
