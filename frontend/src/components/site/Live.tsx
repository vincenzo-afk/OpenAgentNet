"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import { useTracking } from "@/components/intel/Tracking";
import { check, EVERY_MS, followCount, lastCheck, readTracking, useUpdates } from "@/lib/watch";

export const NOTIFY = "oan.notify"; // "on" when the visitor asked for notifications from the browser itself

function pop(title: string, body: string, href: string) {
  try {
    if (localStorage.getItem(NOTIFY) !== "on" || Notification.permission !== "granted" || document.visibilityState === "visible") return;
    const n = new Notification(title, { body, icon: "/icon.svg", tag: href });
    n.onclick = () => {
      window.focus();
      window.location.assign(href);
    };
  } catch {
    /* phones only allow this from a service worker: the counter in the menu still shows it */
  }
}

/** How many messages have not been read, kept current across tabs. */
function useUnread() {
  const [n, setN] = useState(0);
  useEffect(() => {
    let stop = () => {};
    let gone = false;
    void import("@/lib/chat").then(({ onChange, peers, receivingAs }) => {
      if (gone) return;
      const count = () => {
        const me = receivingAs();
        if (!me) return setN(0);
        void peers(me).then((l) => setN(l.reduce((a, p) => a + (p.state === "blocked" ? 0 : p.unread), 0)), () => undefined);
      };
      count();
      stop = onChange(count);
    });
    return () => {
      gone = true;
      stop();
    };
  }, []);
  return n;
}

/** The two signs in the menu, and the quiet work behind them. */
export function Signs() {
  const path = usePathname();
  const { inbox } = useUpdates();
  const [t] = useTracking();
  const news = inbox.filter((u) => !u.read).length;
  const unread = useUnread();
  const following = followCount(t) > 0;

  const look = useCallback(async () => {
    if (Date.now() - lastCheck() < EVERY_MS || !navigator.onLine) return;
    const work = async () => {
      if (Date.now() - lastCheck() < EVERY_MS) return; // another tab was first
      const fresh = await check(readTracking());
      if (fresh.length) pop(fresh.length === 1 ? fresh[0].title : `${fresh.length} updates for you`, fresh.length === 1 ? fresh[0].why : fresh.slice(0, 3).map((u) => u.title).join("\n"), "/updates");
    };
    if (navigator.locks) await navigator.locks.request("iap-updates", { ifAvailable: true }, async (l) => void (l && (await work())));
    else await work();
  }, []);
  useEffect(() => {
    if (!following) return;
    const first = setTimeout(() => void look(), 4000); // the page itself comes first
    const again = setInterval(() => void look(), 60_000);
    return () => {
      clearTimeout(first);
      clearInterval(again);
    };
  }, [following, look]);

  useEffect(() => {
    let stop = new AbortController();
    const start = () => {
      stop.abort();
      stop = new AbortController();
      const { signal } = stop;
      void import("@/lib/chat").then(({ receivingAs, receive }) => {
        const me = receivingAs();
        if (me && !signal.aborted) void receive(me, signal, (m) => pop(`Message from ${m.from}`, m.text || "Someone new wants to write to you.", "/chat"));
      });
    };
    const wait = setTimeout(start, 1500);
    window.addEventListener("iap-chat-on", start);
    return () => {
      clearTimeout(wait);
      window.removeEventListener("iap-chat-on", start);
      stop.abort();
    };
  }, []);

  const sign = (href: string, name: string, n: number, d: string) => (
    <Link href={href} className={`s-sign ${path === href ? "is-active" : ""}`} aria-label={n ? `${name}: ${n} new` : name} title={name}>
      <svg viewBox="0 0 20 20" width="20" height="20" fill="none" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round" aria-hidden>
        <path d={d} />
      </svg>
      <span>{name}</span>
      {n > 0 && <b aria-hidden>{n > 99 ? "99+" : n}</b>}
    </Link>
  );
  return (
    <>
      {sign("/updates", "Updates", news, "M5 8.5a5 5 0 0 1 10 0c0 4 1.75 5 1.75 5H3.25S5 12.5 5 8.5ZM8.25 16.5a1.9 1.9 0 0 0 3.5 0")}
      {sign("/chat", "Messages", unread, "M3 4.5h14v9.5H9l-3.5 3v-3H3Z")}
    </>
  );
}
