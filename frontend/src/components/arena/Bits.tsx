import Link from "next/link";
import { Chips } from "@/components/intel/Pager";
import { compareHref, money, score, type FullRow, type ModelCard, type OptionCounts, type Row, type Status, type TierId, type Track } from "@/lib/arena";
import { day, type Search } from "@/lib/intel";

const TIERS: Record<TierId, [string, string]> = {
  independent: ["Independent", "Run by the benchmark's own team or by a third party"],
  collected: ["Collected", "Published by a named source and copied by Epoch AI"],
  community: ["Community", "Reported in papers or handed in by others, not checked by us"],
  official: ["Claimed", "The model maker's own claim, not checked by anyone else"],
  estimated: ["Estimated", "Worked out from other results, not a measurement"],
};

/** How far a result can be trusted. The mark is filled for measured results and hollow for claims. */
export function Tier({ id }: { id: TierId }) {
  return (
    <span className={`ar-tier ar-tier-${id}`} title={TIERS[id][1]}>
      {TIERS[id][0]}
    </span>
  );
}

export function NotEvaluated({ children }: { children?: React.ReactNode }) {
  return (
    <div className="ar-none">
      <strong>NOT EVALUATED</strong>
      {children && <p>{children}</p>}
    </div>
  );
}

export function StatusLine({ status, benchmarks, models }: { status: Status; benchmarks: number; models: number }) {
  if (status === "not-evaluated") return <span className="ar-tier ar-tier-official">Not evaluated</span>;
  return (
    <span className="s-muted">
      {benchmarks} {benchmarks === 1 ? "test" : "tests"} · {models.toLocaleString("en-GB")} models
    </span>
  );
}

const TABS: [string, string][] = [["/arena", "Rankings"], ["/models", "Models"], ["/benchmarks", "Benchmarks"], ["/compare/models", "Compare"], ["/arena/speed", "Speed"]];

export function ArenaTabs({ here }: { here: string }) {
  return (
    <nav className="s-viewtabs" aria-label="Model Arena">
      {TABS.map(([href, label]) => (
        <Link key={href} href={href} className={here === href ? "is-on" : ""} aria-current={here === href ? "page" : undefined}>
          {label}
        </Link>
      ))}
    </nav>
  );
}

/** The settings a result was made with, in one line. */
export function setupText(r: Pick<Row, "setup">) {
  return Object.entries(r.setup || {})
    .map(([k, v]) => (k === "agent" ? String(v) : k === "effort" ? `${v} effort` : k === "shots" ? `${v}${/shot/i.test(String(v)) ? "" : "-shot"}` : `${k} ${v}`))
    .join(" · ");
}

export function Model({ m, sub }: { m: Pick<ModelCard, "slug" | "name" | "maker">; sub?: string }) {
  return (
    <div className="ar-name">
      <Link className="s-link" href={`/models/${m.slug}`}>
        {m.name}
      </Link>
      <div className="s-muted">{[m.maker, sub].filter(Boolean).join(" · ")}</div>
    </div>
  );
}

const span = (r: Row, unit: string) => (r.lo != null && r.hi != null ? `${score(r.lo, unit)} to ${score(r.hi, unit)}` : null);

export function Score({ r, unit }: { r: Row; unit: string }) {
  const range = span(r, unit);
  return (
    <>
      <strong className="ar-num">{score(r.score, unit)}</strong>
      {range && (
        <div className="s-muted ar-num" title="The true value is probably in this range (95%)">
          {range}
        </div>
      )}
    </>
  );
}

export function Source({ r, fallback }: { r: Row; fallback: string }) {
  const name = r.origin && r.origin.length < 60 ? r.origin : fallback;
  return r.url ? (
    <a className="s-link" href={r.url} target="_blank" rel="noopener noreferrer nofollow">
      {name}
    </a>
  ) : (
    <>{name}</>
  );
}

