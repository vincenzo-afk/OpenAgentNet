"use client";

/**
 * Private messages between two profiles. The server only passes sealed boxes on; both sides keep
 * their own copy in IndexedDB.
 *
 * Sealing: ECDH on P-256 between the two profiles' keys, HKDF-SHA-256 with a fresh salt per message,
 * AES-256-GCM. The sender, receiver and message id are authenticated with it, so a box cannot be
 * re-addressed or replayed under another id. The private key cannot be exported from this browser.
 * There is no forward secrecy: whoever got hold of a browser's key could open its older boxes.
 */
import { profileCall } from "@/components/profiles/MyProfile";
import { API_BASE_URL } from "@/lib/hub";
import { authed, moveOldSignIns, signedIn } from "@/lib/session";
import { readJson } from "@/lib/clean";
import type { Profile } from "@/lib/profiles";

export interface Peer {
  handle: string;
  name: string;
  /** Their public key as first seen, and a different one the server gives now, until it is accepted. */
  key: string | null;
  newKey?: string;
  state: "open" | "request" | "blocked";
  last: number;
  unread: number;
}
export interface Message {
  id: string;
  peer: string;
  mine: boolean;
  text: string;
  at: number;
  state: "waiting" | "delivered" | "received" | "stopped";
}
type Plain = { t: "text"; text: string; at: number } | { t: "got"; ids: string[] };
type Box = { from?: string; id: string; v: 1; salt: string; iv: string; box: string };

export const MAX_TEXT = 4000;
const GIVE_UP_MS = 14 * 86_400_000;
const MAX_REQUESTS = 100;
const MAX_FROM_STRANGER = 20;

