import type { Metadata } from "next";
import { Suspense } from "react";
import { FollowList } from "@/components/intel/FollowList";
import Link from "next/link";
import { notFound } from "next/navigation";
import { ActiveFilters, FacetPanel, Interpretation, Pagination, SortBar } from "@/components/catalogue/Facets";
import { ClickTracker } from "@/components/catalogue/ClickTracker";
import { FollowButton } from "@/components/intel/Tracking";
import { Endless } from "@/components/site/Endless";
import { FilterBones, ListBones } from "@/components/site/Loader";
import { SearchBox } from "@/components/catalogue/SearchBox";
import { endlessPaths, getCategory, searchQuery, searchResources, type CategoryDetail, type Params } from "@/lib/catalogue";
import { Sorry, Unavailable } from "@/components/catalogue/Unavailable";
import { Hint } from "@/components/site/Hint";
import { TOPICS, type Topic } from "@/lib/plain";

/** The plain words for a category, or the catalogue's own when a new one has none yet. */
const plain = (c: { slug: string; name: string; description: string }): Topic => TOPICS[c.slug] ?? { name: c.name, body: c.description };

type Props = { params: Promise<{ category: string }>; searchParams: Promise<Params> };

export async function generateMetadata({ params, searchParams }: Props): Promise<Metadata> {
  const { category } = await params;
  const query = await searchParams;
  const cat = await getCategory(category);
  if (cat === undefined) return { title: "Explore — InterAgent Protocol", robots: { index: false } };
  if (!cat) return { title: "Category not found — InterAgent Protocol" };
  const filtered = Object.keys(query).some((k) => /^(f|min|max)\.|^q$|^sort$/.test(k));
  return {
    title: `${plain(cat).name}${plain(cat).tech ? ` (${plain(cat).tech})` : ""} — InterAgent Protocol`,
    description: `${plain(cat).body} ${cat.description}`,
    alternates: {
      canonical: `/explore/${cat.slug}`,
      types: { "application/atom+xml": `/feed.xml?category=${cat.slug}` },
    },
    // Filter and sort combinations are useful to share but not to index.
    robots: filtered ? { index: false, follow: true } : undefined,
    openGraph: { title: plain(cat).name, description: cat.description, type: "website" },
  };
}

type Search = { cat: CategoryDetail; query: Params };

const word = (v: Params[string]) => (typeof v === "string" ? v : "");
const pathTo = ({ cat, query }: Search, change: Params) => {
  const qs = searchQuery({ ...query, page: undefined, understand: undefined, ...change });
  return qs ? `/explore/${cat.slug}?${qs}` : `/explore/${cat.slug}`;
};
/** Results with their counts for every filter: slower to work out, so the results themselves do not wait for it. */
const counted = ({ cat, query }: Search) => searchResources({ ...query, page: undefined }, { category: cat.slug, facets: "true" });

function TopicLinks({ topics, ...s }: Search & { topics: CategoryDetail["subcategories"] }) {
  const sub = word(s.query.subcategory);
  return (
    <div className="s-chips s-subcats">
      <Link href={pathTo(s, { subcategory: undefined })} className={!sub ? "is-on" : ""} scroll={false}>
        All
      </Link>
      {topics.map((t) => (
        <Link key={t.slug} href={pathTo(s, { subcategory: t.slug })} className={sub === t.slug ? "is-on" : ""} scroll={false} rel="nofollow">
          {t.name}
        </Link>
      ))}
    </div>
  );
}

/** Topics with nothing behind them are left out; choosing one keeps the search and the filters. */
async function Topics(s: Search) {
  const n = (await counted(s))?.subcategories;
  return <TopicLinks {...s} topics={s.cat.subcategories.filter((t) => t.slug === s.query.subcategory || !n || n[t.slug])} />;
}

async function Filters(s: Search) {
  const r = await counted(s);
  return <FacetPanel base={`/explore/${s.cat.slug}`} facets={s.cat.facets} params={s.query} counts={r?.facets} total={r?.with_filters ?? r?.total} category={s.cat.slug} />;
}

async function Results({ cat, query }: Search) {
  const results = await searchResources(query, { category: cat.slug });
  if (!results) return <Sorry />;
  const base = `/explore/${cat.slug}`;
  const q = word(query.q);
  const { key, more, live } = endlessPaths(query, { category: cat.slug });
  return (
    <>
      {q && <Interpretation result={results} base={base} q={q} params={query} />}
      <ActiveFilters base={base} params={query} category={cat.slug} />
      <FollowList />
      <SortBar base={base} params={query} total={results.total} />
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
              Nothing matches all of these choices. Remove one, or <Link href={base}>start again</Link>.
            </p>
          }
        />
      </ClickTracker>
      <noscript>
        <Pagination base={base} params={query} page={results.page} pages={results.pages} />
      </noscript>
    </>
  );
}

export default async function CategoryPage({ params, searchParams }: Props) {
  const { category } = await params;
  const query = await searchParams;
  const cat = await getCategory(category);
  if (cat === undefined) return <Unavailable />;
  if (!cat) notFound(); // before anything is sent, so the answer is a real 404
  const t = plain(cat);
  const s = { cat, query };
  const key = searchQuery(query);

  return (
    <div className="s-page">
      <nav className="s-crumbs" aria-label="Breadcrumb">
        <Link href="/explore">Find AI</Link> <span>/</span> <span aria-current="page">{t.name}</span>
      </nav>
      <section className="s-page-head s-cat-head">
        <h1>{t.name}</h1>
        <p className="s-lead">
          {t.body}
          {t.tech && (
            <>
              {" "}
              {t.tech.toLowerCase() !== t.name.toLowerCase() && (
                <>
                  Also called <span className="s-nowrap">{t.tech}</span>.{" "}
                </>
              )}
              <Hint>{cat.description}</Hint>
            </>
          )}
        </p>
        <SearchBox initial={word(query.q)} action={`/explore/${cat.slug}`} keep={searchQuery({ ...query, page: undefined, understand: undefined, q: undefined })} />
        <div className="s-toolbar">
          <FollowButton kind="category" value={category} label="Follow this topic" />
        </div>
        <Suspense key={key} fallback={<TopicLinks {...s} topics={cat.subcategories} />}>
          <Topics {...s} />
        </Suspense>
      </section>

      <div className="s-browse">
        <Suspense key={`filters ${key}`} fallback={<FilterBones />}>
          <Filters {...s} />
        </Suspense>
        <section aria-label={`${t.name}: results`}>
          <Suspense key={key} fallback={<ListBones />}>
            <Results {...s} />
          </Suspense>
        </section>
      </div>
    </div>
  );
}
