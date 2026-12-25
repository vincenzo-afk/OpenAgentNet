import Link from "next/link";
import { ReactNode } from "react";
import { ago, day, getAnnouncements, getPapers, getReleases, getTrends, varied } from "@/lib/intel";

function Column({ title, href, children }: { title: string; href: string; children: ReactNode }) {
  return (
    <div className="s-live-col">
      <header>
        <h3>{title}</h3>
        <Link href={href} className="s-link">
          All →
        </Link>
      </header>
      <ul className="s-feed">{children}</ul>
    </div>
  );
}

/** What happened most recently, straight under the hero. A column with nothing to show is left out. */
export async function LiveNow() {
  const [official, press, releases, papers, trends] = await Promise.all([
    getAnnouncements({}, "official"),
    getAnnouncements({}, "press"),
    getReleases("?days=7&latest=true"),
    getPapers("?has_code=true"),
    getTrends("?days=7"),
  ]);
  const hub = trends?.hub_trending?.filter((r) => r.resource_type === "models") ?? [];
  const repos = trends?.breakout_repositories ?? [];
  if (!official?.items.length && !press?.items.length && !releases?.items.length && !papers?.items.length) return null;
  const news = (rows: NonNullable<typeof official>["items"]) =>
    varied(rows).slice(0, 6).map((a) => (
      <li key={a.url}>
        <a href={a.url} target="_blank" rel="noopener noreferrer">
          {a.title}
        </a>
        <p className="s-muted">
          {a.publisher} · {ago(a.published_at ?? a.discovered_at)}
        </p>
      </li>
    ));
  return (
    <section className="s-section" aria-labelledby="live-now">
      <div className="s-live-head">
        <h2 id="live-now">Right now in AI</h2>
        <span className="s-muted">Read from the original sources and refreshed through the day.</span>
      </div>
      <div className="s-live">
        {official && official.items.length > 0 && (
          <Column title="From the labs" href="/news?kind=official">
            {news(official.items)}
          </Column>
        )}
        {press && press.items.length > 0 && (
          <Column title="In the press" href="/news?kind=press">
            {news(press.items)}
          </Column>
        )}
        {hub.length > 0 && (
          <Column title="Trending models" href="/trends">
            {hub.slice(0, 6).map((m) => (
              <li key={m.slug}>
                <Link href={`/r/${m.slug}`}>{m.name}</Link>
                <p className="s-muted">
                  {m.publisher} · created {day(m.released_at)}
                </p>
              </li>
            ))}
          </Column>
        )}
        {releases && releases.items.length > 0 && (
          <Column title="Just released" href="/releases">
            {releases.items.slice(0, 6).map((r) => (
              <li key={r.id}>
                <Link href={`/releases/${r.id}`}>
                  {r.resource?.name} {r.tag}
                </Link>
                <p className="s-muted">{ago(r.published_at)}</p>
              </li>
            ))}
          </Column>
        )}
        {repos.length > 0 && (
          <Column title="New and climbing on GitHub" href="/trends">
            {repos.slice(0, 6).map((r) => (
              <li key={r.slug}>
                <Link href={`/r/${r.slug}`}>{r.name}</Link>
                <p className="s-muted">
                  {r.stars.toLocaleString("en-GB")} stars in {r.age_days} day{r.age_days === 1 ? "" : "s"}
                </p>
              </li>
            ))}
          </Column>
        )}
        {papers && papers.items.length > 0 && (
          <Column title="New papers with code" href="/research?has_code=true">
            {papers.items.slice(0, 6).map((p) => (
              <li key={p.slug}>
                <Link href={`/research/${p.slug}`}>{p.title}</Link>
                <p className="s-muted">{ago(p.published_at)}</p>
              </li>
            ))}
          </Column>
        )}
      </div>
    </section>
  );
}
