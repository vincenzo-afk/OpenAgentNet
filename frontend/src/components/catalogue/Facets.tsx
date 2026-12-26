import Link from "next/link";
import type { ReactNode } from "react";
import { FilterDrawer } from "@/components/catalogue/FilterDrawer";
import { BASIC, FILTERS, plainValue, topicName } from "@/lib/plain";
import { heading, pageHref, toggleHref, type Facet, type Params, type SearchResult } from "@/lib/catalogue";
import { sourceName } from "@/lib/sources";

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
const LONGEST = 40; // a list of three hundred languages helps nobody: the rest is found by searching

let tongues: Intl.DisplayNames | undefined;
/** The words for one option, as people would say them. */
function optionName(key: string, value: string, category?: string): string {
  if (value === "unknown") return "Not stated";
  if (key === "source") return sourceName(value);
  if (key === "languages" && category === "datasets" && /^[a-z]{2,3}$/.test(value)) {
    tongues ??= new Intl.DisplayNames(["en"], { type: "language" });
    return tongues.of(value) ?? value;
  }
  return plainValue(key, value) ?? heading(value);
}
const rank = (key: string) => (BASIC.includes(key) ? BASIC.indexOf(key) : BASIC.length);

function Option({ base, params, k, o, text, count }: { base: string; params: Params; k: string; o: string; text: string; count?: number }) {
  const on = selected(params, k).includes(o);
  return (
    <li>
      <Link href={toggleHref(base, params, k, o)} className={on ? "is-on" : ""} aria-pressed={on} rel="nofollow" scroll={false}>
        <span>{text}</span>
        {count !== undefined && <small>{count.toLocaleString("en-GB")}</small>}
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

/** Sizes people ask for, so that nobody has to guess two numbers. */
const SIZES: [string, string, string][] = [["", "4", "Up to 4"], ["4", "15", "4 to 15"], ["15", "70", "15 to 70"], ["70", "", "Over 70"]];

function SizeFilter({ base, params, stated }: { base: string; params: Params; stated?: number }) {
  const [lo, hi] = ["min.parameters_b", "max.parameters_b"];
  const now = [selected(params, lo)[0] || "", selected(params, hi)[0] || ""];
  const href = (from: string, to: string) => {
    const on = now[0] === from && now[1] === to;
    return pageHref(base, { ...params, [lo]: on || !from ? undefined : from, [hi]: on || !to ? undefined : to }, 1);
  };
  return (
    <details className="s-facet s-facet-range" open>
      <summary>Model size</summary>
      <ul className="s-mem">
        {SIZES.map(([from, to, text]) => {
          const on = now[0] === from && now[1] === to;
          return (
            <li key={text}>
              <Link href={href(from, to)} className={on ? "is-on" : ""} aria-pressed={on} rel="nofollow" scroll={false}>
                {text}
              </Link>
            </li>
          );
        })}
      </ul>
      <p className="s-note">
        In billions of parameters. Bigger models are usually more capable and need more memory.
        {stated !== undefined && ` ${stated.toLocaleString("en-GB")} models state their size.`}
      </p>
    </details>
  );
}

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
 * share one group, and groups that could not narrow anything down are left out:
 * an option that every result has, or none, is not a choice.
 */
export function FacetPanel({
  base,
  facets,
  params,
  counts,
  total,
  category,
  children,
}: {
  base: string;
  facets: Facet[];
  params: Params;
  counts?: SearchResult["facets"];
  /** How many results there are now. */
  total?: number;
  category?: string;
  /** Shown above the filters. */
  children?: ReactNode;
}) {
  const active = Object.keys(params).filter((k) => /^(f|min|max)\./.test(k)).reduce((n, k) => n + selected(params, k).length, 0);
  const usable = (f: Facet, options: string[]) => {
    const c = counts?.[f.key] || {};
    const chosen = selected(params, `f.${f.key}`);
    if (!counts) return options;
    // Filters without a fixed list, such as languages, take their options from the results.
    const known = options.length ? options : Object.keys(c).sort((x, y) => c[y] - c[x]).slice(0, LONGEST);
    return [...new Set([...known, ...chosen])].filter((o) => chosen.includes(o) || ((c[o] || 0) > 0 && (chosen.length > 0 || c[o] !== total)));
  };
  const yes = facets.filter((f) => f.type === "bool" && usable(f, ["true"]).length);
  const lists = facets
    .filter((f) => f.type !== "bool" && f.type !== "range")
    .map((f) => ({ f, options: usable(f, f.options || []) }))
    .filter(({ f, options }) => selected(params, `f.${f.key}`).length || options.some((o) => o !== "unknown"));
  const ranges = facets.filter((f) => f.type === "range");
  const stated = (f: Facet) => counts?.[f.key]?.stated;
  const numbers = ranges.filter((f) => !["min_vram_gb", "parameters_b"].includes(f.key) && (stated(f) !== 0 || [`min.${f.key}`, `max.${f.key}`].some((k) => selected(params, k).length)));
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
        text={optionName(f.key, o, category)}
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
        <Link href={clearHref(base, params)} className="s-link" rel="nofollow" scroll={false}>
          Clear filters
        </Link>
      }
    >
      {children}
      {groups.filter(isBasic).map((g, i) => group(g, i < 3))}
      {ranges.some((f) => f.key === "parameters_b") && <SizeFilter base={base} params={params} stated={counts?.parameters_b?.stated} />}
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
                  {stated(f) !== undefined && <small> · {stated(f)!.toLocaleString("en-GB")} state it</small>}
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

const isFilter = (k: string) => /^(f|min|max)\./.test(k);

/** Without the filters, but with the search, the topic and the order. */
function clearHref(base: string, params: Params): string {
  return pageHref(base, Object.fromEntries(Object.entries(params).filter(([k]) => !isFilter(k))), 1);
}

/** What is switched on, right above the results. Each choice is a link that takes only itself away. */
export function ActiveFilters({ base, params, category }: { base: string; params: Params; category?: string }) {
  const name = (k: string) => (FILTERS[k]?.label ?? heading(k)).replace(/\?$/, "");
  const on: { key: string; text: string; href: string }[] = [];
  for (const k of Object.keys(params).filter(isFilter)) {
    const [kind, key] = [k.slice(0, k.indexOf(".")), k.slice(k.indexOf(".") + 1)];
    if (kind === "max" && selected(params, `min.${key}`).length) continue; // shown together with its other end
    if (kind !== "f") {
      const [lo, hi] = [selected(params, `min.${key}`)[0], selected(params, `max.${key}`)[0]];
      if (!lo && !hi) continue;
      const what = key === "min_vram_gb" ? "Graphics card memory" : name(key);
      const unit = key === "min_vram_gb" ? " GB" : key === "parameters_b" ? " billion" : "";
      on.push({ key: k, text: `${what}: ${lo && hi ? `${lo} to ${hi}` : lo ? `${lo} or more` : `up to ${hi}`}${unit}`, href: pageHref(base, { ...params, [`min.${key}`]: undefined, [`max.${key}`]: undefined }, 1) });
    } else for (const v of selected(params, k)) on.push({ key: `${k}=${v}`, text: v === "true" ? name(key) : `${name(key)}: ${optionName(key, v, category)}`, href: toggleHref(base, params, k, v) });
  }
  if (!on.length) return null;
  return (
    <ul className="s-active" aria-label="Your choices">
      {on.map((x) => (
        <li key={x.key}>
          <Link href={x.href} rel="nofollow" scroll={false} aria-label={`Remove ${x.text}`}>
            {x.text} <span aria-hidden>×</span>
          </Link>
        </li>
      ))}
      {on.length > 1 && (
        <li>
          <Link href={clearHref(base, params)} rel="nofollow" scroll={false} className="is-clear">
            Clear all
          </Link>
        </li>
      )}
    </ul>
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
export function Interpretation({ result, base, q, params }: { result: SearchResult; base: string; q: string; params: Params }) {
  const { query } = result;
  const name = (k: string) => (k === "min_vram_gb" ? "Graphics card memory (GB)" : FILTERS[k]?.label ?? heading(k)).replace(/\?$/, "");
  const parts: string[] = [];
  // What the visitor chose is shown above the results already; this is only what was read from the words.
  for (const [k, vs] of Object.entries(query.filters).filter(([k]) => !selected(params, `f.${k}`).length))
    parts.push(vs.every((v) => v === true) ? name(k) : `${name(k)}: ${vs.map((v) => optionName(k, String(v), query.category ?? undefined)).join(" or ")}`);
  for (const [k, [lo, hi]] of Object.entries(query.ranges).filter(([k]) => ![`min.${k}`, `max.${k}`].some((x) => selected(params, x).length)))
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
          <Link href={pageHref(base, { ...params, q, understand: "false" }, 1)} rel="nofollow">
            Not what you meant? Search only your exact words
          </Link>
        </>
      )}
    </p>
  );
}
