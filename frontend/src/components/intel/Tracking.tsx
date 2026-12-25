"use client";

/**
 * Personal tracking without an account: follows, saved items and reading status
 * live in this browser's localStorage only. Nothing is sent to the server.
 */
import { useSyncExternalStore } from "react";

export type FollowKind = "resource" | "topic" | "author" | "publisher" | "organizer" | "family" | "hackathon" | "category" | "person" | "search" | "free" | "price";
export type SaveKind = "resource" | "free" | "paper" | "prompt" | "event" | "news" | "dataset";
export interface SavedItem {
  slug: string; // for news, the article's address
  title: string;
  category?: string; // of a listing: what "because you saved" goes by
  at?: string;
}
export interface Tracked {
  follows: Record<FollowKind, string[]>;
  saved: Record<SaveKind, SavedItem[]>;
  reading: Record<string, "unread" | "reading" | "done">;
}

const KEY = "oan.tracking.v1";
const EMPTY: Tracked = {
  follows: { resource: [], topic: [], author: [], publisher: [], organizer: [], family: [], hackathon: [], category: [], person: [], search: [], free: [], price: [] },
  saved: { resource: [], free: [], paper: [], prompt: [], event: [], news: [], dataset: [] },
  reading: {},
};

/** Whatever was stored or imported, in the shape the pages rely on. */
export function shape(raw: unknown): Tracked {
  const r = (raw && typeof raw === "object" ? raw : {}) as { follows?: Record<string, unknown>; saved?: Record<string, unknown>; reading?: object };
  const out: Tracked = { follows: { ...EMPTY.follows }, saved: { ...EMPTY.saved }, reading: {} };
  for (const k of Object.keys(EMPTY.follows) as FollowKind[]) {
    const v = r.follows?.[k];
    if (Array.isArray(v)) out.follows[k] = Array.from(new Set(v.filter((x): x is string => typeof x === "string" && x.length < 300)));
  }
  for (const k of Object.keys(EMPTY.saved) as SaveKind[]) {
    const v = r.saved?.[k];
    if (!Array.isArray(v)) continue;
    const good = (v as SavedItem[]).filter(
      (x) => x && typeof x.slug === "string" && typeof x.title === "string" && (k !== "news" || /^https?:\/\//i.test(x.slug)),
    );
    out.saved[k] = Array.from(new Map(good.map((x) => [x.slug, x])).values());
  }
  for (const [k, v] of Object.entries(r.reading || {})) if (v === "unread" || v === "reading" || v === "done") out.reading[k] = v;
  return out;
}

// One copy for the whole page: a list can show a hundred buttons, and they must agree.
let current: Tracked | null = null;
const listeners = new Set<() => void>();
const tell = () => listeners.forEach((f) => f());

function load(): Tracked {
  try {
    return shape(JSON.parse(localStorage.getItem(KEY) || "null"));
  } catch {
    return EMPTY;
  }
}
const snapshot = () => (current ??= load());

function onStorage(e: StorageEvent) {
  if (e.key !== KEY && e.key !== null) return;
  current = null;
  tell();
}
function subscribe(fn: () => void) {
  if (!listeners.size) window.addEventListener("storage", onStorage);
  listeners.add(fn);
  return () => {
    listeners.delete(fn);
    if (!listeners.size) window.removeEventListener("storage", onStorage);
  };
}

export function updateTracking(fn: (t: Tracked) => Tracked) {
  current = fn(load()); // read again: another tab may have written since
  try {
    localStorage.setItem(KEY, JSON.stringify(current));
  } catch {
    /* storage is full or blocked: it lasts until the page closes */
  }
  tell();
}

export function useTracking() {
  return [useSyncExternalStore(subscribe, snapshot, () => EMPTY), updateTracking] as const;
}

export function toggleFollow(kind: FollowKind, value: string) {
  updateTracking((x) => {
    const old = x.follows[kind];
    return { ...x, follows: { ...x.follows, [kind]: old.includes(value) ? old.filter((v) => v !== value) : [...old, value] } };
  });
}

export function toggleSave(kind: SaveKind, item: SavedItem) {
  updateTracking((x) => {
    const old = x.saved[kind];
    const next = old.some((s) => s.slug === item.slug)
      ? old.filter((s) => s.slug !== item.slug)
      : [...old, { ...item, at: new Date().toISOString() }];
    return { ...x, saved: { ...x.saved, [kind]: next } };
  });
}

export function FollowButton({ kind, value, label }: { kind: FollowKind; value: string; label?: string }) {
  const [t] = useTracking();
  const on = t.follows[kind].includes(value);
  return (
    <button type="button" className={`s-btn s-btn-sm ${on ? "" : "s-btn-ghost"}`} aria-pressed={on} onClick={() => toggleFollow(kind, value)}>
      {on ? "Following ✓" : label || "Follow"}
    </button>
  );
}

/** `mark` draws the small bookmark used in lists. */
export function SaveButton({ kind, slug, title, category, mark }: SavedItem & { kind: SaveKind; mark?: boolean }) {
  const [t] = useTracking();
  const on = t.saved[kind].some((s) => s.slug === slug);
  const click = () => toggleSave(kind, { slug, title, category });
  if (mark)
    return (
      <button type="button" className="s-save" aria-pressed={on} aria-label={`Save ${title}`} title={on ? "Saved. Click to remove" : "Save"} onClick={click}>
        <svg viewBox="0 0 16 16" width="16" height="16" aria-hidden>
          <path d="M3.5 1.75h9v12.5L8 10.9l-4.5 3.35z" fill={on ? "currentColor" : "none"} stroke="currentColor" strokeWidth="1.4" strokeLinejoin="round" />
        </svg>
      </button>
    );
  return (
    <button type="button" className={`s-btn s-btn-sm ${on ? "" : "s-btn-ghost"}`} aria-pressed={on} onClick={click}>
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