/** The results of one test by one source. */
export function ResultTable({ rows, track }: { rows: FullRow[]; track: Track }) {
  const costs = rows.some((r) => r.cost != null);
  return (
    <div className="s-itable-wrap">
      <table className="s-itable">
        <thead>
          <tr>
            <th>Place</th>
            <th>Model</th>
            <th>
              {track.metric} {track.better === "low" ? "(lower is better)" : ""}
            </th>
            {costs && <th>Cost</th>}
            <th>Evidence</th>
            <th>Source</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((r, i) => (
            <tr key={i}>
              <td className="ar-num">{track.ranked ? (r.rank ?? "—") : "—"}</td>
              <td>
                <Model m={r.model} sub={setupText(r)} />
                {r.trained_on_test && <div className="s-muted">Trained on this test, so it gets no place</div>}
              </td>
              <td>
                <Score r={r} unit={track.unit} />
              </td>
              {costs && <td className="ar-num">{r.cost != null ? money(r.cost) : "—"}</td>}
              <td>
                <Tier id={r.tier} />
              </td>
              <td>
                <Source r={r} fallback={track.source_name} />
                {r.date && <div className="s-muted">{day(r.date)}</div>}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

/** Filters on models, shared by every list of the arena. */
export function ModelFilters({ base, params, makers, counts }: { base: string; params: Search; makers: string[]; counts?: OptionCounts }) {
  const year = new Date().getFullYear();
  const left = (name: string, options: [string, string][]) => options.map(([v, l]): [string, string, number?] => [v, l, counts?.[name] ? (counts[name][v] ?? 0) : undefined]);
  return (
    <>
      <Chips base={base} params={params} name="access" label="Weights" options={left("access", [["open", "Open"], ["closed", "Closed"]])} />
      <Chips base={base} params={params} name="since" label="Released" options={left("since", [[`${year}`, `${year}`], [`${year - 1}`, `Since ${year - 1}`], [`${year - 2}`, `Since ${year - 2}`]])} />
      <Chips base={base} params={params} name="max_price" label="Price" options={left("max_price", [["1", "Up to $1"], ["5", "Up to $5"], ["15", "Up to $15"]])} />
      <Chips base={base} params={params} name="max_params" label="Size" options={left("max_params", [["4", "Up to 4 billion"], ["10", "Up to 10 billion"], ["35", "Up to 35 billion"], ["100", "Up to 100 billion"]])} />
      {makers.length > 1 && <Chips base={base} params={params} name="maker" label="Maker" options={left("maker", makers.map((m) => [m, m]))} />}
    </>
  );
}
export const MODEL_FILTERS = ["access", "since", "max_price", "max_params", "maker"];

/** Scores as dots on one scale, with their margin of error. For the leaders of one test. */
export function Dots({ rows, track }: { rows: FullRow[]; track: Track }) {
  const top = rows.filter((r) => r.rank).slice(0, 12);
  if (top.length < 3 || !track.ranked) return null;
  const all = top.flatMap((r) => [r.score, r.lo ?? r.score, r.hi ?? r.score]);
  const [low, high] = [Math.min(...all), Math.max(...all)];
  const pad = (high - low || 1) * 0.06;
  const at = (v: number) => ((v - low + pad) / (high - low + 2 * pad)) * 100;
  return (
    <figure className="ar-dots">
      <ul>
        {top.map((r) => (
          <li key={r.model.slug} title={`${r.model.name}: ${score(r.score, track.unit)}${span(r, track.unit) ? ` (${span(r, track.unit)})` : ""}`}>
            <Link href={`/models/${r.model.slug}`}>{r.model.name}</Link>
            <span className="ar-lane" aria-hidden>
              {r.lo != null && r.hi != null && <i style={{ left: `${at(r.lo)}%`, width: `${at(r.hi) - at(r.lo)}%` }} />}
              <b style={{ left: `${at(r.score)}%` }} />
            </span>
            <span className="ar-num">{score(r.score, track.unit)}</span>
          </li>
        ))}
      </ul>
      <figcaption className="s-muted">
        From {score(low, track.unit)} to {score(high, track.unit)}, not from zero. {top.some((r) => r.lo != null) ? "The lines show the margin of error: where they overlap, the order may be chance. " : ""}
        {track.better === "low" ? "Lower is better." : ""}
      </figcaption>
    </figure>
  );
}

/** Average places per category for models that took exactly the same tests. */
export function Profile({ rows, models }: { rows: { category: string; tests: number; places: Record<string, number> }[]; models: { slug: string; name: string }[] }) {
  return (
    <figure className="ar-profile">
      <ul className="ar-key">
        {models.map((m, i) => (
          <li key={m.slug}>
            <Mark i={i} /> {m.name}
          </li>
        ))}
      </ul>
      <ul>
        {rows.map((r) => (
          <li key={r.category}>
            <span>
              {r.category} <small className="s-muted">{r.tests === 1 ? "1 test" : `${r.tests} tests`}</small>
            </span>
            <span className="ar-lane" style={{ height: models.length * 14 + 4 }}>
              {models.map((m, i) => (
                <span key={m.slug} className="ar-at" style={{ left: `${r.places[m.slug]}%`, top: i * 14 + 1 }} title={`${m.name}: ${r.places[m.slug]}`}>
                  <Mark i={i} />
                </span>
              ))}
            </span>
          </li>
        ))}
      </ul>
      <figcaption className="s-muted">
        The average place in the tests that all of them took: left is last, right is first among all models. The numbers of each test are in the table below.
      </figcaption>
    </figure>
  );
}

/** Six shapes, so that nothing depends on colour. */
export function Mark({ i }: { i: number }) {
  const s = [
    <circle key="0" cx="8" cy="8" r="5.5" fill="currentColor" />,
    <rect key="1" x="3" y="3" width="10" height="10" fill="var(--black)" stroke="currentColor" strokeWidth="2" />,
    <path key="2" d="M8 2.2 14 13H2z" fill="currentColor" />,
    <path key="3" d="m8 1.5 6.5 6.5L8 14.5 1.5 8z" fill="var(--black)" stroke="currentColor" strokeWidth="2" />,
    <path key="4" d="M3 3l10 10M13 3 3 13" stroke="currentColor" strokeWidth="3" />,
    <circle key="5" cx="8" cy="8" r="5" fill="var(--black)" stroke="currentColor" strokeWidth="2" />,
  ];
  return (
    <svg viewBox="0 0 16 16" width="16" height="16" aria-hidden>
      {s[i % s.length]}
    </svg>
  );
}

export function CompareLink({ ids, label = "Compare" }: { ids: string[]; label?: string }) {
  return (
    <Link className="s-btn s-btn-sm" href={compareHref(ids)} rel="nofollow">
      {label}
    </Link>
  );
}
