import Link from "next/link";
import { ago } from "@/lib/intel";
import { hostOf, kindName, type Entry } from "@/lib/profiles";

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
          <Link href={`/p/${e.id}`}>{e.name}</Link>
        )}
      </h3>
      {e.summary && <p className="s-item-text">{e.summary}</p>}
      <div className="s-res-meta s-item-facts">
        {e.url && (
          <a href={e.url} rel={UGC} target="_blank" className="s-host">
            {hostOf(e.url).split("/")[0]}
          </a>
        )}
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
