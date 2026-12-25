"use client";

import { useRouter } from "next/navigation";
import { FormEvent, KeyboardEvent, useEffect, useRef, useState } from "react";
import { announceMove } from "@/components/site/Loader";
import { API_BASE_URL } from "@/lib/hub";
import { oneOf, topicName } from "@/lib/plain";

interface Suggestion {
  type: "category" | "resource";
  slug: string;
  name: string;
  resource_type?: string;
}

const EXAMPLES = [
  "remove the background from a photo",
  "transcribe a meeting",
  "sort my email",
  "translate a document",
  "learn a language",
];

/** Universal search: autocomplete while typing, natural-language requests on submit. */
export function SearchBox({
  initial = "",
  action = "/explore",
  large = false,
  examples = false,
  keep = "",
  placeholder = "What do you want to do?",
}: {
  initial?: string;
  action?: string;
  large?: boolean;
  examples?: boolean;
  /** Filters already chosen, as a query string: a new search stays inside them. */
  keep?: string;
  placeholder?: string;
}) {
  const router = useRouter();
  const [q, setQ] = useState(initial);
  const [items, setItems] = useState<Suggestion[]>([]);
  const [active, setActive] = useState(-1);
  const [open, setOpen] = useState(false);
  const timer = useRef<number>();

  useEffect(() => setQ(initial), [initial]);

  useEffect(() => {
    window.clearTimeout(timer.current);
    if (q.trim().length < 2) {
      setItems([]);
      return;
    }
    const ctrl = new AbortController();
    timer.current = window.setTimeout(async () => {
      try {
        const resp = await fetch(`${API_BASE_URL}/catalogue/suggest?q=${encodeURIComponent(q)}`, {
          signal: ctrl.signal,
        });
        if (resp.ok) setItems(((await resp.json()) as { suggestions: Suggestion[] }).suggestions);
      } catch {
        /* suggestions are optional */
      }
    }, 160);
    return () => {
      ctrl.abort();
      window.clearTimeout(timer.current);
    };
  }, [q]);

  const go = (s?: Suggestion) => {
    setOpen(false);
    announceMove();
    if (s) router.push(s.type === "category" ? `/explore/${s.slug}` : `/r/${s.slug}`);
    else {
      const qs = new URLSearchParams(keep);
      if (q.trim()) qs.set("q", q.trim());
      router.push(qs.size ? `${action}?${qs}` : action);
    }
  };

  const onSubmit = (e: FormEvent) => {
    e.preventDefault();
    go(active >= 0 ? items[active] : undefined);
  };

  const onKey = (e: KeyboardEvent<HTMLInputElement>) => {
    if (!items.length) return;
    if (e.key === "ArrowDown") {
      e.preventDefault();
      setOpen(true);
      setActive((a) => (a + 1) % items.length);
    } else if (e.key === "ArrowUp") {
      e.preventDefault();
      setActive((a) => (a <= 0 ? items.length - 1 : a - 1));
    } else if (e.key === "Escape") {
      setOpen(false);
      setActive(-1);
    }
  };

  return (
    <div className={`s-usearch ${large ? "is-large" : ""}`}>
      <form role="search" onSubmit={onSubmit} action={action}>
        {[...new URLSearchParams(keep)].map(([k, v], i) => (
          <input key={i} type="hidden" name={k} value={v} />
        ))}
        <span aria-hidden>⌕</span>
        <input
          name="q"
          value={q}
          placeholder={placeholder}
          role="combobox"
          aria-label="Describe what you need"
          aria-autocomplete="list"
          aria-expanded={open && items.length > 0}
          aria-controls="s-usearch-list"
          aria-activedescendant={active >= 0 ? `s-opt-${active}` : undefined}
          autoComplete="off"
          onChange={(e) => {
            setQ(e.target.value);
            setOpen(true);
            setActive(-1);
          }}
          onFocus={() => setOpen(true)}
          onBlur={() => window.setTimeout(() => setOpen(false), 120)}
          onKeyDown={onKey}
        />
        <button type="submit" className="s-btn">
          Search
        </button>
      </form>
      {open && items.length > 0 && (
        <ul id="s-usearch-list" role="listbox" className="s-usearch-list">
          {items.map((s, i) => (
            <li key={`${s.type}-${s.slug}`} role="option" aria-selected={i === active} id={`s-opt-${i}`}>
              <button type="button" className={i === active ? "is-on" : ""} onMouseDown={() => go(s)}>
                <span>{s.type === "category" ? topicName(s.slug) : s.name}</span>
                <small>{s.type === "category" ? "Browse all" : oneOf(s.resource_type || "")}</small>
              </button>
            </li>
          ))}
        </ul>
      )}
      {examples && (
        <div className="s-usearch-eg">
          <span>For example:</span>
          {EXAMPLES.map((e) => (
            <button key={e} type="button" onClick={() => {
                announceMove();
                router.push(`${action}?q=${encodeURIComponent(e)}`);
              }}>
              {e}
            </button>
          ))}
        </div>
      )}
    </div>
  );
}
