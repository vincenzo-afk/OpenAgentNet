import Link from "next/link";
import { label, pageHref, toggleHref, type Facet, type Params, type SearchResult } from "@/lib/catalogue";

const SORTS = [
  ["relevance", "Relevance"],
  ["popular", "Popular"],
  ["newest", "Recently added"],
  ["updated", "Recently updated"],
  ["name", "Name"],
];

function selected(params: Params, key: string): string[] {
  const v = params[key];
  return Array.isArray(v) ? v : v ? [v] : [];
}

/**
 * Filters for one category, as plain links: they work without JavaScript, every
 * combination is a shareable URL, and crawlers can follow them.
 */
export function FacetPanel({
  base,
  facets,
  params,
  counts,
}: {
  base: string;
  facets: Facet[];
  params: Params;
  counts?: SearchResult["facets"];
}) {
  return (
    <aside className="s-facets" aria-label="Filters">
      {facets.map((f) => {
        const key = `f.${f.key}`;
        const on = selected(params, key);
        if (f.type === "range") {
          const min = selected(params, `min.${f.key}`)[0] || "";
          const max = selected(params, `max.${f.key}`)[0] || "";
          return (
            <form key={f.key} method="get" action={base} className="s-facet s-facet-range">
              <h4>
                {f.label}
                {f.unit && <small> ({f.unit})</small>}
              </h4>
              {Object.entries(params).map(([k, v]) =>
                k === `min.${f.key}` || k === `max.${f.key}` || k === "page"
                  ? null
                  : (Array.isArray(v) ? v : v ? [v] : []).map((val, i) => (
                      <input key={`${k}-${i}`} type="hidden" name={k} value={val} />
                    )),
              )}
              <div>
                <input name={`min.${f.key}`} defaultValue={min} inputMode="decimal" placeholder="min" aria-label={`${f.label} minimum`} />
                <span>–</span>
                <input name={`max.${f.key}`} defaultValue={max} inputMode="decimal" placeholder="max" aria-label={`${f.label} maximum`} />
                <button type="submit">Apply</button>
              </div>
            </form>
          );
        }
        const options = f.type === "bool" ? ["true"] : f.options || [];
        const c = counts?.[f.key] || {};
        // Hide options no result has, unless the user selected them.
        const visible = counts ? options.filter((o) => on.includes(o) || (c[o] || 0) > 0) : options;
        if (visible.length === 0) return null;
        return (
          <div key={f.key} className="s-facet">
            <h4>{f.label}</h4>
            <ul>
              {visible.map((o) => (
                <li key={o}>
                  <Link
                    href={toggleHref(base, params, key, o)}
                    className={on.includes(o) ? "is-on" : ""}
                    aria-pressed={on.includes(o)}
                    rel="nofollow"
                    scroll={false}
                  >
                    <span>{f.type === "bool" ? "Yes" : label(o)}</span>
                    {counts && <small>{c[o] || 0}</small>}
                  </Link>
                </li>
              ))}
            </ul>
          </div>
        );
      })}
    </aside>
  );
}

export function SortBar({ base, params, total }: { base: string; params: Params; total: number }) {
  const current = selected(params, "sort")[0] || "relevance";
  return (
    <div className="s-sortbar">
      <p className="s-count">{total.toLocaleString()} results</p>
      <nav aria-label="Sort">
        {SORTS.map(([value, text]) => {
          const qs = new URLSearchParams();
          for (const [k, v] of Object.entries(params))
            for (const x of Array.isArray(v) ? v : v ? [v] : []) if (k !== "sort" && k !== "page") qs.append(k, x);
          if (value !== "relevance") qs.set("sort", value);
          const href = qs.toString() ? `${base}?${qs}` : base;
          return (
            <Link key={value} href={href} className={current === value ? "is-on" : ""} rel="nofollow" scroll={false}>
              {text}
            </Link>
          );
        })}
      </nav>
    </div>
  );
}

export function Pagination({ base, params, page, pages }: { base: string; params: Params; page: number; pages: number }) {
  if (pages <= 1) return null;
  const nums = Array.from(new Set([1, page - 1, page, page + 1, pages])).filter((n) => n >= 1 && n <= pages);
  return (
    <nav className="s-pages" aria-label="Pages">
      {page > 1 && (
        <Link href={pageHref(base, params, page - 1)} rel="prev">
          ← Prev
        </Link>
      )}
      {nums.map((n, i) => (
        <span key={n}>
          {i > 0 && n - nums[i - 1] > 1 && <em>…</em>}
          <Link href={pageHref(base, params, n)} aria-current={n === page ? "page" : undefined}>
            {n}
          </Link>
        </span>
      ))}
      {page < pages && (
        <Link href={pageHref(base, params, page + 1)} rel="next">
          Next →
        </Link>
      )}
    </nav>
  );
}

/** "We read your request as…" so users can see and undo the interpretation. */
export function Interpretation({ result, base, q }: { result: SearchResult; base: string; q: string }) {
  const { query } = result;
  const parts: string[] = [];
  for (const [k, vs] of Object.entries(query.filters)) parts.push(`${k.replace(/_/g, " ")}: ${vs.map((v) => (v === true ? "yes" : String(v))).join(", ")}`);
  for (const [k, [lo, hi]] of Object.entries(query.ranges))
    parts.push(`${k.replace(/_/g, " ")} ${lo != null ? `≥ ${lo}` : ""}${lo != null && hi != null ? " and " : ""}${hi != null ? `≤ ${hi}` : ""}`);
  if (!query.category && parts.length === 0) return null;
  return (
    <p className="s-interp">
      {result.relaxed ? (
        <>Nothing matched every detail, so these results match your words instead.</>
      ) : (
        <>
          Searching{" "}
          {query.category && (
            <Link href={`/explore/${query.category}`}>
              <b>{query.category.replace(/-/g, " ")}</b>
            </Link>
          )}
          {parts.length > 0 && <> with {parts.join(" · ")}</>}
          {query.text && <> for “{query.text}”</>}.{" "}
          {result.exact_total !== undefined && result.exact_total < result.total && (
            <>
              {result.exact_total} {result.exact_total === 1 ? "listing matches" : "listings match"} every detail; the
              rest contain your words.{" "}
            </>
          )}
          <Link href={`${base}?q=${encodeURIComponent(q)}&understand=false`} rel="nofollow">
            Search the exact words instead
          </Link>
        </>
      )}
    </p>
  );
}
