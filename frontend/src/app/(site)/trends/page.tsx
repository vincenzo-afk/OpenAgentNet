import type { Metadata } from "next";
import Link from "next/link";
import { Unavailable } from "@/components/catalogue/Unavailable";
import { Browse, Chips } from "@/components/intel/Pager";
import { day, first, getTrends, qs, type Mover, type Search } from "@/lib/intel";

export const metadata: Metadata = {
  title: "AI ecosystem trends — OpenAgentNet",
  description: "What is gaining or losing attention in AI, measured as change over a stated window, never lifetime totals.",
  alternates: { canonical: "/trends" },
};

function MoverTable({ rows, unit }: { rows: Mover[]; unit: string }) {
  return (
    <table className="s-itable">
      <thead>
        <tr>
          <th>Resource</th>
          <th>Change</th>
          <th>From → to</th>
          <th>Measured</th>
        </tr>
      </thead>
      <tbody>
        {rows.map((m) => (
          <tr key={m.slug}>
            <td>
              <Link href={`/r/${m.slug}`}>{m.name}</Link>
            </td>
            <td>
              {m.change > 0 ? "+" : ""}
              {m.change.toLocaleString()} {unit} ({m.change_pct > 0 ? "+" : ""}
              {m.change_pct}%)
            </td>
            <td>
              {m.from.toLocaleString()} → {m.to.toLocaleString()}
            </td>
            <td className="s-muted">
              {day(m.measured_from)} – {day(m.measured_to)}
            </td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

export default async function TrendsPage({ searchParams }: { searchParams: Promise<Search> }) {
  const params = await searchParams;
  const days = first(params.days) || "7";
  const t = await getTrends(qs(params, ["category"], { days }));
  if (!t) return <Unavailable />;
  const p = { ...params, days };
  const rising = Object.entries(t.rising);
  return (
    <div className="s-page">
      <section className="s-page-head">
        <span className="s-eyebrow">Trends</span>
        <h1>What is moving.</h1>
        <p className="s-lead">
          Every number below is a change over the last {t.window_days} days against a measurement at least that old.
          Popularity, release activity, research interest and use on this site are listed separately and never combined
          into one score. A listing first measured recently cannot appear here until it has a baseline.
        </p>
      </section>
      <Chips look="tabs" base="/trends" params={p} name="days" label="Period" allLabel={null} options={[["7", "7 days"], ["30", "30 days"], ["90", "90 days"]]} />
      <Browse
        base="/trends"
        params={p}
        names={["category"]}
        keep={["days"]}
        filters={
          <Chips
            base="/trends"
            params={p}
            name="category"
            label="Category"
            allLabel="Every category"
            options={[["models", "Models"], ["agents", "Agents"], ["mcp-servers", "MCP servers"], ["coding-agents", "Coding agents"], ["frameworks", "Frameworks"], ["local-inference", "Inference engines"], ["datasets", "Datasets"]]}
          />
        }
      >

      {(t.hub_trending?.length ?? 0) > 0 && (
        <section className="s-res-section">
          <h2>Trending on Hugging Face now</h2>
          <p className="s-muted">Ordered by Hugging Face&apos;s own trending score, read {day(t.hub_trending![0].read_on)}.</p>
          <div className="s-itable-wrap">
            <table className="s-itable">
              <thead>
                <tr><th>Name</th><th>Type</th><th>Score</th><th>Likes</th><th>Created</th></tr>
              </thead>
              <tbody>
                {t.hub_trending!.map((r) => (
                  <tr key={r.slug}>
                    <td>
                      <Link href={`/r/${r.slug}`}>{r.name}</Link> <span className="s-muted">{r.publisher}</span>
                    </td>
                    <td>{r.resource_type}</td>
                    <td>{r.score.toLocaleString("en-GB")}</td>
                    <td>{r.likes?.toLocaleString("en-GB") ?? "—"}</td>
                    <td className="s-muted">{day(r.released_at)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      )}

      {(t.breakout_repositories?.length ?? 0) > 0 && (
        <section className="s-res-section">
          <h2>New repositories climbing fastest</h2>
          <p className="s-muted">Created on GitHub in the last 30 days, by average stars per day since creation.</p>
          <div className="s-itable-wrap">
            <table className="s-itable">
              <thead>
                <tr><th>Repository</th><th>Stars per day</th><th>Stars</th><th>Age</th></tr>
              </thead>
              <tbody>
                {t.breakout_repositories!.map((r) => (
                  <tr key={r.slug}>
                    <td>
                      <Link href={`/r/${r.slug}`}>{r.name}</Link> <span className="s-muted">{r.resource_type.replace(/-/g, " ")}</span>
                    </td>
                    <td>{r.stars_per_day.toLocaleString("en-GB")}</td>
                    <td>{r.stars.toLocaleString("en-GB")}</td>
                    <td className="s-muted">{r.age_days} day{r.age_days === 1 ? "" : "s"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      )}

      <section className="s-res-section">
        <h2>Rising: popularity growth</h2>
        {rising.length ? (
          rising.map(([metric, rows]) => (
            <div key={metric}>
              <h3>{t.metrics[metric]}</h3>
              <MoverTable rows={rows} unit="" />
            </div>
          ))
        ) : (
          <p className="s-empty">
            Not enough history yet. Trends need two measurements at least {t.window_days} days apart; measurements are taken
            each time the catalogue refreshes.
          </p>
        )}
        {t.coverage.length > 0 && (
          <p className="s-muted">
            Measured so far:{" "}
            {t.coverage.map((c) => `${t.metrics[c.metric] || c.metric} for ${c.resources.toLocaleString()} listings since ${day(c.since)}`).join("; ")}.
          </p>
        )}
      </section>

      {Object.keys(t.falling).length > 0 && (
        <section className="s-res-section">
          <h2>Falling: download decline</h2>
          {Object.entries(t.falling).map(([metric, rows]) => (
            <div key={metric}>
              <h3>{t.metrics[metric]}</h3>
              <MoverTable rows={rows} unit="" />
            </div>
          ))}
        </section>
      )}

      <section className="s-res-section">
        <h2>Release activity</h2>
        <p className="s-muted">Published releases in this window and in the window before it.</p>
        {t.release_activity.length ? (
          <table className="s-itable">
            <tbody>
              {t.release_activity.map((r) => (
                <tr key={r.slug}>
                  <td>
                    <Link href={`/r/${r.slug}`}>{r.name}</Link>
                  </td>
                  <td>
                    {r.releases} release{r.releases === 1 ? "" : "s"}
                  </td>
                  <td className="s-muted">previously {r.previous_window}</td>
                </tr>
              ))}
            </tbody>
          </table>
        ) : (
          <p className="s-empty">No releases recorded in this window.</p>
        )}
      </section>

      <section className="s-res-section">
        <h2>Research interest by topic</h2>
        <p className="s-muted">arXiv papers per topic by submission date, against the previous window of the same length.</p>
        {t.research_topics.length ? (
          <table className="s-itable">
            <tbody>
              {t.research_topics.map((r) => (
                <tr key={r.topic}>
                  <td>
                    <Link href={`/research?topic=${r.topic}`}>{r.name}</Link>
                  </td>
                  <td>{r.papers} papers</td>
                  <td className="s-muted">
                    previously {r.previous_window}
                    {r.change_pct !== null && ` (${r.change_pct > 0 ? "+" : ""}${r.change_pct}%)`}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        ) : (
          <p className="s-empty">Not enough papers loaded yet to compare this window with the one before it.</p>
        )}
      </section>

      {t.emerging_model_families.length > 0 && (
        <section className="s-res-section">
          <h2>Growing model families</h2>
          <p className="s-muted">Base models with the most new derivatives (fine-tunes, quantizations) released recently.</p>
          <ul className="s-feed s-rows">
            {t.emerging_model_families.map((f) => (
              <li key={f.base_model}>
                <Link href={`/model-history?base=${encodeURIComponent(f.base_model)}`}>{f.base_model}</Link>{" "}
                <span className="s-muted">{f.new_derivatives} new derivatives</span>
              </li>
            ))}
          </ul>
        </section>
      )}

      {t.platform_engagement.length > 0 && (
        <section className="s-res-section">
          <h2>Opened most from search on OpenAgentNet</h2>
          <p className="s-muted">Anonymous clicks on this site only. Says nothing about use elsewhere.</p>
          <ul className="s-feed s-rows">
            {t.platform_engagement.map((r) => (
              <li key={r.slug}>
                <Link href={`/r/${r.slug}`}>{r.name}</Link>{" "}
                <span className="s-muted">
                  {r.clicks} opens (previously {r.previous_window})
                </span>
              </li>
            ))}
          </ul>
        </section>
      )}

      {t.losing_activity.length > 0 && (
        <section className="s-res-section">
          <h2>Losing activity</h2>
          <p className="s-muted">Listings whose repository is now archived or has had no push for over a year.</p>
          <ul className="s-feed s-rows">
            {t.losing_activity.map((r) => (
              <li key={r.slug}>
                <Link href={`/r/${r.slug}`}>{r.name}</Link> <span className="s-muted">{r.status}, checked {day(r.checked_at)}</span>
              </li>
            ))}
          </ul>
        </section>
      )}
      </Browse>
    </div>
  );
}
