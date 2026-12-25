"use client";

/**
 * Notifications for everything this browser follows. There is no server side to it: while a page is
 * open the browser reads the same public lists the pages show, compares them with what it saw last
 * time and keeps the difference in localStorage. The first look only remembers, so following
 * something never starts with a flood.
 */
import { useSyncExternalStore } from "react";
import { shape, type FollowKind, type Tracked } from "@/components/intel/Tracking";
import { publisherSlug } from "@/lib/catalogue";
import { readJson } from "@/lib/clean";
import { API_BASE_URL } from "@/lib/hub";
import { topicName } from "@/lib/plain";

export interface Update {
  id: string;
  title: string;
  href: string;
  /** What it was followed as, in words. */
  why: string;
  at: string;
  read?: true;
}
interface Found {
  id: string;
  title: string;
  href: string;
}
interface Watch {
  key: string;
  why: string;
  load: () => Promise<Found[]>;
}
interface Store {
  checked: number;
  seen: Record<string, string[]>;
  inbox: Update[];
}

const KEY = "oan.updates.v1";
export const EVERY_MS = 10 * 60_000;
const PER_ROUND = 40; // requests; anything beyond waits for the next round
const KEEP_SEEN = 200;
const KEEP_INBOX = 150;
const enc = encodeURIComponent;
type Row = Record<string, unknown>;
const s = (v: unknown) => (typeof v === "string" ? v : "");

// ------------------------------------------------------------------ store --
const EMPTY: Store = { checked: 0, seen: {}, inbox: [] };
let current: Store | null = null;
const listeners = new Set<() => void>();

function load(): Store {
  try {
    const x = JSON.parse(localStorage.getItem(KEY) || "null") as Partial<Store> | null;
    return {
      checked: typeof x?.checked === "number" ? x.checked : 0,
      seen: x?.seen && typeof x.seen === "object" ? x.seen : {},
      inbox: Array.isArray(x?.inbox) ? x.inbox.filter((u) => u && typeof u.title === "string" && /^(\/(?!\/)|https?:\/\/)/.test(u.href)) : [],
    };
  } catch {
    return EMPTY;
  }
}
const snapshot = () => (current ??= load());
function write(next: Store) {
  current = next;
  try {
    localStorage.setItem(KEY, JSON.stringify(next));
  } catch {
    /* full or blocked: it lasts until the page closes */
  }
  listeners.forEach((f) => f());
}
function onStorage(e: StorageEvent) {
  if (e.key !== KEY && e.key !== null) return;
  current = null;
  listeners.forEach((f) => f());
}
function subscribe(fn: () => void) {
  if (!listeners.size) window.addEventListener("storage", onStorage);
  listeners.add(fn);
  return () => {
    listeners.delete(fn);
    if (!listeners.size) window.removeEventListener("storage", onStorage);
  };
}
export const useUpdates = () => useSyncExternalStore(subscribe, snapshot, () => EMPTY);
export const markRead = (id?: string) => {
  const x = load();
  write({ ...x, inbox: x.inbox.map((u) => (id && u.id !== id ? u : { ...u, read: true as const })) });
};
export const clearUpdates = () => write({ ...load(), inbox: [] });

// ---------------------------------------------------------------- sources --
async function rows(path: string): Promise<Row[]> {
  const r = await fetch(`${API_BASE_URL}${path}`);
  if (r.status === 404) return [];
  if (!r.ok) throw new Error(String(r.status));
  return (await readJson<{ items?: Row[] }>(r)).items || [];
}
async function one(path: string): Promise<Row | null> {
  const r = await fetch(`${API_BASE_URL}${path}`);
  if (r.status === 404) return null;
  if (!r.ok) throw new Error(String(r.status));
  return readJson<Row>(r);
}

const listing = (r: Row): Found => ({ id: s(r.slug), title: s(r.name), href: `/r/${s(r.slug)}` });
const paper = (r: Row): Found => ({ id: s(r.slug), title: s(r.title), href: `/research/${s(r.slug)}` });
const news = (r: Row): Found => ({ id: s(r.url), title: s(r.title), href: s(r.url) });
const entry = (r: Row): Found => ({ id: s(r.id), title: `${s(r.by) || s(r.handle)} published ${s(r.name)}`, href: `/p/${s(r.id)}` });
const release = (r: Row): Found => ({ id: s(r.id), title: `${s((r.resource as Row | undefined)?.name)} ${s(r.tag)} is out`, href: `/releases/${s(r.id)}` });
const event = (r: Row): Found => ({ id: s(r.slug), title: s(r.name), href: `/hackathons/${s(r.slug)}` });
const prompt = (r: Row): Found => ({ id: s(r.slug), title: s(r.title), href: `/prompts/${s(r.slug)}` });

