import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";
import { Dots, MODEL_FILTERS, ModelFilters, NotEvaluated, ResultTable, Tier } from "@/components/arena/Bits";
import { ClimbChart } from "@/components/arena/Climb";
import { CostChart } from "@/components/arena/CostChart";
import { Wheel } from "@/components/arena/Wheel";
import { Unavailable } from "@/components/catalogue/Unavailable";
import { Browse, Chips, Pager, ResultsBar, SearchForm } from "@/components/intel/Pager";
import { getBenchmark, getCosts } from "@/lib/arena";
import { day, first, pages, type Search } from "@/lib/intel";

type Props = { params: Promise<{ slug: string }>; searchParams: Promise<Search> };

export async function generateMetadata({ params }: Props): Promise<Metadata> {
  const { slug } = await params;
  const d = await getBenchmark(slug, {});
  if (!d) return { title: "Not found — InterAgent Protocol" };
  return { title: `${d.benchmark.name}: results and what it tests — InterAgent Protocol`, description: d.benchmark.about, alternates: { canonical: `/benchmarks/${slug}` } };
}

const Out = ({ href, children }: { href: string | null; children: React.ReactNode }) =>
  href ? (
    <a className="s-link" href={href} target="_blank" rel="noopener noreferrer">
      {children}
    </a>
  ) : null;

export default async function BenchmarkDetail({ params, searchParams }: Props) {
  const [{ slug }, search] = await Promise.all([params, searchParams]);
  const data = await getBenchmark(slug, search);
  if (data === undefined) return <Unavailable />;
  if (!data) notFound();
  const { benchmark: b } = data;
  const track = data.tracks.find((t) => t.id === data.track);
  const costs = track && data.has_costs ? await getCosts(track.id) : null;
  const base = `/benchmarks/${slug}`;
  const filtered = MODEL_FILTERS.some((k) => first(search[k])) || Boolean(first(search.q));
  const facts: [string, React.ReactNode][] = [
    ["Questions", b.size && b.size.toLocaleString("en-GB")],
    ["First published", b.released && day(b.released)],
    ["Licence", b.license],
    ["Paper", b.paper && <Out href={b.paper}>{b.paper_title}</Out>],
    ["Data", b.dataset && <Out href={b.dataset}>{b.dataset.replace("https://huggingface.co/datasets/", "")}</Out>],
    ["Code", b.repo && <Out href={b.repo}>{b.repo.replace("https://github.com/", "")}</Out>],
    ["Website", b.site && <Out href={b.site}>{new URL(b.site).hostname}</Out>],
    ["Facts checked", day(b.checked_at)],
  ];
  return (
    <div className="s-page">
      <nav className="s-crumbs" aria-label="Breadcrumb">
        <Link href="/arena">Arena</Link> / <Link href="/benchmarks">Benchmarks</Link> / <span>{b.name}</span>
      </nav>
      <section className="s-page-head">
        <span className="s-eyebrow">Benchmark</span>
        <h1 className="s-h1-sm">{b.name}</h1>
        <p className="s-lead">{b.about}</p>
        <ul className="s-tags">
          {b.categories.map((c) => (
            <li key={c}>
              <Link href={`/arena/${c}`}>{c.replace(/-/g, " ")}</Link>
            </li>
          ))}
        </ul>
      </section>
      <dl className="ar-facts">
        {facts.map(([k, v]) => (
          <div key={k}>
            <dt>{k}</dt>
            <dd>{v || <span className="s-muted">Unknown</span>}</dd>
          </div>
        ))}
        {b.limits && (
          <div className="ar-wide">
            <dt>Keep in mind</dt>
            <dd>{b.limits}</dd>
          </div>
        )}
      </dl>

      {!track ? (
        <NotEvaluated>We know this test, but no source of results that we may use.</NotEvaluated>
      ) : (
        <>
          <section className="s-res-section">
            <h2>Who measured it</h2>
            {data.tracks.length > 1 && (
              <>
                <p className="s-muted">These numbers were made in different ways. Compare models within one of them only.</p>
                <Chips look="tabs" base={base} params={{ ...search, track: track.id }} name="track" label="Measured by" allLabel={null} options={data.tracks.map((t) => [t.id, `${t.source_name} · ${t.tier_name}`])} />
              </>
            )}
            <p>
              <Tier id={track.tier} />{" "}
              <a className="s-link" href={track.source_url} target="_blank" rel="noopener noreferrer">
                {track.source_name}
              </a>{" "}
              · {track.metric}
              {track.better === "low" ? ", lower is better" : ", higher is better"} · licence: {track.license || "not stated"}
              {track.read_at ? ` · read ${day(track.read_at)}` : ""}
            </p>
            {track.note && <p className="s-muted">{track.note}</p>}
            {!filtered && data.page === 1 && !first(search.every) && <Dots rows={data.items} track={track} />}
          </section>
          {data.wheel && data.page === 1 && (
            <section className="s-res-section">
              <h2>Part by part</h2>
              <Wheel key={data.wheel.series.map((s) => s.slug).join()} wheels={[data.wheel]} start={4} />
            </section>
          )}
          {data.climb && !filtered && data.page === 1 && (
            <section className="s-res-section">
              <h2>Over time</h2>
              <ClimbChart key={track.id} items={[data.climb]} single />
            </section>
          )}
          {costs && (
            <section className="s-res-section">
              <h2>Score and cost</h2>
              <CostChart data={costs} />
            </section>
          )}
          <SearchForm base={base} params={search} placeholder="Find a model in this list" keep={["track", "every", ...MODEL_FILTERS]} />
          <Browse base={base} params={search} names={MODEL_FILTERS} keep={["track", "every", "q"]} filters={<ModelFilters base={base} params={search} makers={data.makers} counts={data.counts} />}>
            <ResultsBar total={data.total} noun={first(search.every) ? "results" : "models"}>
              <Chips look="sort" base={base} params={search} name="every" label="Show" allLabel="Best of each" options={[["true", "Every run"]]} />
            </ResultsBar>
            {data.items.length ? <ResultTable rows={data.items} track={track} /> : <p className="s-empty">No model fits these filters. Models with unknown details are left out when you filter by them.</p>}
            <Pager base={base} params={search} page={data.page} pages={pages(data)} />
          </Browse>
        </>
      )}
    </div>
  );
}
