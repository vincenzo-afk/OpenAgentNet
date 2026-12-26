"use client";

import { ReactNode, useCallback, useEffect, useRef, useState } from "react";
import { ResourceCard } from "@/components/catalogue/ResourceCard";
import { EventItem, NewsRow, PaperRow, RecentItem, ReleaseItem } from "@/components/intel/Rows";
import { Loader, Skeletons } from "@/components/site/Loader";
import type { ResourceCard as Card } from "@/lib/catalogue";
import { API_BASE_URL } from "@/lib/hub";
import type { AnnouncementRow, EventCard, FeedItem, PaperCard, ReleaseRow } from "@/lib/intel";

/** How each kind of list identifies and draws one entry. */
const KINDS = {
  cards: { id: (x: Card) => x.slug, row: (x: Card) => <ResourceCard r={x} /> },
  news: { id: (x: AnnouncementRow) => x.url, row: (x: AnnouncementRow) => <NewsRow a={x} /> },
  papers: { id: (x: PaperCard) => x.slug, row: (x: PaperCard) => <PaperRow p={x} /> },
  releases: { id: (x: ReleaseRow) => x.id, row: (x: ReleaseRow) => <ReleaseItem r={x} /> },
  events: { id: (x: EventCard) => x.slug, row: (x: EventCard) => <EventItem e={x} /> },
  recent: { id: (x: FeedItem) => x.slug, row: (x: FeedItem) => <RecentItem r={x} /> },
};
type Kind = keyof typeof KINDS;

/** The same thing found in two places: equal name, maker, kind and text, or the same headline. Null when it cannot be told. */
function twin(kind: Kind, x: unknown): string | null {
  const parts =
    kind === "cards"
      ? [(x as Card).name, (x as Card).publisher, (x as Card).resource_type, (x as Card).summary]
      : kind === "news"
        ? [(x as AnnouncementRow).title]
        : [];
  return parts.length && parts.every(Boolean) ? "=" + parts.join("|").toLowerCase().replace(/\s+/g, " ") : null;
}
type Batch = { items: unknown[]; pages?: number; total?: number; per_page?: number; cursor?: string | null; sources?: string[]; retry_after?: number };
type Phase = "ready" | "loading" | "waiting" | "failed" | "paused" | "done";

/** The batches of an answer: one, or for a streamed one each line as soon as it is here. */
async function* batches(resp: Response): AsyncGenerator<Batch> {
  if (!resp.body || !resp.headers.get("content-type")?.includes("ndjson")) {
    yield (await resp.json()) as Batch;
    return;
  }
  const reader = resp.body.pipeThrough(new TextDecoderStream()).getReader();
  let rest = "";
  let last: Batch | undefined;
  for (;;) {
    const { value, done } = await reader.read();
    const lines = (rest + (value ?? "")).split("\n");
    rest = done ? "" : lines.pop()!;
    for (const line of lines) if (line.trim()) yield (last = JSON.parse(line) as Batch);
    if (done) break;
  }
  // The last line says where to go on; without it the answer was cut off.
  if (last?.cursor === undefined) throw new Error("cut off");
}

const EMPTY_ROUNDS = 6; // stop asking by itself after this many batches with nothing new

/**
 * A list without an end: it shows the server-rendered first page, loads the rest
 * of the saved entries while you scroll, then keeps going with batches read from
 * the public sources (`live`). Mount it with a `key` that changes with the filters.
 */
