import Link from "next/link";
import { day, PHASE_TEXT, type EventCard, type PaperCard, type ReleaseRow } from "@/lib/intel";

export function PaperRow({ p }: { p: PaperCard }) {
  return (
    <li className="s-feed-item">
      <Link href={`/research/${p.slug}`} className="s-feed-title">
        {p.title}
      </Link>
      <p className="s-muted">
        {p.authors.slice(0, 4).join(", ")}
        {p.author_count > 4 && ` +${p.author_count - 4}`} · submitted {day(p.published_at)}
        {p.has_code && " · code linked"}
        {p.citation_count !== null && ` · ${p.citation_count.toLocaleString()} citations`}
      </p>
      <p>{p.abstract}</p>
    </li>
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

export function ReleaseItem({ r }: { r: ReleaseRow }) {
  return (
    <li className="s-feed-item">
      <span className="s-feed-title">
        {r.resource && (
          <>
            <Link href={`/r/${r.resource.slug}`}>{r.resource.name}</Link>{" "}
          </>
        )}
        <Link href={`/releases/${r.id}`} className="s-mono">
          {r.tag}
        </Link>
        {r.kind === "prerelease" && <span className="s-muted"> (pre-release)</span>}
      </span>
      <p className="s-muted">
        {r.published_at ? `Published ${day(r.published_at)}` : "Undated"} in{" "}
        {({ github: "GitHub Releases", changelog: "the project's changelog file", pypi: "PyPI", npm: "npm" } as Record<string, string>)[r.source] || r.source}
        {r.title && r.title !== r.tag && ` · ${r.title}`}
      </p>
      <Flags flags={r.flags} />
      {r.excerpt && <p>{r.excerpt}</p>}
    </li>
  );
}

export function EventItem({ e }: { e: EventCard }) {
  const where = e.format === "online" ? "Online" : [e.city, e.country].filter(Boolean).join(", ") + (e.format === "hybrid" ? " + online" : "");
  return (
    <li className="s-feed-item">
      <Link href={`/hackathons/${e.slug}`} className="s-feed-title">
        {e.name}
      </Link>
      <p className="s-muted">
        {e.organizer} · {where || e.format} · <strong>{PHASE_TEXT[e.phase] || e.phase}</strong>
      </p>
      <p>
        {e.registration_deadline && <>Registration closes {day(e.registration_deadline)}. </>}
        {e.starts_at && <>Starts {day(e.starts_at)}. </>}
        {e.ends_at && <>Ends {day(e.ends_at)}. </>}
        {e.prize && <>Prize: {e.prize}</>}
      </p>
    </li>
  );
}
