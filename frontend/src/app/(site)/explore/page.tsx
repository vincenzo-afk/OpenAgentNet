import type { Metadata } from "next";
import { Suspense } from "react";
import { FollowList } from "@/components/intel/FollowList";
import Link from "next/link";
import { ActiveFilters, FacetPanel, Interpretation, Pagination, SortBar } from "@/components/catalogue/Facets";
import { ClickTracker } from "@/components/catalogue/ClickTracker";
import { ForYouStrip } from "@/components/intel/ForYou";
import { FreeMatches } from "@/components/intel/FreeHub";
import { PublishedMatches } from "@/components/profiles/PublishedMatches";
import { Endless } from "@/components/site/Endless";
import { FilterBones, ListBones } from "@/components/site/Loader";
import { SearchBox } from "@/components/catalogue/SearchBox";
import { Updated } from "@/components/catalogue/Updated";
import { endlessPaths, getCategories, getCategory, searchQuery, searchResources, type CategorySummary, type Facet, type Params } from "@/lib/catalogue";
import { Sorry } from "@/components/catalogue/Unavailable";
import { TOPICS, topicName } from "@/lib/plain";

export const metadata: Metadata = {
  title: "Find AI for what you want to do — InterAgent Protocol",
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

const word = (v: Params[string]) => (typeof v === "string" ? v : "");

/** The filters: counting them takes longer than finding the results, so they come after them. */
async function Filters({ params }: { params: Params }) {
  const r = await searchResources({ ...params, page: undefined }, { facets: "true" });
  // Words such as "coding models" already say which kind is meant; then its own filters fit.
  const read = r?.query.category;
  const readAs = read ? await getCategory(read) : null;
  const kinds = Object.entries(r?.facets?.category ?? {}).sort((a, b) => b[1] - a[1]);
  const within = searchQuery({ ...params, page: undefined });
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
    <FacetPanel base="/explore" facets={readAs?.facets ?? COMMON} params={params} counts={r?.facets} total={r?.with_filters ?? r?.total} category={read ?? undefined}>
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
  );
}

async function Results({ params }: { params: Params }) {
  const results = await searchResources(params);
  if (!results) return <Sorry />;
  const q = word(params.q);
  const read = results.query.category ?? undefined;
  const first = !results.page || results.page === 1;
  const { key, more, live } = endlessPaths(params);
  return (
    <>
      <Interpretation result={results} base="/explore" q={q} params={params} />
      <ActiveFilters base="/explore" params={params} category={read} />
      {q && first && <FreeMatches q={q} />}
      {q && first && <PublishedMatches q={q} />}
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
    </>
  );
}

async function Kinds() {
  const cats = await getCategories();
  if (!cats) return <Sorry />;
  const shown = Object.keys(TOPICS).flatMap((slug) => cats.categories.filter((c) => c.slug === slug));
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
  return (
    <>
      <section className="s-kinds" aria-labelledby="kinds">
        <h2 id="kinds">Browse by kind</h2>
        <Updated news={cats.news} />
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
    </>
  );
}

async function JustAdded() {
  const results = await searchResources({ sort: "newest" });
  if (!results?.items.length) return null;
  const { key, more, live } = endlessPaths({ sort: "newest" });
  return <Endless key={key} kind="cards" initial={results.items} page={results.page} pages={results.pages} more={more} live={live} />;
}

export default async function ExplorePage({ searchParams }: { searchParams: Promise<Params> }) {
  const params = await searchParams;
  const q = word(params.q);
  const searching = Boolean(q) || Object.keys(params).some((k) => /^(f|min|max)\./.test(k));
  const key = searchQuery(params);

  return (
    <div className="s-page">
      <section className="s-page-head s-explore-head">
        <h1>{q ? "Results" : "What are you looking for?"}</h1>
        {!searching && <p className="s-lead">Describe it in your own words, or browse by kind below. Every result links to its official page.</p>}
        <SearchBox initial={q} large examples={!searching} />
      </section>

      {searching ? (
        <div className="s-browse">
          <Suspense key={`filters ${key}`} fallback={<FilterBones />}>
            <Filters params={params} />
          </Suspense>
          <section aria-label="Search results">
            <Suspense key={key} fallback={<ListBones />}>
              <Results params={params} />
            </Suspense>
          </section>
        </div>
      ) : (
        <>
          <ForYouStrip />
          <Suspense fallback={<ListBones />}>
            <Kinds />
          </Suspense>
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
          <section aria-labelledby="everything" className="s-everything">
            <h2 id="everything">Just added</h2>
            <Suspense fallback={<ListBones />}>
              <JustAdded />
            </Suspense>
          </section>
        </>
      )}
    </div>
  );
}
