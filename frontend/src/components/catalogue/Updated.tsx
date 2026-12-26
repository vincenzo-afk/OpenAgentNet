"use client";

import { useEffect, useState } from "react";
import type { News } from "@/lib/catalogue";

/** "Updated 12 minutes ago · 1,240 new today". Counted in the browser, because the page itself may be some minutes old. */
export function Updated({ news }: { news?: News | null }) {
  const [now, setNow] = useState<number | null>(null);
  useEffect(() => {
    setNow(Date.now());
    const t = setInterval(() => setNow(Date.now()), 60_000);
    return () => clearInterval(t);
  }, []);
  if (!news?.updated_at) return null;
  const minutes = now === null ? null : Math.max(0, Math.round((now - Date.parse(news.updated_at)) / 60_000));
  const ago =
    minutes === null
      ? "today"
      : minutes < 2
        ? "just now"
        : minutes < 100
          ? `${minutes} minutes ago`
          : minutes < 2880
            ? `${Math.round(minutes / 60)} hours ago`
            : `${Math.round(minutes / 1440)} days ago`;
  return (
    <p className="s-updated">
      <i aria-hidden /> Updated {ago}
      {news.today > 0 && <> · {news.today.toLocaleString("en-GB")} new today</>}
    </p>
  );
}
