import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";
import { FacetPanel, Interpretation, Pagination, SortBar } from "@/components/catalogue/Facets";
import { ClickTracker } from "@/components/catalogue/ClickTracker";
import { Endless } from "@/components/site/Endless";
import { SearchBox } from "@/components/catalogue/SearchBox";
import { endlessPaths, getCategory, searchResources, type Params } from "@/lib/catalogue";
import { Unavailable } from "@/components/catalogue/Unavailable";

type Props = { params: Promise<{ category: string }>; searchParams: Promise<Params> };

export async function generateMetadata({ params, searchParams }: Props): Promise<Metadata> {
  const { category } = await params;
  const query = await searchParams;
  const cat = await getCategory(category);
  if (cat === undefined) return { title: "Explore — OpenAgentNet", robots: { index: false } };
  if (!cat) return { title: "Category not found — OpenAgentNet" };
  const filtered = Object.keys(query).some((k) => /^(f|min|max)\.|^q$|^sort$/.test(k));
  return {
    title: `${cat.name} — OpenAgentNet catalogue`,
    description: `${cat.description} Compare ${cat.count || "every"} listings with ${cat.name.toLowerCase()}-specific filters.`,
    alternates: {
      canonical: `/explore/${cat.slug}`,
      types: { "application/atom+xml": `/feed.xml?category=${cat.slug}` },
    },
    // Filter and sort combinations are useful to share but not to index.
    robots: filtered ? { index: false, follow: true } : undefined,
    openGraph: { title: cat.name, description: cat.description, type: "website" },
  };
}

export default async function CategoryPage({ params, searchParams }: Props) {
  const { category } = await params;
  const query = await searchParams;
  const cat = await getCategory(category);
  if (cat === undefined) return <Unavailable />;
  if (!cat) notFound();
  const base = `/explore/${cat.slug}`;
  const q = typeof query.q === "string" ? query.q : "";
  const sub = typeof query.subcategory === "string" ? query.subcategory : "";
  const results = await searchResources(query, { category: cat.slug, facets: "true" });
  const { key, more, live } = endlessPaths(query, { category: cat.slug });

  return (
    <div className="s-page">
      <nav className="s-crumbs" aria-label="Breadcrumb">
        <Link href="/explore">Explore</Link> <span>/</span> <span>{cat.group}</span>
      </nav>
      <section className="s-page-head s-cat-head">
        <h1>{cat.name}</h1>
        <p className="s-lead">{cat.description}</p>
        <SearchBox initial={q} action={base} />
        <div className="s-chips s-subcats">
          <Link href={base} className={!sub ? "is-on" : ""}>
            All
          </Link>
          {cat.subcategories.map((s) => (
            <Link
              key={s.slug}
              href={`${base}?subcategory=${s.slug}`}
              className={sub === s.slug ? "is-on" : ""}
              rel="nofollow"
            >
              {s.name}
            </Link>
          ))}
        </div>
      </section>

      {!results ? (
        <p className="s-empty">The catalogue API is not reachable right now.</p>
      ) : (
        <div className="s-browse">
          <FacetPanel base={base} facets={cat.facets} params={query} counts={results.facets} />
          <section aria-label={`${cat.name} results`}>
            {q && <Interpretation result={results} base={base} q={q} />}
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
                    No {cat.name.toLowerCase()} match these filters, here or at the sources.{" "}
                    <Link href="/explore/submit">Suggest one</Link>.
                  </p>
                }
              />
            </ClickTracker>
            <noscript>
              <Pagination base={base} params={query} page={results.page} pages={results.pages} />
            </noscript>
          </section>
        </div>
      )}
    </div>
  );
}
