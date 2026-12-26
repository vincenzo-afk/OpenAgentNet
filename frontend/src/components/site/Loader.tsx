"use client";

import { usePathname, useSearchParams } from "next/navigation";
import { Suspense, useEffect, useState } from "react";

import { Logo } from "@/components/site/Logo";

/**
 * Our own loading sign: the mark turns while its three agents light up one after another.
 * CSS only, and still when the visitor asked for less motion.
 */
export function Loader({ text = "Loading", big = false }: { text?: string; big?: boolean }) {
  return (
    <span className={big ? "s-loader is-big" : "s-loader"} role="status">
      <Logo busy />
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

/**
 * The outline of the entries that come next, drawn inside the list itself so they
 * take the very places the real ones will have. Say what is loading beside it.
 */
export function Skeletons({ cards, n = cards ? 6 : 4 }: { cards: boolean; n?: number }) {
  return Array.from({ length: n }, (_, i) => {
    const style = { animationDelay: `${i * 120}ms` };
    return cards ? (
      <div key={`ghost-${i}`} className="s-res s-bones" style={style} aria-hidden>
        <div className="s-res-title">
          <span className="s-res-logo" />
          <div>
            <b />
            <b />
          </div>
        </div>
        <b />
        <b />
        <b />
        <div className="s-res-foot">
          <b />
          <b />
        </div>
      </div>
    ) : (
      <li key={`ghost-${i}`} className="s-feed-item s-bones" style={style} aria-hidden>
        <b />
        <b />
        <b />
        <b />
      </li>
    );
  });
}

/** A whole list, and the filters beside it, that are still on their way. */
export function ListBones() {
  return (
    <div className="s-res-grid" role="status">
      <span className="sr-only">Loading</span>
      <Skeletons cards n={9} />
    </div>
  );
}
export function FilterBones() {
  return (
    <div className="s-filterbox s-filter-bones" aria-hidden>
      {[60, 85, 70, 80, 45, 75, 65].map((w, i) => (
        <b key={i} style={{ width: `${w}%`, animationDelay: `${i * 90}ms` }} />
      ))}
    </div>
  );
}

/** For moves made by code (a search, a form), which leave no link click to notice. */
export const announceMove = () => window.dispatchEvent(new Event("iap-move"));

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
    window.addEventListener("iap-move", start);
    return () => {
      document.removeEventListener("click", onClick);
      window.removeEventListener("iap-move", start);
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
