"use client";

import { ReactNode } from "react";
import { API_BASE_URL } from "@/lib/hub";

/**
 * Reports which search result was opened (slug and query only, no identifiers).
 * Feeds the catalogue's search click-through metric and the "Trending" shelf.
 */
export function ClickTracker({ q, children }: { q: string; children: ReactNode }) {
  const onClick = (e: React.MouseEvent) => {
    const a = (e.target as HTMLElement).closest("a[href^='/r/']");
    if (!a) return;
    const slug = a.getAttribute("href")!.slice(3).split(/[?#]/)[0];
    // keepalive lets the request finish while the browser navigates to the listing.
    void fetch(`${API_BASE_URL}/catalogue/events/click`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ slug, q: q || null }),
      keepalive: true,
    }).catch(() => {});
  };
  return <div onClickCapture={onClick}>{children}</div>;
}
