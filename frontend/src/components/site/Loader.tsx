"use client";

import { usePathname, useSearchParams } from "next/navigation";
import { Suspense, useEffect, useState } from "react";

/**
 * Our own loading sign: the three dots of the logo find each other, join up and
 * let go again. CSS only, and still when the visitor asked for less motion.
 */
export function Loader({ text = "Loading", big = false }: { text?: string; big?: boolean }) {
  return (
    <span className={big ? "s-loader is-big" : "s-loader"} role="status">
      <svg viewBox="0 0 48 40" aria-hidden>
        <path pathLength="1" d="M24 6 8 33" />
        <path pathLength="1" d="M8 33H40" />
        <path pathLength="1" d="M40 33 24 6" />
        <circle cx="24" cy="6" r="4" />
        <circle cx="8" cy="33" r="4" />
        <circle cx="40" cy="33" r="4" />
      </svg>
      <span>{text}</span>
    </span>
  );
}

/** Card-shaped placeholders whose dots light up in turn, for a grid that is still on its way. */
export function CardsLoading({ n = 6, text = "Loading" }: { n?: number; text?: string }) {
  return (
    <div className="s-ghosts" role="status">
      <span className="sr-only">{text}</span>
      {Array.from({ length: n }, (_, i) => (
        <div key={i} className="s-ghost" style={{ animationDelay: `${i * 110}ms` }} aria-hidden>
          <i />
          <b />
          <b />
          <b />
        </div>
      ))}
    </div>
  );
}

/** For moves made by code (a search, a form), which leave no link click to notice. */
export const announceMove = () => window.dispatchEvent(new Event("oan-move"));

function Watch() {
  const path = usePathname();
  const query = useSearchParams().toString();
  const [moving, setMoving] = useState(false);
  useEffect(() => setMoving(false), [path, query]);
  useEffect(() => {
    const start = () => setMoving(true);
    const onClick = (e: MouseEvent) => {
      if (e.button !== 0 || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
      const a = (e.target as Element | null)?.closest?.("a");
      if (!a?.href || (a.target && a.target !== "_self") || a.hasAttribute("download")) return;
      const to = new URL(a.href, location.href);
      if (to.origin !== location.origin || to.pathname.endsWith(".xml")) return;
      if (to.pathname + to.search !== location.pathname + location.search) start();
    };
    document.addEventListener("click", onClick);
    window.addEventListener("oan-move", start);
    return () => {
      document.removeEventListener("click", onClick);
      window.removeEventListener("oan-move", start);
    };
  }, []);
  // A move that was stopped, or went to the same place, must not leave the sign on.
  useEffect(() => {
    if (!moving) return;
    const t = setTimeout(() => setMoving(false), 20_000);
    return () => clearTimeout(t);
  }, [moving]);
  return moving ? (
    <div className="s-moving">
      <Loader text="Opening" />
    </div>
  ) : null;
}

/** Shows that the next page is on its way. Appears only when it takes longer than a blink. */
export function RouteProgress() {
  return (
    <Suspense fallback={null}>
      <Watch />
    </Suspense>
  );
}
