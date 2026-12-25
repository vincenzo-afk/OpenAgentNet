import Link from "next/link";
import type { ReactNode } from "react";
import { FilterDrawer } from "@/components/catalogue/FilterDrawer";
import type { Search } from "@/lib/intel";

function href(base: string, params: Search, set: Record<string, string | undefined>) {
  const out = new URLSearchParams();
  for (const [k, v] of Object.entries(params)) {
    const first = Array.isArray(v) ? v[0] : v;
    if (first && !(k in set)) out.set(k, first);
  }
  for (const [k, v] of Object.entries(set)) if (v) out.set(k, v);
  const s = out.toString();
  return s ? `${base}?${s}` : base;
}

const one = (v: string | string[] | undefined) => (Array.isArray(v) ? v[0] : v) || "";
const SHOWN = 8; // longer lists fold the rest away

/**
 * Links that change one query parameter and keep the rest (shareable filter URLs).
 * "list" is a labelled group for the filter column, "tabs" splits a page into views, "sort" goes in the results bar.
 */
export function Chips({
  base,
  params,
  name,
  label,
  options,
  allLabel = "All",
  look = "list",
}: {
  base: string;
  params: Search;
  name: string;
  label: string;
  /** Value, name and, where known, how many results it would leave. */
  options: [string, string, number?][];
  allLabel?: string | null;
  look?: "list" | "tabs" | "sort";
}) {
  const cur = one(params[name]);
  const link = ([v, l, n]: [string, string, number?]) => (
    <Link
      key={v}
      href={href(base, params, { [name]: v || undefined, page: undefined })}
      className={cur === v ? (v ? "is-on" : "is-on is-any") : ""}
      aria-current={cur === v ? "true" : undefined}
      scroll={false}
      rel={v ? "nofollow" : undefined}
    >
      {l}
      {n !== undefined && <small>{n.toLocaleString("en-GB")}</small>}
    </Link>
  );
  const all: [string, string, number?][] = allLabel === null ? options : [["", allLabel], ...options.filter(([v, , n]) => n !== 0 || v === cur)];
  if (look === "list" && all.length < 2) return null;
  if (look !== "list")
    return (
      <nav className={look === "tabs" ? "s-viewtabs" : undefined} aria-label={label}>
        {all.map(link)}
      </nav>
    );
  const fold = all.length > SHOWN + 3;
  const rest = fold ? all.slice(SHOWN) : [];
  return (
    <details className="s-fgroup" open>
      <summary>{label}</summary>
      <nav aria-label={label}>
        {(fold ? all.slice(0, SHOWN) : all).map(link)}
        {fold && (
          <details className="s-fmore" open={rest.some(([v]) => v === cur)}>
            <summary>{rest.length} more</summary>
            {rest.map(link)}
          </details>
        )}
      </nav>
    </details>
  );
}

/** Filters in their own column beside the results; on phones they fold behind one button. */
export function Browse({
  base,
  params,
  names,
  keep = [],
  filters,
  children,
}: {
  base: string;
  params: Search;
  /** The parameters the filters set: they are counted and removed by "Clear filters". */
  names: string[];
  /** Parameters that stay when the filters are cleared. */
  keep?: string[];
  filters: ReactNode;
  children: ReactNode;
}) {
  const kept = Object.fromEntries(Object.entries(params).filter(([k]) => keep.includes(k)));
  return (
    <div className="s-browse">
      <FilterDrawer
        active={names.filter((k) => one(params[k])).length}
        clear={
          <Link href={href(base, kept, {})} className="s-link s-fclear" scroll={false}>
            Clear filters
          </Link>
        }
      >
        {filters}
      </FilterDrawer>
      <section className="s-results" aria-label="Results">
        {children}
      </section>
    </div>
  );
}

/** The line between the filters and the list: how much there is, and in which order. */
export function ResultsBar({ total, noun, children }: { total: number; noun: string; children?: ReactNode }) {
  return (
    <div className="s-sortbar">
      <p className="s-count">
        <strong>{total.toLocaleString("en-GB")}</strong> {noun}
      </p>
      {children}
    </div>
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
  const q = one(params.q);
  return (
    <form action={base} className="s-inline-form s-intel-search" role="search">
      <input name="q" defaultValue={q} placeholder={placeholder} aria-label="Search" />
      {keep.map((k) => {
        const v = one(params[k]);
        return v ? <input key={k} type="hidden" name={k} value={v} /> : null;
      })}
      <button className="s-btn s-btn-sm">Search</button>
    </form>
  );
}
