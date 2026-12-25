"use client";

import Link from "next/link";
import { ReactNode, useEffect, useMemo, useState } from "react";
import { ResourceGrid } from "@/components/catalogue/ResourceCard";
import { toggleFollow, useTracking, type FollowKind, type Tracked } from "@/components/intel/Tracking";
import { Loader } from "@/components/site/Loader";
import { EntryRow } from "@/components/profiles/Rows";
import { publisherSlug, type ResourceCard } from "@/lib/catalogue";
import { topicName } from "@/lib/plain";
import { readJson } from "@/lib/clean";
import { API_BASE_URL } from "@/lib/hub";
import { searchName } from "@/lib/watch";
import { ago, type AnnouncementRow, type PaperCard, type ReleaseRow } from "@/lib/intel";
import type { Entry } from "@/lib/profiles";

const enc = encodeURIComponent;
const PICKS = ["agents", "tools", "models", "workflows", "voice", "plugins", "mcp-servers", "skills", "coding-agents", "low-code", "local-inference", "browsers", "frameworks", "rag", "datasets", "security"];

async function items<T>(path: string): Promise<T[]> {
  const r = await fetch(`${API_BASE_URL}${path}`);
  if (r.status === 404) return []; // something followed may have gone since
  if (!r.ok) throw new Error(String(r.status));
  return (await readJson<{ items?: T[] }>(r)).items || [];
}

/** The two topics saved most often that are not followed yet, each with one saved title to name as the reason. */
export function suggested(t: Tracked): { category: string; because: string }[] {
  const seen = new Map<string, { n: number; because: string }>();
  for (const s of t.saved.resource)
    if (s.category && !t.follows.category.includes(s.category))
      seen.set(s.category, { n: (seen.get(s.category)?.n || 0) + 1, because: s.title }); // the latest one
  return Array.from(seen, ([category, v]) => ({ category, ...v }))
    .sort((a, b) => b.n - a.n)
    .slice(0, 2);
}

interface Feed {
  people: Entry[];
  topics: { category: string; because?: string; items: ResourceCard[] }[];
  releases: ReleaseRow[];
  news: AnnouncementRow[];
  papers: PaperCard[];
  failed: boolean;
}

async function gather(t: Tracked): Promise<Feed> {
  const f = t.follows;
  let failed = false;
  const safe = <T,>(p: Promise<T[]>): Promise<T[]> =>
    p.catch(() => {
      failed = true;
      return [];
    });
  const flat = async <T,>(paths: string[], each: number) => (await Promise.all(paths.map((p) => safe(items<T>(p))))).map((l) => l.slice(0, each)).flat();
  const topics = [...f.category.slice(-6).reverse().map((category) => ({ category, because: undefined })), ...suggested(t)];
  const [people, lists, own, news, papers] = await Promise.all([
    f.person.length ? safe(items<Entry>(`/profiles/entries?handles=${enc(f.person.slice(-100).join(","))}`)) : [],
    Promise.all(topics.map((x) => safe(items<ResourceCard>(`/catalogue/resources?category=${enc(x.category)}&sort=newest&per_page=6`)))),
    flat<ResourceCard>(f.publisher.slice(-6).map(publisherSlug).filter(Boolean).map((p) => `/catalogue/publishers/${enc(p)}`), 15),
    flat<AnnouncementRow>(f.publisher.slice(-6).map((p) => `/intel/announcements?publisher=${enc(p)}`), 4),
    flat<PaperCard>(
      [...f.topic.slice(-5).map((v) => `topic=${enc(v)}`), ...f.author.slice(-5).map((v) => `author=${enc(v)}`)].map((q) => `/intel/papers?since_days=30&${q}`),
      6,
    ),
  ]);
  const slugs = Array.from(new Set([...f.resource.slice(-60), ...own.map((r) => r.slug)])).slice(0, 90);
  const releases = slugs.length ? await safe(items<ReleaseRow>(`/intel/releases?days=90&slugs=${enc(slugs.join(","))}`)) : [];
  const once = <T,>(list: T[], id: (x: T) => string) => Array.from(new Map(list.map((x) => [id(x), x])).values());
  return {
    people: people.slice(0, 8),
    topics: topics.map((x, i) => ({ ...x, items: lists[i] })).filter((x) => x.items.length),
    releases: releases.slice(0, 12),
    news: once(news, (x) => x.url).sort((a, b) => (b.published_at || "").localeCompare(a.published_at || "")),
    papers: once(papers, (x) => x.slug).slice(0, 12),
    failed,
  };
}