// ------------------------------------------------------------------ bytes --
const b64 = (b: ArrayBuffer | Uint8Array) => {
  const u = b instanceof Uint8Array ? b : new Uint8Array(b);
  let t = "";
  for (let i = 0; i < u.length; i += 8192) t += String.fromCharCode(...u.subarray(i, i + 8192));
  return btoa(t).replace(/\+/g, "-").replace(/\//g, "_");
};
const bytes = (t: string) => Uint8Array.from(atob(t.replace(/-/g, "+").replace(/_/g, "/")), (c) => c.charCodeAt(0));
const utf8 = (t: string) => new TextEncoder().encode(t);
const random = (n: number) => crypto.getRandomValues(new Uint8Array(n));

const publicKey = (key: string) => crypto.subtle.importKey("raw", bytes(key), { name: "ECDH", namedCurve: "P-256" }, false, []);

async function sealingKey(mine: CryptoKey, theirs: string, salt: Uint8Array, from: string, to: string) {
  const secret = await crypto.subtle.deriveBits({ name: "ECDH", public: await publicKey(theirs) }, mine, 256);
  const base = await crypto.subtle.importKey("raw", secret, "HKDF", false, ["deriveKey"]);
  return crypto.subtle.deriveKey(
    { name: "HKDF", hash: "SHA-256", salt: salt as BufferSource, info: utf8(`openagentnet chat v1|${from}|${to}`) },
    base,
    { name: "AES-GCM", length: 256 },
    false,
    ["encrypt", "decrypt"],
  );
}
const bound = (from: string, to: string, id: string) => utf8(JSON.stringify([from, to, id]));

export async function seal(mine: CryptoKey, theirs: string, from: string, to: string, id: string, what: Plain): Promise<Box> {
  const salt = random(16), iv = random(12);
  const key = await sealingKey(mine, theirs, salt, from, to);
  const box = await crypto.subtle.encrypt({ name: "AES-GCM", iv: iv as BufferSource, additionalData: bound(from, to, id) }, key, utf8(JSON.stringify(what)));
  return { id, v: 1, salt: b64(salt), iv: b64(iv), box: b64(box) };
}
export async function unseal(mine: CryptoKey, theirs: string, from: string, to: string, m: Box): Promise<Plain> {
  const key = await sealingKey(mine, theirs, bytes(m.salt), from, to);
  const raw = await crypto.subtle.decrypt({ name: "AES-GCM", iv: bytes(m.iv) as BufferSource, additionalData: bound(from, to, m.id) }, key, bytes(m.box));
  return JSON.parse(new TextDecoder().decode(raw)) as Plain;
}

/** The same six numbers on both sides, to compare over the phone or face to face. */
export async function safetyCode(a: string, b: string): Promise<string> {
  const hash = new Uint8Array(await crypto.subtle.digest("SHA-256", utf8([a, b].sort().join("|"))));
  return Array.from({ length: 6 }, (_, i) => String((((hash[i * 3] << 16) | (hash[i * 3 + 1] << 8) | hash[i * 3 + 2]) >>> 0) % 100_000).padStart(5, "0")).join(" ");
}

// --------------------------------------------------------------- storage --
type Keys = { id: "me"; privateKey: CryptoKey; publicKey: string };
const databases = new Map<string, Promise<IDBDatabase>>();
function open(me: string): Promise<IDBDatabase> {
  let db = databases.get(me);
  if (!db) {
    db = new Promise<IDBDatabase>((ok, no) => {
      const r = indexedDB.open(`oan-chat-${me}`, 1);
      r.onupgradeneeded = () => {
        r.result.createObjectStore("keys", { keyPath: "id" });
        r.result.createObjectStore("peers", { keyPath: "handle" });
        r.result.createObjectStore("messages", { keyPath: "id" }).createIndex("peer", ["peer", "at"]);
      };
      r.onsuccess = () => {
        // Another tab deleting everything must not wait for this one.
        r.result.onversionchange = () => {
          r.result.close();
          databases.delete(me);
        };
        ok(r.result);
      };
      r.onerror = () => no(r.error);
    });
    databases.set(me, db);
    db.catch(() => databases.delete(me));
  }
  return db;
}
async function run<T>(me: string, stores: string[], mode: IDBTransactionMode, work: (t: IDBTransaction) => IDBRequest<T> | void): Promise<T> {
  const db = await open(me);
  return new Promise<T>((ok, no) => {
    const t = db.transaction(stores, mode);
    const r = work(t);
    t.oncomplete = () => ok(r?.result as T);
    t.onerror = t.onabort = () => no(t.error);
  });
}
const getOne = <T,>(me: string, store: string, id: string) => run<T | undefined>(me, [store], "readonly", (t) => t.objectStore(store).get(id));
const put = (me: string, store: string, x: unknown) => run(me, [store], "readwrite", (t) => void t.objectStore(store).put(x));

export const peers = async (me: string) => (await run<Peer[]>(me, ["peers"], "readonly", (t) => t.objectStore("peers").getAll())).sort((a, b) => b.last - a.last);
export const thread = (me: string, peer: string) =>
  run<Message[]>(me, ["messages"], "readonly", (t) => t.objectStore("messages").index("peer").getAll(IDBKeyRange.bound([peer, 0], [peer, Infinity])));

/** Read, change and write one person in a single step, so two tabs cannot undo each other. */
async function changePeer(me: string, handle: string, change: (p: Peer | undefined) => Peer | null): Promise<void> {
  await run(me, ["peers"], "readwrite", (t) => {
    const store = t.objectStore("peers");
    const r = store.get(handle);
    r.onsuccess = () => {
      const next = change(r.result as Peer | undefined);
      if (next) store.put(next);
    };
  });
  changed();
}

// ---------------------------------------------------------------- signals --
const channel = typeof BroadcastChannel === "undefined" ? null : new BroadcastChannel("oan-chat");
const watchers = new Set<() => void>();
if (channel) channel.onmessage = () => watchers.forEach((f) => f());
function changed() {
  watchers.forEach((f) => f());
  channel?.postMessage("changed");
}
/** Called whenever a message, a person or a setting changed, in this tab or another. */
export function onChange(fn: () => void) {
  watchers.add(fn);
  return () => void watchers.delete(fn);
}

// ------------------------------------------------------------------- me --
const WHO = "oan.chat.me";
export interface Me {
  handle: string;
  /** on: this browser receives. elsewhere: another browser does. off: nobody does. */
  state: "on" | "elsewhere" | "off";
  key?: string;
}
export async function whoAmI(): Promise<Me | null> {
  await moveOldSignIns();
  if (!signedIn("profile")) return null;
  const p = await profileCall<Profile>("/me").catch((e: Error & { status?: number }) => {
    if (e.status === 404 || e.status === 401) return null; // signed in without a profile, or not any more
    throw e;
  });
  if (!p) return null;
  const own = await getOne<Keys>(p.handle, "keys", "me").catch(() => undefined);
  const state = !p.chat_key ? "off" : p.chat_key === own?.publicKey ? "on" : "elsewhere";
  if (state === "on") localStorage.setItem(WHO, p.handle);
  else localStorage.removeItem(WHO);
  return { handle: p.handle, state, key: own?.publicKey };
}
/** The profile this browser receives messages for, without asking the server. */
export const receivingAs = () => {
  try {
    return signedIn("profile") ? localStorage.getItem(WHO) : null;
  } catch {
    return null;
  }
};

export async function turnOn(handle: string) {
  let own = await getOne<Keys>(handle, "keys", "me");
  if (!own) {
    const pair = await crypto.subtle.generateKey({ name: "ECDH", namedCurve: "P-256" }, false, ["deriveBits"]);
    own = { id: "me", privateKey: pair.privateKey, publicKey: b64(await crypto.subtle.exportKey("raw", pair.publicKey)) };
    await put(handle, "keys", own);
  }
  await profileCall("/me/chat-key", "PUT", { key: own.publicKey });
  void navigator.storage?.persist?.().catch(() => undefined); // ask the browser not to clear the messages by itself
  localStorage.setItem(WHO, handle);
  changed();
  window.dispatchEvent(new Event("iap-chat-on"));
}
export async function turnOff() {
  await profileCall("/me/chat-key", "PUT", { key: null });
  localStorage.removeItem(WHO);
  changed();
}
/** Everything on this device: messages, people and the key. */
export async function forgetAll(me: string) {
  await turnOff().catch(() => undefined);
  localStorage.removeItem(WHO);
  await databases.get(me)?.then((db) => db.close(), () => undefined);
  databases.delete(me);
  await new Promise<void>((ok, no) => {
    const r = indexedDB.deleteDatabase(`oan-chat-${me}`);
    r.onsuccess = () => ok();
    r.onerror = () => no(r.error);
  });
  changed();
}

// ----------------------------------------------------------------- people --
async function lookUp(handle: string): Promise<Profile | null> {
  const r = await fetch(`${API_BASE_URL}/profiles/${encodeURIComponent(handle)}`, { cache: "no-store" });
  if (r.status === 404) return null;
  if (!r.ok) throw new Error("no answer");
  return readJson<Profile>(r);
}
/** Start or refresh a conversation. Throws, in words, when it cannot be. */
export async function meet(me: string, handle: string): Promise<void> {
  const p = await lookUp(handle).catch(() => {
    throw new Error("We could not reach InterAgent Protocol. Try again in a moment.");
  });
  if (!p) throw new Error("This person has no profile any more.");
  if (p.handle === me) throw new Error("That is you.");
  if (!p.chat_key) throw new Error(`${p.name} has not turned on messages.`);
  await changePeer(me, p.handle, (old) => withKey(old ?? { handle: p.handle, name: p.name, key: null, state: "open", last: Date.now(), unread: 0 }, p));
}
function withKey(old: Peer, p: Profile): Peer {
  const next = { ...old, name: p.name };
  delete next.newKey;
  if (!old.key) next.key = p.chat_key ?? null;
  else if (p.chat_key && p.chat_key !== old.key) next.newKey = p.chat_key;
  return next;
}
export const trustNewKey = (me: string, handle: string) =>
  changePeer(me, handle, (p) => {
    if (!p?.newKey) return null;
    const { newKey, ...rest } = p;
    return { ...rest, key: newKey };
  });
export const setState = (me: string, handle: string, state: Peer["state"]) => changePeer(me, handle, (p) => (p ? { ...p, state, unread: 0 } : null));
export const markSeen = (me: string, handle: string) => changePeer(me, handle, (p) => (p?.unread ? { ...p, unread: 0 } : null));
export async function removeThread(me: string, handle: string) {
  const all = await thread(me, handle);
  await run(me, ["messages", "peers"], "readwrite", (t) => {
    all.forEach((m) => t.objectStore("messages").delete(m.id));
    t.objectStore("peers").delete(handle);
  });
  changed();
}

// ------------------------------------------------------------------ sending --
export async function write(me: string, handle: string, text: string) {
  const m: Message = { id: b64(random(18)), peer: handle, mine: true, text: text.slice(0, MAX_TEXT), at: Date.now(), state: "waiting" };
  await put(me, "messages", m);
  await changePeer(me, handle, (p) => (p ? { ...p, last: m.at, state: "open" } : null));
  await deliver(me, handle).catch(() => undefined);
}

async function pass(me: string, to: Peer, id: string, what: Plain): Promise<number> {
  const own = await getOne<Keys>(me, "keys", "me");
  if (!own || !to.key) return 0;
  const box = await seal(own.privateKey, to.key, me, to.handle, id, what);
  return (await profileCall<{ reached: number }>(`/messages/${encodeURIComponent(to.handle)}`, "POST", box)).reached;
}

const sending = new Set<string>();
/** Send what one person has not confirmed yet, oldest first. Stops at the first message nobody received. */
export async function deliver(me: string, handle: string): Promise<boolean> {
  const p = await getOne<Peer>(me, "peers", handle);
  if (!p || p.newKey || p.state !== "open" || sending.has(handle)) return false;
  sending.add(handle);
  try {
    for (const m of (await thread(me, handle)).filter((x) => x.mine && x.state === "waiting")) {
      if (Date.now() - m.at > GIVE_UP_MS) {
        await put(me, "messages", { ...m, state: "stopped" });
        changed();
      } else if (!(await pass(me, p, m.id, { t: "text", text: m.text, at: m.at }))) return false;
    }
    return true;
  } finally {
    sending.delete(handle);
  }
}

// ---------------------------------------------------------------- receiving --
async function take(me: string, m: Box): Promise<{ from: string; text: string } | null> {
  const from = m.from;
  if (!from || !/^[a-z0-9-]{3,30}$/.test(from)) return null;
  const own = await getOne<Keys>(me, "keys", "me");
  if (!own) return null;
  let p = await getOne<Peer>(me, "peers", from);
  if (p?.state === "blocked") return null;
  let plain: Plain | null = null;
  if (p?.key) plain = await unseal(own.privateKey, p.key, from, me, m).catch(() => null);
  if (!plain) {
    // Somebody new, or somebody whose key changed.
    const now = await lookUp(from).catch(() => null);
    if (!now?.chat_key) return null;
    plain = await unseal(own.privateKey, now.chat_key, from, me, m).catch(() => null);
    if (!plain || (plain.t === "got" && !p)) return null;
    if (!p && (await peers(me)).filter((x) => x.state === "request").length >= MAX_REQUESTS) return null;
    await changePeer(me, from, (old) => withKey(old ?? { handle: from, name: now.name, key: null, state: "request", last: Date.now(), unread: 0 }, now));
    p = await getOne<Peer>(me, "peers", from);
  }
  if (!p) return null;
  if (plain.t === "got") {
    if (!Array.isArray(plain.ids)) return null;
    for (const id of plain.ids.slice(0, 50)) {
      const sent = await getOne<Message>(me, "messages", String(id));
      if (sent?.mine && sent.peer === from) await put(me, "messages", { ...sent, state: "delivered" });
    }
    changed();
    return null;
  }
  if (plain.t !== "text" || typeof plain.text !== "string" || !plain.text.trim()) return null;
  const again = await getOne<Message>(me, "messages", m.id);
  if (again && (again.mine || again.peer !== from)) return null;
  if (!again) {
    if (p.state === "request" && (await thread(me, from)).length >= MAX_FROM_STRANGER) return null;
    // Their clock may be wrong or invented: a message cannot come from the future.
    const at = Math.min(Date.now(), Number(plain.at) || Date.now());
    await put(me, "messages", { id: m.id, peer: from, mine: false, text: plain.text.slice(0, MAX_TEXT), at, state: "received" } satisfies Message);
    await changePeer(me, from, (x) => (x ? { ...x, last: Date.now(), unread: x.unread + 1 } : null));
  }
  // "Received" goes back sealed as well, with the key the message was opened with.
  await pass(me, p.newKey ? { ...p, key: p.newKey } : p, b64(random(18)), { t: "got", ids: [m.id] }).catch(() => 0);
  return again ? null : { from: p.name, text: p.state === "request" ? "" : plain.text };
}

const pause = (ms: number, stop: AbortSignal) =>
  new Promise<void>((ok) => {
    const t = setTimeout(ok, ms);
    stop.addEventListener("abort", () => (clearTimeout(t), ok()), { once: true });
  });

/** Stay connected and hand over what arrives, until stopped. One tab does this for the whole browser. */
export async function receive(me: string, stop: AbortSignal, arrived: (m: { from: string; text: string }) => void) {
  const work = async () => {
    const waits = new Map<string, { at: number; step: number }>();
    const retry = setInterval(async () => {
      for (const p of await peers(me).catch(() => [] as Peer[])) {
        const w = waits.get(p.handle) ?? { at: 0, step: 30_000 };
        if (p.state !== "open" || p.newKey || Date.now() < w.at) continue;
        const ok = await deliver(me, p.handle).catch(() => false);
        // Somebody who is away is asked less and less often, up to every five minutes.
        waits.set(p.handle, ok ? { at: Date.now() + 30_000, step: 30_000 } : { at: Date.now() + w.step, step: Math.min(300_000, w.step * 2) });
      }
    }, 15_000);
    let fails = 0;
    try {
      while (!stop.aborted) {
        if (!signedIn("profile") || receivingAs() !== me) return;
        try {
          const r = await authed("profile", "/profiles/messages/stream", { signal: stop });
          if (r.status === 401) return;
          if (!r.ok || !r.body) throw new Error(String(r.status));
          const reader = r.body.pipeThrough(new TextDecoderStream()).getReader();
          let buffer = "";
          for (let part = await reader.read(); !part.done; part = await reader.read()) {
            fails = 0;
            buffer += part.value;
            const events = buffer.split("\n\n");
            buffer = events.pop() || "";
            for (const e of events) {
              if (e.startsWith("event: busy")) throw new Error("busy");
              if (!e.startsWith("data: ")) continue;
              waits.clear(); // whoever writes is here: what waits for them can go now
              const got = await take(me, JSON.parse(e.slice(6)) as Box).catch(() => null);
              if (got) arrived(got);
            }
          }
        } catch {
          fails += 1;
        }
        await pause(Math.min(60_000, 1000 * 2 ** Math.min(fails, 6)) * (0.7 + Math.random() * 0.6), stop);
      }
    } finally {
      clearInterval(retry);
    }
  };
  if (navigator.locks) await navigator.locks.request("oan-chat", { signal: stop }, work).catch(() => undefined);
  else await work();
}