/** A page with a list, the API list behind it, and how one row becomes an update. */
const PAGES: [RegExp, (rest: string) => string, (r: Row) => Found, string][] = [
  [/^\/explore\/([a-z0-9-]+)$/, (c) => `/catalogue/resources?category=${c}&sort=newest&per_page=24`, listing, "AI"],
  [/^\/explore$/, () => "/catalogue/resources?sort=newest&per_page=24", listing, "AI"],
  [/^\/news$/, () => "/intel/announcements?", news, "News"],
  [/^\/research$/, () => "/intel/papers?", paper, "Research"],
  [/^\/releases$/, () => "/intel/releases?days=30", release, "Software updates"],
  [/^\/hackathons$/, () => "/intel/hackathons?view=upcoming", event, "Hackathons"],
  [/^\/prompts$/, () => "/intel/prompts?", prompt, "Prompts"],
  [/^\/published$/, () => "/profiles/entries?", entry, "Published"],
  [/^\/free-apis$/, () => "/intel/free/api?", (r) => ({ id: s(r.slug), title: s(r.name), href: `/free-apis/${s(r.slug)}` }), "Free AI services"],
  [/^\/free-compute$/, () => "/intel/free/compute?", (r) => ({ id: s(r.slug), title: s(r.name), href: `/free-compute/${s(r.slug)}` }), "Free computing power"],
];
const NOT_A_CHOICE = new Set(["page", "sort", "understand", "view", "days", "latest", "every"]);

/** The address to follow for a page with its search and filters, or null when there is nothing chosen to follow. */
export function followable(path: string, query: string): string | null {
  if (!PAGES.some(([re]) => re.test(path))) return null;
  const q = new URLSearchParams(query);
  for (const k of Array.from(q.keys())) if (NOT_A_CHOICE.has(k) || !q.get(k)) q.delete(k);
  q.sort();
  const out = q.size ? `${path}?${q}` : "";
  return out && out.length < 300 ? out : null;
}
/** "News: robots" for a followed address. */
export function searchName(address: string): string {
  const [path, query] = address.split("?");
  const hit = PAGES.find(([re]) => re.test(path));
  const cat = path.match(/^\/explore\/([a-z0-9-]+)$/)?.[1];
  const words = Array.from(new URLSearchParams(query), ([k, v]) => (k === "q" ? `“${v}”` : v.replace(/[-_]/g, " ")));
  return `${cat ? topicName(cat) : hit?.[3] ?? "Search"}: ${words.join(", ")}`;
}