const NAMES: Record<FollowKind, string> = {
  person: "People",
  category: "Topics",
  publisher: "Makers",
  resource: "Apps, models and helpers",
  topic: "Research topics",
  author: "Authors",
  family: "Model families",
  hackathon: "Hackathons",
  organizer: "Organisers",
  search: "Searches",
  free: "Free offers",
  price: "Prices",
};
const LINK: Partial<Record<FollowKind, (v: string) => string>> = {
  person: (v) => `/u/${v}`,
  category: (v) => `/explore/${v}`,
  publisher: (v) => `/publishers/${publisherSlug(v)}`,
  resource: (v) => `/r/${v}`,
  hackathon: (v) => `/hackathons/${v}`,
  search: (v) => v,
  free: (v) => `/free-${v.replace("api/", "apis/")}`,
  price: (v) => `/pricing/${v}`,
};

export function TopicPicker() {
  const [t] = useTracking();
  return (
    <div className="s-chips s-picker" role="group" aria-label="Topics">
      {Array.from(new Set([...PICKS, ...t.follows.category])).map((c) => {
        const on = t.follows.category.includes(c);
        return (
          <button key={c} type="button" className={on ? "is-on" : ""} aria-pressed={on} onClick={() => toggleFollow("category", c)}>
            {topicName(c)}
          </button>
        );
      })}
    </div>
  );
}

function Links({ rows }: { rows: { key: string; href: string; title: string; meta: string; out?: boolean }[] }) {
  return (
    <ul className="s-track">
      {rows.map((r) => (
        <li key={r.key}>
          {r.out ? (
            <a href={r.href} target="_blank" rel="noopener noreferrer">
              {r.title}
            </a>
          ) : (
            <Link href={r.href} prefetch={false}>
              {r.title}
            </Link>
          )}
          <span className="s-muted">{r.meta}</span>
        </li>
      ))}
    </ul>
  );
}

const Part = ({ title, more, children }: { title: ReactNode; more?: ReactNode; children: ReactNode }) => (
  <section className="s-res-section">
    <h2>{title}</h2>
    {more && <p className="s-note">{more}</p>}
    {children}
  </section>
);

