import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";
import { Unavailable } from "@/components/catalogue/Unavailable";
import { EventItem } from "@/components/intel/Rows";
import { FollowButton, SaveButton } from "@/components/intel/Tracking";
import { day, getEvent, PHASE_TEXT } from "@/lib/intel";

type Props = { params: Promise<{ slug: string }> };

export async function generateMetadata({ params }: Props): Promise<Metadata> {
  const e = await getEvent((await params).slug);
  if (!e) return { title: "Event — InterAgent Protocol", robots: { index: false } };
  return {
    title: `${e.name} — ${e.organizer} — InterAgent Protocol Hackathons`,
    description: e.description.slice(0, 200),
    alternates: { canonical: `/hackathons/${e.slug}` },
    robots: e.phase === "ended" || e.phase === "cancelled" ? { index: false } : undefined,
  };
}

const yn = (v: boolean | null) => (v === null ? "Not stated" : v ? "Yes" : "No");

export default async function EventPage({ params }: Props) {
  const e = await getEvent((await params).slug);
  if (e === undefined) return <Unavailable />;
  if (!e) notFound();
  const facts: [string, string][] = [
    ["Status", PHASE_TEXT[e.phase] || e.phase],
    ["Format", e.format === "offline" ? "In person" : e.format],
    ["Location", [e.city, e.country].filter(Boolean).join(", ") || (e.format === "online" ? "Online" : "Not stated")],
    ["Registration closes", day(e.registration_deadline)],
    ["Starts", day(e.starts_at)],
    ["Submissions due", day(e.submission_deadline)],
    ["Ends", day(e.ends_at)],
    ["Prize", e.prize || "Not stated"],
    ["Team size", e.team_size || "Not stated"],
    ["Solo entries", yn(e.individuals)],
    ["Students", yn(e.students)],
    ["Beginner-friendly", yn(e.beginner_friendly)],
    ["Free to enter", yn(e.free)],
    ["Eligibility", e.eligibility || "See the official page"],
    ["Technologies", e.technologies.join(", ") || "Not stated"],
    ["Source", `${e.source === "community" ? "Submitted, checked by a moderator" : e.source} · listed ${day(e.discovered_at)} · updated ${day(e.updated_at)}`],
  ];
  const reg = e.registration_url?.startsWith("https://") ? e.registration_url : null;
  return (
    <div className="s-page">
      <nav className="s-crumbs">
        <Link href="/hackathons">Hackathons</Link> /
      </nav>
      <section className="s-page-head">
        <span className="s-eyebrow">{PHASE_TEXT[e.phase] || e.phase}</span>
        <h1>{e.name}</h1>
        <p className="s-lead">by {e.organizer}</p>
        <div className="s-toolbar">
          {e.url.startsWith("https://") && (
            <a className="s-btn" href={e.url} target="_blank" rel="noreferrer">
              Official page
            </a>
          )}
          {reg && e.phase !== "ended" && e.phase !== "cancelled" && (
            <a className="s-btn s-btn-ghost" href={reg} target="_blank" rel="noreferrer">
              Register
            </a>
          )}
          <a className="s-btn s-btn-sm s-btn-ghost" href={`/feeds/hackathons.ics?slug=${e.slug}`}>
            Add to calendar
          </a>
          <SaveButton kind="event" slug={e.slug} title={e.name} />
          <FollowButton kind="hackathon" value={e.slug} label="Follow deadlines" />
          <FollowButton kind="organizer" value={e.organizer} label={`Follow ${e.organizer}`} />
        </div>
      </section>
      {e.description && (
        <section className="s-res-section">
          <h2>About</h2>
          <p className="s-prose">{e.description}</p>
        </section>
      )}
      <section className="s-res-section">
        <h2>Key facts</h2>
        <dl className="s-facts">
          {facts.map(([k, v]) => (
            <div key={k}>
              <dt>{k}</dt>
              <dd>{v}</dd>
            </div>
          ))}
        </dl>
        {e.themes.length > 0 && (
          <div className="s-tags">
            {e.themes.map((t) => (
              <Link key={t} href={`/hackathons?theme=${encodeURIComponent(t)}`}>
                {t}
              </Link>
            ))}
          </div>
        )}
      </section>
      {(e.changes?.length ?? 0) > 0 && (
        <section className="s-res-section">
          <h2>Changes</h2>
          <div className="s-itable-wrap">
            <table className="s-itable">
              <thead>
                <tr><th>Seen</th><th>What</th><th>Was</th><th>Now</th></tr>
              </thead>
              <tbody>
                {e.changes!.slice(0, 20).map((c, i) => (
                  <tr key={i}>
                    <td>{day(c.at)}</td>
                    <td>{c.field.replace(/_/g, " ")}</td>
                    <td>{c.old == null ? "—" : String(c.old)}</td>
                    <td>{c.new == null ? "—" : String(c.new)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      )}
      {e.related.length > 0 && (
        <section className="s-res-section">
          <h2>Related events</h2>
          <ul className="s-feed">
            {e.related.map((x) => (
              <EventItem key={x.slug} e={x} />
            ))}
          </ul>
        </section>
      )}
    </div>
  );
}