export function Endless({
  kind,
  initial,
  page = 1,
  pages = 1,
  more,
  live,
  startLiveAt = "",
  empty,
}: {
  kind: Kind;
  initial: unknown[];
  page?: number;
  pages?: number;
  /** API path of the saved list, with its filters and without `page`. */
  more: string;
  /** API path that gathers further entries, without `cursor`. */
  live?: string;
  /** Where gathering starts: "last-date" continues below the oldest entry shown. */
  startLiveAt?: "" | "last-date";
  empty?: ReactNode;
}) {
  const { id, row } = KINDS[kind] as { id: (x: unknown) => string; row: (x: never) => ReactNode };
  const [items, setItems] = useState<unknown[]>(initial);
  const [liveFrom, setLiveFrom] = useState<number | null>(null);
  const [sources, setSources] = useState<string[]>([]);
  const [phase, setPhase] = useState<Phase>(page < pages || live ? "ready" : "done");
  const [wait, setWait] = useState(0);
  const seen = useRef(new Set(initial.flatMap((x) => [id(x), twin(kind, x) ?? id(x)])));
  const at = useRef({ page, pages, cursor: "" as string | null, begun: false, empty: 0, busy: false });
  const list = useRef(initial);
  const sentinel = useRef<HTMLDivElement>(null);

  const load = useCallback(async () => {
    const s = at.current;
    if (s.busy) return;
    s.busy = true;
    setPhase("loading");
    const join = (path: string, extra: string) => `${API_BASE_URL}${path}${path.includes("?") ? "&" : "?"}${extra}`;
    const saved = s.page < s.pages;
    try {
      if (!saved && live && !s.begun) {
        s.begun = true;
        const last = list.current[list.current.length - 1] as { published_at?: string | null } | undefined;
        if (startLiveAt === "last-date" && last?.published_at) s.cursor = last.published_at;
      }
      const resp = await fetch(
        saved ? join(more, `page=${s.page + 1}`) : join(live!, `${kind === "cards" ? "stream=true&" : ""}cursor=${encodeURIComponent(s.cursor || "")}`),
      );
      if (saved && resp.status === 422) {
        s.pages = s.page; // the saved list does not page any deeper: go on with the sources
        setPhase("ready");
        return;
      }
      if (resp.status === 429 || resp.status === 503) {
        setWait(Math.min(120, Number(resp.headers.get("retry-after")) || 20));
        setPhase("waiting");
        return;
      }
      if (!resp.ok) throw new Error(String(resp.status));
      let found = 0;
      let pause = 0;
      for await (const data of batches(resp)) {
        const fresh = data.items.filter((x) => {
          const keys = [id(x), twin(kind, x) ?? id(x)];
          if (keys.some((k) => seen.current.has(k))) return false;
          keys.forEach((k) => seen.current.add(k));
          return true;
        });
        if (!saved) {
          if (data.cursor !== undefined) s.cursor = data.cursor;
          const shown = list.current.length;
          setLiveFrom((n) => n ?? shown);
          if (data.sources?.length) setSources((old) => Array.from(new Set([...old, ...data.sources!])));
        }
        if (fresh.length) {
          list.current = [...list.current, ...fresh];
          setItems(list.current);
        }
        found += fresh.length;
        pause = data.retry_after || 0;
      }
      if (saved) s.page += 1;
      s.empty = found ? 0 : s.empty + 1;
      if (s.page >= s.pages && (!live || (s.begun && s.cursor === null))) setPhase("done");
      else if (!found && pause) {
        setWait(Math.min(120, pause));
        setPhase("waiting");
      } else setPhase(s.empty >= EMPTY_ROUNDS ? "paused" : "ready");
    } catch {
      setPhase("failed");
    } finally {
      s.busy = false;
    }
  }, [id, kind, live, more, startLiveAt]);

  // Observing again after every batch keeps loading until the page is filled.
  useEffect(() => {
    const el = sentinel.current;
    if (phase !== "ready" || !el) return;
    const io = new IntersectionObserver((e) => e.some((x) => x.isIntersecting) && void load(), { rootMargin: "2000px 0px" });
    io.observe(el);
    return () => io.disconnect();
  }, [phase, items.length, load]);

  useEffect(() => {
    if (phase !== "waiting") return;
    if (wait <= 0) {
      setPhase("ready");
      return;
    }
    const t = setTimeout(() => setWait((n) => n - 1), 1000);
    return () => clearTimeout(t);
  }, [phase, wait]);

  const cards = kind === "cards";
  const divider = (
    <p className="s-endless-note">
      Just found for you{sources.length > 0 && <> on {sources.join(", ")}</>}
    </p>
  );
  const draw = (from: number, to?: number) => items.slice(from, to).map((x) => <Entry key={id(x)} x={x} row={row} />);
  const group = (children: ReactNode) =>
    cards ? <div className="s-res-grid">{children}</div> : <ul className="s-feed">{children}</ul>;
  const split = liveFrom !== null && items.length > liveFrom ? liveFrom : null;
  const next = (phase === "ready" || phase === "loading" || phase === "waiting") && <Skeletons cards={cards} />;
  return (
    <div className="s-endless">
      {(split === null ? items.length > 0 || next : split > 0) &&
        group(
          <>
            {draw(0, split ?? undefined)}
            {split === null && next}
          </>,
        )}
      {split !== null && (
        <>
          {divider}
          {group(
            <>
              {draw(split)}
              {next}
            </>,
          )}
        </>
      )}
      {phase === "done" && items.length === 0 && empty}
      <div ref={sentinel} className="s-endless-foot" role="status">
        {(phase === "ready" || phase === "loading") && (
          <Loader text={at.current.page < at.current.pages ? "Loading more" : "Looking for more across the web"} />
        )}
        {phase === "waiting" && <span>Taking a short pause. More in {wait} seconds.</span>}
        {phase === "paused" && (
          <>
            <span>We have not found anything new for a while.</span>
            <button type="button" className="s-btn s-btn-ghost s-btn-sm" onClick={() => { at.current.empty = 0; void load(); }}>
              Keep looking
            </button>
          </>
        )}
        {phase === "failed" && (
          <>
            <span>We could not load more.</span>
            <button type="button" className="s-btn s-btn-ghost s-btn-sm" onClick={() => void load()}>
              Try again
            </button>
          </>
        )}
        {phase === "done" && items.length > 0 && <span>That is everything we could find.</span>}
      </div>
      <BackToTop />
    </div>
  );
}

function Entry({ x, row }: { x: unknown; row: (x: never) => ReactNode }) {
  return <>{row(x as never)}</>;
}

function BackToTop() {
  const [show, setShow] = useState(false);
  useEffect(() => {
    const on = () => setShow(window.scrollY > 2500);
    window.addEventListener("scroll", on, { passive: true });
    return () => window.removeEventListener("scroll", on);
  }, []);
  if (!show) return null;
  return (
    <button type="button" className="s-to-top" onClick={() => window.scrollTo({ top: 0, behavior: "smooth" })}>
      <span aria-hidden>↑</span> Top
    </button>
  );
}
