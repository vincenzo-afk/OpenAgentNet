import Link from "next/link";
import type { ReactNode } from "react";
import { SaveButton } from "@/components/intel/Tracking";
import { heading } from "@/lib/catalogue";
import { ago, day, PHASE_TEXT, type AnnouncementRow, type EventCard, type FeedItem, type PaperCard, type ReleaseRow } from "@/lib/intel";

/** Every entry has the same four parts, each on its own line: where it is from and when, title, text, facts. */
function Item({ from, when, title, children, facts = [], save }: { save?: ReactNode; from: ReactNode; when?: ReactNode; title: ReactNode; children?: ReactNode; facts?: ReactNode[] }) {
  const shown = facts.filter(Boolean);
  return (
    <li className="s-feed-item">
      <p className="s-item-top">
        <span>{from}</span>
        {when && <span>{when}</span>}
      </p>
      <h3 className="s-feed-title">{title}</h3>
      {save}
      {children}
      {shown.length > 0 && (
        <div className="s-res-meta s-item-facts">
          {shown.map((f, i) => (
            <span key={i}>{f}</span>
          ))}
        </div>
      )}
    </li>
  );
}

export function PaperRow({ p }: { p: PaperCard }) {
  return (
    <Item
      from={`${p.authors.slice(0, 3).join(", ")}${p.author_count > 3 ? ` +${p.author_count - 3}` : ""}`}
      when={day(p.published_at)}
      title={<Link href={`/research/${p.slug}`}>{p.title}</Link>}
      save={<SaveButton mark kind="paper" slug={p.slug} title={p.title} />}
      facts={[p.has_code && "Code linked", p.citation_count !== null && `${p.citation_count.toLocaleString("en-GB")} citations`]}
    >
      <p className="s-item-text">{p.abstract}</p>
    </Item>
  );
}

const FLAG_TEXT: Record<string, string> = {
  breaking: "notes mention breaking changes",
  security: "notes mention security",
  deprecation: "notes mention deprecations",
  migration: "notes mention migration",
};

export function Flags({ flags }: { flags: string[] }) {
  if (!flags.length) return null;
  return (
    <span className="s-tags">
      {flags.map((f) => (
        <span key={f} className="s-res-flag">
          {FLAG_TEXT[f] || f}
        </span>
      ))}
    </span>
  );
}

/** Release notes are Markdown; a short excerpt reads better without its marks. */
function plainNotes(text: string): string {
  return text
    .replace(/<!--[\s\S]*?(-->|$)/g, " ")
    .replace(/!?\[([^\]]*)\]\([^)]*\)/g, "$1")
    .replace(/(^|\s)#{1,6}\s+/g, "$1")
    .replace(/(^|\s)[-*+]\s+/g, "$1· ")
    .replace(/\*\*|__|`/g, "")
    .replace(/\s+/g, " ")
    .replace(/^ ?· /, "")
    .trim();
}

const RELEASE_SOURCE: Record<string, string> = { github: "GitHub Releases", changelog: "Changelog file", pypi: "PyPI", npm: "npm" };

export function ReleaseItem({ r }: { r: ReleaseRow }) {
  return (
    <Item
      from={RELEASE_SOURCE[r.source] || r.source}
      when={r.published_at ? day(r.published_at) : "Undated"}
      title={
        <>
          {r.resource && <Link href={`/r/${r.resource.slug}`}>{r.resource.name}</Link>}{" "}
          <Link href={`/releases/${r.id}`} className="s-mono s-item-tag">
            {r.tag}
          </Link>
        </>
      }
      facts={[r.kind === "prerelease" && "Pre-release", ...r.flags.map((f) => FLAG_TEXT[f] || f)]}
    >
      {r.title && r.title !== r.tag && <p className="s-item-sub">{r.title}</p>}
      {r.excerpt && <p className="s-item-text">{plainNotes(r.excerpt)}</p>}
    </Item>
  );
}

export function EventItem({ e }: { e: EventCard }) {
  const where = e.format === "online" ? "Online" : [e.city, e.country].filter(Boolean).join(", ") + (e.format === "hybrid" ? " + online" : "");
  const dates = [
    ["Registration closes", e.registration_deadline],
    ["Starts", e.starts_at],
    ["Ends", e.ends_at],
  ].filter(([, at]) => at) as [string, string][];
  return (
    <Item from={e.organizer} when={PHASE_TEXT[e.phase] || e.phase} title={<Link href={`/hackathons/${e.slug}`}>{e.name}</Link>} facts={[where || e.format, e.prize && `Prize: ${e.prize}`]}>
      {dates.length > 0 && (
        <dl className="s-item-dates">
          {dates.map(([k, at]) => (
            <div key={k}>
              <dt>{k}</dt>
              <dd>{day(at)}</dd>
            </div>
          ))}
        </dl>
      )}
    </Item>
  );
}

const NEWS_TAG: Record<string, string> = { press: "Press", community: "Community" };

export function NewsRow({ a }: { a: AnnouncementRow }) {
  return (
    <Item
      from={a.publisher}
      when={a.published_at ? ago(a.published_at) : `seen ${ago(a.discovered_at)}`}
      title={
        <a href={a.url} rel="noopener noreferrer" target="_blank">
          {a.title}
        </a>
      }
      facts={[NEWS_TAG[a.kind ?? ""] ?? "Official"]}
      save={<SaveButton mark kind="news" slug={a.url} title={a.title} />}
    />
  );
}

export function RecentItem({ r }: { r: FeedItem }) {
  return (
    <Item
      from={heading(r.resource_type)}
      when={r.feed_kind === "updated" ? `Version seen ${day(r.version_seen_at)}` : `Released ${day(r.released_at)}`}
      title={<Link href={`/r/${r.slug}`}>{r.name}</Link>}
      facts={[
        r.publisher && `By ${r.publisher}`,
        `Source: ${r.source}`,
        r.feed_kind === "updated" && r.version && `Version ${r.version}`,
        r.feed_kind === "newly-listed" && `First listed here ${day(r.discovered_at)}`,
      ]}
    >
      {r.summary && <p className="s-item-text">{r.summary}</p>}
    </Item>
  );
}
