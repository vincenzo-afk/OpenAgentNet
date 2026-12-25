import Link from "next/link";
import { FilterDrawer } from "@/components/catalogue/FilterDrawer";
import { BASIC, FILTERS, plainValue, topicName } from "@/lib/plain";
import { heading, pageHref, toggleHref, type Facet, type Params, type SearchResult } from "@/lib/catalogue";

const SORTS = [
  ["relevance", "Best match"],
  ["popular", "Most used"],
  ["newest", "Newest"],
  ["updated", "Just updated"],
  ["name", "A to Z"],
];

function selected(params: Params, key: string): string[] {
  const v = params[key];
  return Array.isArray(v) ? v : v ? [v] : [];
}

const SHOWN = 6;
const rank = (key: string) => (BASIC.includes(key) ? BASIC.indexOf(key) : BASIC.length);

function Option({ base, params, k, o, text, count }: { base: string; params: Params; k: string; o: string; text: string; count?: number }) {
  const on = selected(params, k).includes(o);
  return (
    <li>
      <Link href={toggleHref(base, params, k, o)} className={on ? "is-on" : ""} aria-pressed={on} rel="nofollow" scroll={false}>
        <span>{text}</span>
        {count !== undefined && <small>{count.toLocaleString()}</small>}
      </Link>
    </li>
  );
}

/** Everything else in the address, so that sending one form keeps the other choices. */
function Kept({ params, except }: { params: Params; except: string[] }) {
  return Object.entries(params).flatMap(([k, v]) =>
    k === "page" || except.includes(k) ? [] : (Array.isArray(v) ? v : v ? [v] : []).map((val, i) => <input key={`${k}-${i}`} type="hidden" name={k} value={val} />),
  );
}

const MEMORY = ["8", "16", "24", "48", "80"];

/** "What fits my graphics card": a single number, where a minimum and maximum would only confuse. */
function MachineFilter({ base, params }: { base: string; params: Params }) {
  const key = "max.min_vram_gb";
  const now = selected(params, key)[0] || "";
  const set = (gb: string) => {
    const rest: Params = { ...params, [key]: undefined };
    return now === gb ? toggleHref(base, params, key, gb) : toggleHref(base, rest, key, gb);
  };
  return (
    <details className="s-facet s-facet-range" open>
      <summary>Fits my graphics card</summary>
      <ul className="s-mem">
        {MEMORY.map((gb) => (
          <li key={gb}>
            <Link href={set(gb)} className={now === gb ? "is-on" : ""} aria-pressed={now === gb} rel="nofollow" scroll={false}>
              {gb} GB
            </Link>
          </li>
        ))}
      </ul>
      <form method="get" action={base} key={now}>
        <Kept params={params} except={[key, "min.min_vram_gb"]} />
        <div>
          <input name={key} defaultValue={now} type="number" min="1" step="any" placeholder="Other, in GB" aria-label="Graphics card memory in GB" />
          <button type="submit">Apply</button>
        </div>
      </form>
      <p className="s-note">
        The memory of your graphics card. The numbers are our estimate for compressed (4-bit) versions. Not sure?{" "}
        <Link href="/hardware" className="s-link">
          Check your computer
        </Link>
        .
      </p>
    </details>
  );
}

