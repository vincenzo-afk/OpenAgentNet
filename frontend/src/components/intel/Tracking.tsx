"use client";

/**
 * Personal tracking without an account: follows, saved items and reading status
 * live in this browser's localStorage only. Nothing is sent to the server.
 */
import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import { API_BASE_URL } from "@/lib/hub";

export type FollowKind = "resource" | "topic" | "author" | "publisher" | "organizer" | "family" | "hackathon";
export type SaveKind = "paper" | "prompt" | "event" | "dataset";
export interface Tracked {
  follows: Record<FollowKind, string[]>;
  saved: Record<SaveKind, { slug: string; title: string }[]>;
  reading: Record<string, "unread" | "reading" | "done">;
}

const KEY = "oan.tracking.v1";
const EMPTY: Tracked = {
  follows: { resource: [], topic: [], author: [], publisher: [], organizer: [], family: [], hackathon: [] },
  saved: { paper: [], prompt: [], event: [], dataset: [] },
  reading: {},
};

function load(): Tracked {
  try {
    const raw = JSON.parse(localStorage.getItem(KEY) || "null");
    return raw
      ? { follows: { ...EMPTY.follows, ...raw.follows }, saved: { ...EMPTY.saved, ...raw.saved }, reading: raw.reading || {} }
      : EMPTY;
  } catch {
    return EMPTY;
  }
}

export function useTracking() {
  const [t, setT] = useState<Tracked>(EMPTY);
  useEffect(() => {
    setT(load());
    const sync = (e: StorageEvent) => e.key === KEY && setT(load());
    window.addEventListener("storage", sync);
    return () => window.removeEventListener("storage", sync);
  }, []);
  const update = useCallback((fn: (t: Tracked) => Tracked) => {
    const next = fn(load());
    localStorage.setItem(KEY, JSON.stringify(next));
    setT(next);
  }, []);
  return [t, update] as const;
}

export function FollowButton({ kind, value, label }: { kind: FollowKind; value: string; label?: string }) {
  const [t, update] = useTracking();
  const on = t.follows[kind].includes(value);
  return (
    <button
      type="button"
      className={`s-btn s-btn-sm ${on ? "" : "s-btn-ghost"}`}
      aria-pressed={on}
      onClick={() =>
        update((x) => ({
          ...x,
          follows: { ...x.follows, [kind]: on ? x.follows[kind].filter((v) => v !== value) : [...x.follows[kind], value] },
        }))
      }
    >
      {on ? "Following ✓" : label || "Follow"}
    </button>
  );
}

export function SaveButton({ kind, slug, title }: { kind: SaveKind; slug: string; title: string }) {
  const [t, update] = useTracking();
  const on = t.saved[kind].some((s) => s.slug === slug);
  return (
    <button
      type="button"
      className={`s-btn s-btn-sm ${on ? "" : "s-btn-ghost"}`}
      aria-pressed={on}
      onClick={() =>
        update((x) => ({
          ...x,
          saved: {
            ...x.saved,
            [kind]: on ? x.saved[kind].filter((s) => s.slug !== slug) : [...x.saved[kind], { slug, title }],
          },
        }))
      }
    >
      {on ? "Saved ✓" : "Save"}
    </button>
  );
}

export function ReadingStatus({ slug }: { slug: string }) {
  const [t, update] = useTracking();
  const cur = t.reading[slug] || "unread";
  return (
    <div className="s-chips s-chips-tight" role="group" aria-label="Reading status">
      {(["unread", "reading", "done"] as const).map((s) => (
        <button
          key={s}
          type="button"
          className={cur === s ? "is-on" : ""}
          onClick={() => update((x) => ({ ...x, reading: { ...x.reading, [slug]: s } }))}
        >
          {s === "done" ? "Completed" : s[0].toUpperCase() + s.slice(1)}
        </button>
      ))}
    </div>
  );
}

const SAVED_PATH: Record<SaveKind, string> = { paper: "/research", prompt: "/prompts", event: "/hackathons", dataset: "/r" };

interface Row {
  key: string;
  href: string;
  title: string;
  meta: string;
}

