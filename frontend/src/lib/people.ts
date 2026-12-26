"use client";

import { useEffect, useState } from "react";
import { API_BASE_URL } from "@/lib/hub";
import type { Person } from "@/lib/profiles";

/** People whose names are like what is being typed, from the first letter on. Without letters, the newest. */
export function usePeople(typed: string) {
  const q = typed.trim().toLowerCase().replace(/^@/, "");
  const [found, setFound] = useState<Person[]>();
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    const stop = new AbortController();
    const wait = setTimeout(() => {
      fetch(`${API_BASE_URL}/profiles?q=${encodeURIComponent(q)}`, { signal: stop.signal })
        .then(async (r) => {
          if (!r.ok) throw new Error();
          setFound((await r.json()).items);
          setFailed(false);
        })
        .catch(() => !stop.signal.aborted && setFailed(true));
    }, q ? 150 : 0);
    return () => {
      clearTimeout(wait);
      stop.abort();
    };
  }, [q]);
  return { q, found, failed };
}