/**
 * Filters for one category, as plain links: they work without JavaScript, every
 * combination is a shareable URL, and crawlers can follow them. Yes/no filters
 * share one group, and groups that could not narrow anything down are left out.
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
  const active = Object.keys(params).filter((k) => /^(f|min|max)\./.test(k)).reduce((n, k) => n + selected(params, k).length, 0);
  const usable = (f: Facet, options: string[]) => {
    const c = counts?.[f.key] || {};
    // Hide options no result has, unless the user selected them.
    return counts ? options.filter((o) => selected(params, `f.${f.key}`).includes(o) || (c[o] || 0) > 0) : options;
  };
  const yes = facets.filter((f) => f.type === "bool" && usable(f, ["true"]).length);
  const lists = facets
    .filter((f) => f.type !== "bool" && f.type !== "range")
    .map((f) => ({ f, options: usable(f, f.options || []) }))
    .filter(({ f, options }) => selected(params, `f.${f.key}`).length || options.some((o) => o !== "unknown"));
  const ranges = facets.filter((f) => f.type === "range");
  const numbers = ranges.filter((f) => f.key !== "min_vram_gb");
  // The few questions most people ask come first, in a fixed order; the rest waits in "More filters".
  const groups = [...lists].sort((x, y) => rank(x.f.key) - rank(y.f.key));
  const isBasic = (g: (typeof lists)[number]) => BASIC.includes(g.f.key);
  const rest = groups.filter((g) => !isBasic(g));
  const chosen = (f: Facet) => [`f.${f.key}`, `min.${f.key}`, `max.${f.key}`].some((k) => selected(params, k).length > 0);
  const deeper = [...rest.map((g) => g.f), ...yes, ...numbers].some(chosen);

  const group = ({ f, options }: (typeof lists)[number], open: boolean) => {
    const key = `f.${f.key}`;
    const c = counts?.[f.key] || {};
    // "Not stated" is not an answer to the question, so it goes last.
    const sorted = [...options].sort((x, y) => Number(x === "unknown") - Number(y === "unknown") || (counts ? (c[y] || 0) - (c[x] || 0) : 0));
    const item = (o: string) => (
      <Option
        key={o}
        base={base}
        params={params}
        k={key}
        o={o}
        text={o === "unknown" ? "Not stated" : plainValue(f.key, o) ?? heading(o)}
        count={counts ? c[o] || 0 : undefined}
      />
    );
    const more = sorted.slice(SHOWN);
    return (
      <details key={f.key} className="s-facet" open={open || selected(params, key).length > 0}>
        <summary>{FILTERS[f.key]?.label ?? f.label}</summary>
        {FILTERS[f.key]?.help && <p className="s-note">{FILTERS[f.key].help}</p>}
        <ul>{sorted.slice(0, SHOWN).map(item)}</ul>
        {more.length > 0 && (
          <details className="s-facet-rest" open={more.some((o) => selected(params, key).includes(o))}>
            <summary>{more.length} more</summary>
            <ul>{more.map(item)}</ul>
          </details>
        )}
      </details>
    );
  };
  return (
    <FilterDrawer
      active={active}
      clear={
        <Link href={base} className="s-link" rel="nofollow" scroll={false}>
          Clear filters
        </Link>
      }
    >
      {groups.filter(isBasic).map((g, i) => group(g, i < 3))}
      {ranges.some((f) => f.key === "min_vram_gb") && <MachineFilter base={base} params={params} />}
      {(rest.length > 0 || yes.length > 0 || numbers.length > 0) && (
        <details className="s-facet-all" open={deeper}>
          <summary>More filters</summary>
          {rest.map((g) => group(g, false))}
      {yes.length > 0 && (
        <details className="s-facet" open={yes.some((f) => selected(params, `f.${f.key}`).length > 0)}>
          <summary>What it can do</summary>
          <ul>
            {yes.map((f) => (
              <Option key={f.key} base={base} params={params} k={`f.${f.key}`} o="true" text={FILTERS[f.key]?.label ?? f.label} count={counts ? counts[f.key]?.true || 0 : undefined} />
            ))}
          </ul>
        </details>
      )}
      {numbers.length > 0 && (
        <details className="s-facet s-facet-range" open={numbers.some((f) => selected(params, `min.${f.key}`)[0] || selected(params, `max.${f.key}`)[0])}>
          <summary>Numbers</summary>
          {/* One form for all of them, so that applying one never drops what was typed in another. */}
          <form method="get" action={base} key={JSON.stringify(params)}>
            <Kept params={params} except={numbers.flatMap((f) => [`min.${f.key}`, `max.${f.key}`])} />
            {numbers.map((f) => (
              <fieldset key={f.key}>
                <legend>
                  {FILTERS[f.key]?.label ?? f.label}
                  {f.unit && ` (${f.unit})`}
                </legend>
                <div>
                  <input name={`min.${f.key}`} defaultValue={selected(params, `min.${f.key}`)[0] || ""} type="number" min="0" step="any" placeholder="from" aria-label={`${f.label} minimum`} />
                  <span>–</span>
                  <input name={`max.${f.key}`} defaultValue={selected(params, `max.${f.key}`)[0] || ""} type="number" min="0" step="any" placeholder="to" aria-label={`${f.label} maximum`} />
                </div>
              </fieldset>
            ))}
            <button type="submit">Apply</button>
          </form>
        </details>
      )}
        </details>
      )}
    </FilterDrawer>
  );
}

export function SortBar({ base, params, total }: { base: string; params: Params; total: number }) {
  const current = selected(params, "sort")[0] || "relevance";
  return (
    <div className="s-sortbar">
      <p className="s-count">{total.toLocaleString("en-GB")} {total === 1 ? "result" : "results"}, and more as you scroll</p>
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
  const name = (k: string) => (k === "min_vram_gb" ? "Graphics card memory (GB)" : FILTERS[k]?.label ?? heading(k)).replace(/\?$/, "");
  const parts: string[] = [];
  for (const [k, vs] of Object.entries(query.filters))
    parts.push(vs.every((v) => v === true) ? name(k) : `${name(k)}: ${vs.map((v) => plainValue(k, String(v)) ?? heading(String(v))).join(" or ")}`);
  for (const [k, [lo, hi]] of Object.entries(query.ranges))
    parts.push(`${name(k)}: ${lo != null && hi != null ? `${lo} to ${hi}` : lo != null ? `${lo} or more` : `up to ${hi}`}`);
  if (!query.category && parts.length === 0) return null;
  return (
    <p className="s-interp">
      {result.relaxed ? (
        <>Nothing fits everything you asked for, so these mention your words instead.</>
      ) : (
        <>
          Showing{" "}
          {query.category ? (
            <Link href={`/explore/${query.category}`}>
              <b>{topicName(query.category)}</b>
            </Link>
          ) : (
            "results"
          )}
          {query.text && <> for “{query.text}”</>}
          {parts.length > 0 && <> · {parts.join(" · ")}</>}.{" "}
          {result.exact_total !== undefined && result.exact_total < result.total && (
            <>
              {result.exact_total} {result.exact_total === 1 ? "fits" : "fit"} everything you asked for; the rest mention your words.{" "}
            </>
          )}
          <Link href={`${base}?q=${encodeURIComponent(q)}&understand=false`} rel="nofollow">
            Not what you meant? Search only your exact words
          </Link>
        </>
      )}
    </p>
  );
}
