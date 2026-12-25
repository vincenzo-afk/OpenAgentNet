import type { Metadata } from "next";
import Link from "next/link";
import { Interpretation, Pagination, SortBar } from "@/components/catalogue/Facets";
import { ClickTracker } from "@/components/catalogue/ClickTracker";
import { ForYouStrip } from "@/components/intel/ForYou";
import { FreeMatches } from "@/components/intel/FreeHub";
import { PeopleMatches } from "@/components/profiles/PeopleMatches";
import { Endless } from "@/components/site/Endless";
import { SearchBox } from "@/components/catalogue/SearchBox";
import { endlessPaths, getCategories, searchResources, type Params } from "@/lib/catalogue";

export const metadata: Metadata = {
  title: "Explore the AI ecosystem — OpenAgentNet",
  description:
    "Search AI models, agents, MCP servers, tools, skills, workflows, coding agents, frameworks and infrastructure in one catalogue, with links to every official source.",
  alternates: { canonical: "/explore", types: { "application/atom+xml": "/feed.xml" } },
};

const GROUP_ORDER = ["Models", "Agents", "Tools", "Build", "Infrastructure", "Data", "Operate", "Ecosystem"];

export default async function ExplorePage({ searchParams }: { searchParams: Promise<Params> }) {
  const params = await searchParams;
  const q = typeof params.q === "string" ? params.q : "";
  const searching = Boolean(q) || Object.keys(params).some((k) => /^(f|min|max)\./.test(k));
  const [cats, results] = await Promise.all([getCategories(), searchResources(searching ? params : { sort: "newest" })]);
  const { key, more, live } = endlessPaths(searching ? params : { sort: "newest" });

  return (
    <div className="s-page">
      <section className="s-page-head s-explore-head">
        <span className="s-eyebrow">Everything AI. One destination.</span>
        <h1>
          Explore the
          <br />
          <span className="s-outline-text">AI ecosystem.</span>
        </h1>
        <p className="s-lead">
          Models, agents, MCP servers, tools, skills, workflows and the infrastructure behind them, each linked to
          its official source. Describe what you need in plain words.
        </p>
        <SearchBox initial={q} large examples={!searching} />
        {cats && (
          <p className="s-count s-explore-total">
            {cats.total_resources.toLocaleString()} resources · {cats.categories.length} categories ·{" "}
            <Link href="/explore/submit">Suggest a resource</Link> · <Link href="/publishers">Publishers</Link> ·{" "}
            <Link href="/explore/quality">Catalogue quality</Link> · <a href="/feed.xml">Updates feed</a>
          </p>
        )}
      </section>

      {!cats && !results && (
        <p className="s-empty">
          The catalogue API is not reachable right now. Start the backend, then load the starter set with{" "}
          <code>python -m app.catalogue seed</code>.
        </p>
      )}

      {searching && results && (
        <section aria-label="Search results">
          <Interpretation result={results} base="/explore" q={q} />
          {q && (!results.page || results.page === 1) && <FreeMatches q={q} />}
          {q && (!results.page || results.page === 1) && <PeopleMatches q={q} />}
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
                  Nothing found, here or at the sources. Try fewer words, or{" "}
                  <Link href="/explore/submit">suggest a resource</Link>.
                </p>
              }
            />
          </ClickTracker>
          <noscript>
            <Pagination base="/explore" params={params} page={results.page} pages={results.pages} />
          </noscript>
        </section>
      )}

      {!searching && (
        <nav className="s-tools s-explore-tools" aria-label="Discovery tools">
          {[
            ["/collections", "Collections", "Hand-picked sets for common jobs."],
            ["/hardware", "What can my machine run?", "Open models that fit your memory."],
            ["/compare", "Compare", "Up to four resources side by side."],
            ["/stack", "Build a stack", "A pick for every layer of your goal."],
            ["/explore/claim", "Publish or claim", "Keep your own listing up to date."],
          ].map(([href, title, body]) => (
            <Link key={href} href={href} className="s-tool" data-hover>
              <h3>{title}</h3>
              <p>{body}</p>
              <span className="s-arrow" aria-hidden>
                →
              </span>
            </Link>
          ))}
        </nav>
      )}

      {!searching && <ForYouStrip />}

      {!searching && cats && (
        <div className="s-cat-groups">
          {GROUP_ORDER.map((group) => {
            const list = cats.categories.filter((c) => c.group === group);
            if (!list.length) return null;
            return (
              <section key={group} className="s-cat-group">
                <h2>{group}</h2>
                <div className="s-cat-grid">
                  {list.map((c) => (
                    <Link key={c.slug} href={`/explore/${c.slug}`} className="s-cat" data-hover>
                      <span className="s-cat-count">{c.count ? c.count.toLocaleString() : "—"}</span>
                      <h3>{c.name}</h3>
                      <p>{c.description}</p>
                    </Link>
                  ))}
                </div>
              </section>
            );
          })}
        </div>
      )}

      {!searching && results && results.items.length > 0 && (
        <section aria-labelledby="everything" className="s-everything">
          <h2 id="everything">Everything, newest first</h2>
          <Endless key={key} kind="cards" initial={results.items} page={results.page} pages={results.pages} more={more} live={live} />
        </section>
      )}
    </div>
  );
}
