import Link from "next/link";
import type { ReactNode } from "react";
import type { Search } from "@/lib/intel";

function href(base: string, params: Search, set: Record<string, string | undefined>) {
  const out = new URLSearchParams();
  for (const [k, v] of Object.entries(params)) {
    const one = Array.isArray(v) ? v[0] : v;
    if (one && !(k in set)) out.set(k, one);
  }
  for (const [k, v] of Object.entries(set)) if (v) out.set(k, v);
  const s = out.toString();
  return s ? `${base}?${s}` : base;
}

/** Links that change one query parameter and keep the rest (shareable filter URLs). */
export function Chips({
  base,
  params,
  name,
  options,
  allLabel = "All",
}: {
  base: string;
  params: Search;
  name: string;
  options: [string, string][];
  allLabel?: string | null;
}) {
  const cur = (Array.isArray(params[name]) ? params[name]?.[0] : params[name]) || "";
  return (
    <nav className="s-chips" aria-label={name}>
      {allLabel !== null && (
        <Link href={href(base, params, { [name]: undefined, page: undefined })} className={!cur ? "is-on" : ""} scroll={false}>
          {allLabel}
        </Link>
      )}
      {options.map(([v, l]) => (
        <Link key={v} href={href(base, params, { [name]: v, page: undefined })} className={cur === v ? "is-on" : ""} scroll={false} rel="nofollow">
          {l}
        </Link>
      ))}
    </nav>
  );
}

/** Rows of choices most people do not need, folded behind one line until one is in use. */
export function MoreFilters({ label = "More filters", active, children }: { label?: string; active: number; children: ReactNode }) {
  return (
    <details className="s-more-filters" open={active > 0}>
      <summary>
        {label}
        {active > 0 && ` (${active})`}
      </summary>
      <div>{children}</div>
    </details>
  );
}

export function Pager({ base, params, page, pages }: { base: string; params: Search; page: number; pages: number }) {
  if (pages <= 1) return null;
  return (
    <nav className="s-pages" aria-label="Pages">
      {page > 1 && (
        <Link href={href(base, params, { page: String(page - 1) })} rel="prev">
          ← Prev
        </Link>
      )}
      <span className="s-muted">
        Page {page} of {pages}
      </span>
      {page < pages && (
        <Link href={href(base, params, { page: String(page + 1) })} rel="next">
          Next →
        </Link>
      )}
    </nav>
  );
}

export function SearchForm({ base, params, placeholder, keep = [] }: { base: string; params: Search; placeholder: string; keep?: string[] }) {
  const q = (Array.isArray(params.q) ? params.q[0] : params.q) || "";
  return (
    <form action={base} className="s-inline-form s-intel-search" role="search">
      <input name="q" defaultValue={q} placeholder={placeholder} aria-label="Search" />
      {keep.map((k) => {
        const v = Array.isArray(params[k]) ? params[k]?.[0] : params[k];
        return v ? <input key={k} type="hidden" name={k} value={v} /> : null;
      })}
      <button className="s-btn s-btn-sm">Search</button>
    </form>
  );
}