/** The personal page: what changed for the things this browser follows. */
export function FollowingView() {
  const [t, update] = useTracking();
  const [rows, setRows] = useState<{ releases: Row[]; papers: Row[] } | null>(null);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    const { resource, topic, author } = t.follows;
    if (!resource.length && !topic.length && !author.length) {
      setRows({ releases: [], papers: [] });
      return;
    }
    let live = true;
    (async () => {
      try {
        const releases: Row[] = [];
        if (resource.length) {
          const r = await fetch(`${API_BASE_URL}/intel/releases?days=90&slugs=${encodeURIComponent(resource.join(","))}`);
          const data = r.ok ? await r.json() : { items: [] };
          for (const x of data.items)
            releases.push({
              key: x.id,
              href: `/releases/${x.id}`,
              title: `${x.resource?.name} ${x.tag}`,
              meta: x.published_at ? new Date(x.published_at).toLocaleDateString() : "",
            });
        }
        const papers: Row[] = [];
        const queries = [...topic.map((v) => `topic=${encodeURIComponent(v)}`), ...author.map((v) => `author=${encodeURIComponent(v)}`)];
        for (const q of queries.slice(0, 10)) {
          const r = await fetch(`${API_BASE_URL}/intel/papers?since_days=30&${q}`);
          const data = r.ok ? await r.json() : { items: [] };
          for (const p of data.items.slice(0, 8))
            if (!papers.some((x) => x.key === p.slug))
              papers.push({ key: p.slug, href: `/research/${p.slug}`, title: p.title, meta: p.authors.slice(0, 3).join(", ") });
        }
        if (live) setRows({ releases, papers });
      } catch {
        if (live) setFailed(true);
      }
    })();
    return () => {
      live = false;
    };
  }, [t.follows]);

  const followed = (Object.entries(t.follows) as [FollowKind, string[]][]).filter(([, v]) => v.length);
  const saved = (Object.entries(t.saved) as [SaveKind, { slug: string; title: string }[]][]).filter(([, v]) => v.length);

  return (
    <>
      <section className="s-res-section">
        <h2>Following</h2>
        {followed.length ? (
          <ul className="s-feed">
            {followed.flatMap(([kind, values]) =>
              values.map((v) => (
                <li key={kind + v}>
                  <span className="s-muted">{kind}</span> <strong>{v}</strong>{" "}
                  <button
                    type="button"
                    className="s-linkbtn"
                    onClick={() => update((x) => ({ ...x, follows: { ...x.follows, [kind]: x.follows[kind].filter((y) => y !== v) } }))}
                  >
                    Unfollow
                  </button>
                </li>
              )),
            )}
          </ul>
        ) : (
          <p className="s-empty">
            Nothing followed yet. Use Follow on a listing, a research topic, an author or an organiser.
          </p>
        )}
      </section>
      {failed && <p className="s-error">Could not load updates right now.</p>}
      {rows && (rows.releases.length > 0 || rows.papers.length > 0) && (
        <>
          <section className="s-res-section">
            <h2>Releases from what you follow (90 days)</h2>
            <RowList rows={rows.releases} empty="No releases published in the last 90 days." />
          </section>
          <section className="s-res-section">
            <h2>New papers on your topics and authors (30 days)</h2>
            <RowList rows={rows.papers} empty="No new papers in the last 30 days." />
          </section>
        </>
      )}
      <section className="s-res-section">
        <h2>Saved</h2>
        {saved.length ? (
          <ul className="s-feed">
            {saved.flatMap(([kind, items]) =>
              items.map((s) => (
                <li key={kind + s.slug}>
                  <span className="s-muted">{kind}</span>{" "}
                  <Link href={`${SAVED_PATH[kind]}/${s.slug}`}>{s.title}</Link>
                  {kind === "paper" && t.reading[s.slug] && <span className="s-muted"> · {t.reading[s.slug]}</span>}
                </li>
              )),
            )}
          </ul>
        ) : (
          <p className="s-empty">Nothing saved yet.</p>
        )}
      </section>
    </>
  );
}

function RowList({ rows, empty }: { rows: Row[]; empty: string }) {
  if (!rows.length) return <p className="s-empty">{empty}</p>;
  return (
    <ul className="s-feed">
      {rows.map((r) => (
        <li key={r.key}>
          <Link href={r.href}>{r.title}</Link> <span className="s-muted">{r.meta}</span>
        </li>
      ))}
    </ul>
  );
}
