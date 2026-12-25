import type { Metadata } from "next";
import { FollowList } from "@/components/intel/FollowList";
import Link from "next/link";
import { ActiveFilters, FacetPanel, Interpretation, Pagination, SortBar } from "@/components/catalogue/Facets";
import { ClickTracker } from "@/components/catalogue/ClickTracker";
import { ForYouStrip } from "@/components/intel/ForYou";
import { FreeMatches } from "@/components/intel/FreeHub";
import { PublishedMatches } from "@/components/profiles/PublishedMatches";
import { Endless } from "@/components/site/Endless";
import { SearchBox } from "@/components/catalogue/SearchBox";
import { endlessPaths, getCategories, getCategory, searchQuery, searchResources, type CategorySummary, type Facet, type Params } from "@/lib/catalogue";
import { Sorry } from "@/components/catalogue/Unavailable";
import { TOPICS, topicName } from "@/lib/plain";

export const metadata: Metadata = {
  title: "Find AI for what you want to do — OpenAgentNet",
  description:
    "Search AI models, agents, MCP servers, tools, skills, workflows, coding agents, frameworks and infrastructure in one catalogue, with links to every official source.",
  alternates: { canonical: "/explore", types: { "application/atom+xml": "/feed.xml" } },
};


/** What can be asked of every kind of listing. */
const COMMON: Facet[] = [
  { key: "pricing", label: "Price", type: "enum", options: ["free", "freemium", "paid", "usage-based", "unknown"] },
  { key: "license_class", label: "Licence", type: "enum", options: ["open-source", "open-weight", "source-available", "proprietary", "unknown"] },
  { key: "maintenance_status", label: "Maintenance", type: "enum", options: ["active", "maintained", "unmaintained", "archived", "unknown"] },
  { key: "source", label: "Found on", type: "multi" },
];

export default async function ExplorePage({ searchParams }: { searchParams: Promise<Params> }) {
  const params = await searchParams;
  const q = typeof params.q === "string" ? params.q : "";
  const searching = Boolean(q) || Object.keys(params).some((k) => /^(f|min|max)\./.test(k));
  const [cats, results] = await Promise.all([getCategories(), searching ? searchResources(params, { facets: "true" }) : searchResources({ sort: "newest" })]);
  // Words such as "coding models" already say which kind is meant; then its own filters fit.
  const read = searching ? results?.query.category : null;
  const readAs = read ? await getCategory(read) : null;
  const kinds = Object.entries(results?.facets?.category ?? {}).sort((a, b) => b[1] - a[1]);
  const within = searchQuery({ ...params, page: undefined });
  const { key, more, live } = endlessPaths(searching ? params : { sort: "newest" });

  const shown = Object.keys(TOPICS).flatMap((slug) => cats?.categories.filter((c) => c.slug === slug) ?? []);
  const kind = (c: CategorySummary) => (
    <Link key={c.slug} href={`/explore/${c.slug}`} className="s-cat" data-hover>
      <h3>{TOPICS[c.slug].name}</h3>
      <p>{TOPICS[c.slug].body}</p>
      <span className="s-cat-count">
        {TOPICS[c.slug].tech && <>{TOPICS[c.slug].tech} · </>}
        {c.count.toLocaleString("en-GB")}
      </span>
    </Link>
  );

  // Only what every kind has can be asked of all of them at once; the kind's own page has the rest.
  const kindLink = ([slug, n]: [string, number]) => (
    <li key={slug}>
      <Link href={`/explore/${slug}?${within}`} rel="nofollow" className="is-go">
        <span>{topicName(slug)}</span>
        <small>{n.toLocaleString("en-GB")}</small>
      </Link>
    </li>
  );

  return (
    <div className="s-page">
      <section className="s-page-head s-explore-head">
        <h1>{q ? "Results" : "What are you looking for?"}</h1>
        {!searching && <p className="s-lead">Describe it in your own words, or browse by kind below. Every result links to its official page.</p>}
        <SearchBox initial={q} large examples={!searching} />
      </section>

      {!results && <Sorry />}

      {searching && results && (
        <div className="s-browse">
        <FacetPanel base="/explore" facets={readAs?.facets ?? COMMON} params={params} counts={results.facets} total={results.total} category={read ?? undefined}>
          {kinds.length > 1 && (
            <details className="s-facet" open>
              <summary>Kind</summary>
              <ul>{kinds.slice(0, 8).map(kindLink)}</ul>
              {kinds.length > 8 && (
                <details className="s-facet-rest">
                  <summary>{kinds.length - 8} more</summary>
                  <ul>{kinds.slice(8).map(kindLink)}</ul>
                </details>
              )}
            </details>
          )}
        </FacetPanel>
        <section aria-label="Search results">
          <Interpretation result={results} base="/explore" q={q} params={params} />
          <ActiveFilters base="/explore" params={params} category={read ?? undefined} />
          {q && (!results.page || results.page === 1) && <FreeMatches q={q} />}
          {q && (!results.page || results.page === 1) && <PublishedMatches q={q} />}
          <FollowList />
          <SortBar base="/explore" params={params} total={results.total} />
          <ClickTracker q={q}>
            <Endless
              key={key}
              kind="cards"
              initial={results.items}
              page={results.page}
              pages={results.pages}
              more={more}
              live={live}
              empty={
                <p className="s-empty">
                  Nothing found. Try fewer or different words, <Link href="/start">pick a goal instead</Link>, or{" "}
                  <Link href="/explore/submit">tell us what is missing</Link>.
                </p>
              }
            />
          </ClickTracker>
          <noscript>
            <Pagination base="/explore" params={params} page={results.page} pages={results.pages} />
          </noscript>
        </section>
        </div>
      )}

      {!searching && <ForYouStrip />}

      {!searching && cats && (
        <>
          <section className="s-kinds" aria-labelledby="kinds">
            <h2 id="kinds">Browse by kind</h2>
            <div className="s-cat-grid">{shown.filter((c) => !TOPICS[c.slug]?.builders).map(kind)}</div>
          </section>
          <details className="s-under">
            <summary>
              <span>
                <b>For people who build with AI</b>
                <small>Code kits, databases, tests, computing power and more.</small>
              </span>
            </summary>
            <div className="s-under-body s-cat-grid">{shown.filter((c) => TOPICS[c.slug]?.builders).map(kind)}</div>
          </details>
          <nav className="s-res-section" aria-labelledby="other-ways">
            <h2 id="other-ways">Other ways to choose</h2>
            <ul className="s-next">
              {[
                ["/hardware", "Will it run on my computer?", "Tell us your memory and see what fits."],
                ["/collections", "Ready-made picks", "Good sets for common jobs, chosen by people."],
                ["/compare", "Compare", "Put up to four side by side."],
                ["/stack", "Plan a project", "One pick for every part you need."],
                ["/publishers", "Who makes it", "Browse by company or person."],
                ["/explore/submit", "Something missing?", "Suggest it. A person checks it first."],
              ].map(([href, title, body]) => (
                <li key={href}>
                  <Link href={href}>{title}</Link>
                  <p>{body}</p>
                </li>
              ))}
            </ul>
          </nav>
        </>
      )}

      {!searching && results && results.items.length > 0 && (
        <section aria-labelledby="everything" className="s-everything">
          <h2 id="everything">Just added</h2>
          <Endless key={key} kind="cards" initial={results.items} page={results.page} pages={results.pages} more={more} live={live} />
        </section>
      )}
    </div>
  );
}
