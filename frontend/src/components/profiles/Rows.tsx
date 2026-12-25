import Link from "next/link";
import { ago } from "@/lib/intel";
import { hostOf, kindName, type Entry, type Person } from "@/lib/profiles";

/** Links people wrote themselves: search engines are told not to count them. */
export const UGC = "noopener noreferrer nofollow ugc";

export function EntryRow({ e, by = true }: { e: Entry; by?: boolean }) {
  return (
    <li className="s-feed-item">
      <p className="s-item-top">
        <span>{kindName(e.kind)}</span>
        <span>Published {ago(e.created_at)}</span>
      </p>
      <h3 className="s-feed-title">
        {e.agent_id ? (
          <Link href={`/hub?agent=${e.agent_id}`}>{e.name}</Link>
        ) : (
          <a href={e.url || undefined} rel={UGC} target="_blank">
            {e.name}
          </a>
        )}
      </h3>
      {e.summary && <p className="s-item-text">{e.summary}</p>}
      <div className="s-res-meta s-item-facts">
        {e.url && <span className="s-host">{hostOf(e.url).split("/")[0]}</span>}
        {e.agent_id && <span>Live on the agent network</span>}
        {e.tags.map((t) => (
          <span key={t}>{t}</span>
        ))}
      </div>
      {(by || e.repo) && (
        <p className="s-item-sub">
          {by && (
            <>
              By{" "}
              <Link href={`/u/${e.handle}`} className="s-link">
                {e.by || e.handle}
              </Link>
            </>
          )}
          {by && e.repo && " · "}
          {e.repo && (
            <a href={e.repo} rel={UGC} target="_blank" className="s-link">
              Source code
            </a>
          )}
        </p>
      )}
    </li>
  );
}

export function PersonRow({ p }: { p: Person }) {
  return (
    <li className="s-feed-item">
      <p className="s-item-top">
        <span>@{p.handle}</span>
        <span>Joined {ago(p.created_at)}</span>
      </p>
      <h3 className="s-feed-title">
        <Link href={`/u/${p.handle}`}>{p.name}</Link>
      </h3>
      {p.bio && <p className="s-item-text">{p.bio}</p>}
      <div className="s-res-meta s-item-facts">
        <span>{p.entries ? `${p.entries} published` : "Nothing published yet"}</span>
      </div>
    </li>
  );
}