/** The visitor's own page, put together in the browser from what it follows and saved. */
export function ForYouView() {
  const [t] = useTracking();
  const [feed, setFeed] = useState<Feed | null>(null);
  const [mounted, setMounted] = useState(false);
  useEffect(() => setMounted(true), []);
  // Saving something unrelated must not reload the page's lists.
  const wanted = useMemo(() => JSON.stringify([t.follows, suggested(t).map((s) => s.category)]), [t]);
  useEffect(() => {
    let live = true;
    const wait = setTimeout(() => {
      void gather(t).then((f) => live && setFeed(f));
    }, 250); // several topics are often picked in a row
    return () => {
      live = false;
      clearTimeout(wait);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps -- `wanted` stands for the parts of `t` that matter
  }, [wanted]);

  const followed = (Object.keys(NAMES) as FollowKind[]).filter((k) => t.follows[k].length);
  const empty = feed && !feed.failed && !feed.people.length && !feed.topics.length && !feed.releases.length && !feed.news.length && !feed.papers.length;
  if (!mounted) return <Loader text="Opening your page" />;
  return (
    <>
      <Part title={t.follows.category.length ? "Your topics" : "What are you interested in?"}>
        <TopicPicker />
      </Part>
      {!feed && <Loader big text="Collecting what is new for you" />}
      {feed?.failed && <p className="s-error">Some updates could not be loaded. Reload the page to try again.</p>}
      {feed && feed.people.length > 0 && (
        <Part title="From people you follow">
          <ul className="s-feed">
            {feed.people.map((e) => (
              <EntryRow key={e.id} e={e} />
            ))}
          </ul>
        </Part>
      )}
      {feed?.topics.map((x) => (
        <Part
          key={x.category}
          title={
            <Link href={`/explore/${x.category}?sort=newest`} className="s-link">
              New in {topicName(x.category)}
            </Link>
          }
          more={x.because && `Shown because you saved ${x.because}. Follow the topic to keep it here.`}
        >
          <ResourceGrid items={x.items} />
        </Part>
      ))}
      {feed && feed.releases.length > 0 && (
        <Part title="Updates to things you follow">
          <Links
            rows={feed.releases.map((x) => ({ key: x.id, href: `/releases/${x.id}`, title: `${x.resource?.name ?? ""} ${x.tag}`, meta: ago(x.published_at) }))}
          />
        </Part>
      )}
      {feed && feed.news.length > 0 && (
        <Part title="News from makers you follow">
          <Links rows={feed.news.map((x) => ({ key: x.url, href: x.url, title: x.title, meta: `${x.publisher} · ${ago(x.published_at)}`, out: true }))} />
        </Part>
      )}
      {feed && feed.papers.length > 0 && (
        <Part title="Papers on your topics and authors">
          <Links rows={feed.papers.map((x) => ({ key: x.slug, href: `/research/${x.slug}`, title: x.title, meta: x.authors.slice(0, 2).join(", ") }))} />
        </Part>
      )}
      {empty && (
        <p className="s-empty">
          {followed.length ? "Nothing new from what you follow right now." : "Pick a topic above, or follow people and makers, and this page fills with what is new from them."}
        </p>
      )}
      {followed.length > 0 && (
        <Part title="You follow">
          {followed.map((k) => (
            <div key={k} className="s-follow-group">
              <h3>{NAMES[k]}</h3>
              <ul className="s-track">
                {t.follows[k].map((v) => (
                  <li key={v}>
                    {LINK[k] ? (
                      <Link href={LINK[k]!(v)} prefetch={false}>
                        {k === "category" ? topicName(v) : k === "person" ? `@${v}` : k === "search" ? searchName(v) : k === "free" ? v.split("/")[1].replace(/-/g, " ") : v}
                      </Link>
                    ) : (
                      <span>{v}</span>
                    )}
                    <button type="button" className="s-linkbtn" aria-label={`Unfollow ${v}`} onClick={() => toggleFollow(k, v)}>
                      Unfollow
                    </button>
                  </li>
                ))}
              </ul>
            </div>
          ))}
        </Part>
      )}
    </>
  );
}

/** On the explore page: the newest from the visitor's topics. Nothing until there is a topic to go by. */
export function ForYouStrip() {
  const [t] = useTracking();
  const picks = [...t.follows.category.slice(-3).reverse(), ...suggested(t).map((s) => s.category)].slice(0, 3);
  const key = picks.join(",");
  const [rows, setRows] = useState<ResourceCard[]>([]);
  useEffect(() => {
    let live = true;
    const from = key ? key.split(",") : [];
    Promise.all(from.map((c) => items<ResourceCard>(`/catalogue/resources?category=${enc(c)}&sort=newest&per_page=6`)))
      .then((lists) => {
        const mixed = lists.flatMap((l) => l.slice(0, Math.ceil(6 / lists.length)));
        if (live) setRows(Array.from(new Map(mixed.map((r) => [r.slug, r])).values()));
      })
      .catch(() => undefined); // an extra: the page is complete without it
    return () => {
      live = false;
    };
  }, [key]);
  if (!key || !rows.length) return null;
  return (
    <section className="s-res-section" aria-labelledby="for-you">
      <h2 id="for-you">New for you</h2>
      <p className="s-note">
        From {picks.map((p) => topicName(p)).join(", ")}.{" "}
        <Link href="/following" className="s-link">
          See everything for you
        </Link>
      </p>
      <ResourceGrid items={rows} />
    </section>
  );
}