function watches(t: Tracked): Watch[] {
  const f = t.follows;
  const out: Watch[] = [];
  const add = (key: string, why: string, load: Watch["load"]) => out.push({ key, why, load });
  const batch = (list: string[], n: number) => Array.from({ length: Math.ceil(list.length / n) }, (_, i) => list.slice(i * n, i * n + n));

  batch(f.person, 50).forEach((p) => add(`person:${p.join()}`, "People you follow", async () => (await rows(`/profiles/entries?handles=${enc(p.join())}`)).map(entry)));
  batch(f.resource, 60).forEach((p) =>
    add(`resource:${p.join()}`, "Things you follow", async () => (await rows(`/intel/releases?days=30&slugs=${enc(p.join())}`)).map(release)),
  );
  for (const v of f.search) {
    const [path, query] = v.split("?");
    const hit = PAGES.find(([re]) => re.test(path));
    if (!hit) continue;
    const base = hit[1](path.match(hit[0])?.[1] || "");
    add(`search:${v}`, searchName(v), async () => (await rows(`${base}${base.endsWith("?") ? "" : "&"}${query}`)).map(hit[2]));
  }
  for (const v of f.category) add(`category:${v}`, topicName(v), async () => (await rows(`/catalogue/resources?category=${enc(v)}&sort=newest&per_page=24`)).map(listing));
  for (const v of f.publisher) {
    add(`publisher-news:${v}`, v, async () => (await rows(`/intel/announcements?publisher=${enc(v)}`)).map(news));
    if (publisherSlug(v)) add(`publisher:${v}`, v, async () => (await rows(`/catalogue/publishers/${enc(publisherSlug(v))}`)).map(listing));
  }
  for (const v of f.topic) add(`topic:${v}`, v.replace(/-/g, " "), async () => (await rows(`/intel/papers?since_days=30&topic=${enc(v)}`)).map(paper));
  for (const v of f.author) add(`author:${v}`, v, async () => (await rows(`/intel/papers?author=${enc(v)}`)).map(paper));
  for (const v of f.organizer) add(`organizer:${v}`, v, async () => (await rows(`/intel/hackathons?view=upcoming&organizer=${enc(v)}`)).map(event));
  // These are single things: what counts as news is that one of their stated facts changed.
  const fact = (key: string, why: string, path: string, href: string, pick: (r: Row) => unknown[], text: (r: Row) => string) =>
    add(key, why, async () => {
      const r = await one(path);
      return r ? [{ id: JSON.stringify(pick(r)), title: text(r), href }] : [];
    });
  for (const v of f.hackathon)
    fact(`hackathon:${v}`, "Hackathon", `/intel/hackathons/${enc(v)}`, `/hackathons/${v}`, (r) => [r.phase, r.registration_deadline, r.submission_deadline, r.starts_at, r.ends_at, r.prize], (r) => `${s(r.name)}: dates or details changed`);
  for (const v of f.free)
    fact(`free:${v}`, "Free offer", `/intel/free/entry/${enc(v.split("/")[1] || "")}`, `/free-${v.replace(/^api\//, "apis/")}`, (r) => [r.status, r.access, r.free, r.limits, r.card], (r) => `${s(r.name)}: the free offer changed`);
  for (const v of f.price)
    fact(`price:${v}`, "Price", `/intel/prices/model/${v.split("/").map(enc).join("/")}`, `/pricing/${v}`, (r) => {
      const last = (r.history as Row[] | undefined)?.at(-1);
      return [last?.prompt_usd_per_mtok, last?.completion_usd_per_mtok, last?.available];
    }, (r) => `${s((r.history as Row[] | undefined)?.at(-1)?.name)}: the price changed`);
  for (const v of f.family)
    add(`family:${v}`, v, async () => (((await one(`/intel/model-history/family?base=${enc(v)}`))?.events as Row[] | undefined) || []).map((e) => ({ id: s(e.slug) || s(e.name), title: `${s(e.name)} was made from ${v}`, href: `/model-history?base=${enc(v)}` })));
  return out;
}

// ------------------------------------------------------------------ rounds --
/** Look once at everything followed. Returns the updates that are new. */
export async function check(tracking: Tracked): Promise<Update[]> {
  const before = load();
  const all = watches(tracking);
  // Never looked at first, then whoever waited longest (seen keeps its keys in the order of the last look).
  const order = Object.keys(before.seen);
  const todo = all.sort((a, b) => order.indexOf(a.key) - order.indexOf(b.key)).slice(0, PER_ROUND);
  const fresh: Update[] = [];
  const looked: Record<string, string[]> = {};
  const queue = [...todo];
  const worker = async () => {
    for (let w = queue.shift(); w; w = queue.shift()) {
      let found: Found[];
      try {
        found = (await w.load()).filter((x) => x.id && x.title);
      } catch {
        continue; // no answer is not news: this one is looked at again next time
      }
      const old = before.seen[w.key];
      looked[w.key] = Array.from(new Set([...found.map((x) => x.id), ...(old || [])])).slice(0, KEEP_SEEN);
      if (!old) continue;
      const known = new Set(old);
      for (const x of found)
        if (!known.has(x.id))
          fresh.push({ id: `${w.key}|${x.id}`, title: x.title, href: x.href, why: w.why, at: new Date().toISOString() });
    }
  };
  await Promise.all([worker(), worker(), worker()]);
  const now = load(); // something may have been read or cleared meanwhile
  const wanted = new Set(watches(readTracking()).map((w) => w.key));
  const seen: Store["seen"] = {};
  for (const [k, v] of Object.entries(now.seen)) if (wanted.has(k) && !looked[k]) seen[k] = v;
  for (const [k, v] of Object.entries(looked)) if (wanted.has(k)) seen[k] = v;
  const have = new Set(now.inbox.map((u) => u.href + u.title));
  const add = fresh.filter((u) => !have.has(u.href + u.title) && have.add(u.href + u.title));
  write({ checked: Date.now(), seen, inbox: [...add, ...now.inbox].slice(0, KEEP_INBOX) });
  return add;
}

export function readTracking(): Tracked {
  try {
    return shape(JSON.parse(localStorage.getItem("oan.tracking.v1") || "null"));
  } catch {
    return shape(null);
  }
}
export const lastCheck = () => load().checked;
export const followCount = (t: Tracked) => (Object.keys(t.follows) as FollowKind[]).reduce((n, k) => n + t.follows[k].length, 0);
