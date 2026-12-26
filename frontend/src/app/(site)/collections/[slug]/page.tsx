import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";
import { ResourceGrid } from "@/components/catalogue/ResourceCard";
import { Unavailable } from "@/components/catalogue/Unavailable";
import { getCollection } from "@/lib/catalogue";

type Props = { params: Promise<{ slug: string }> };

export async function generateMetadata({ params }: Props): Promise<Metadata> {
  const { slug } = await params;
  const c = await getCollection(slug);
  if (!c) return { title: "Collection — InterAgent Protocol", robots: { index: false } };
  return { title: `${c.title} — InterAgent Protocol`, description: c.summary, alternates: { canonical: `/collections/${slug}` } };
}

export default async function CollectionPage({ params }: Props) {
  const { slug } = await params;
  const c = await getCollection(slug);
  if (c === null) notFound();
  if (c === undefined) return <Unavailable />;
  return (
    <div className="s-page">
      <section className="s-page-head">
        <Link href="/collections" className="s-eyebrow">
          ← Collections
        </Link>
        <h1>{c.title}</h1>
        <p className="s-lead">{c.summary}</p>
        {c.curator && <p className="s-count">Curated by {c.curator}</p>}
        {c.items.length >= 2 && (
          <Link className="s-link" href={`/compare?slugs=${c.items.slice(0, 4).map((i) => i.slug).join(",")}`}>
            Compare the first four →
          </Link>
        )}
      </section>
      {c.items.length ? <ResourceGrid items={c.items} /> : <p className="s-empty">Nothing here yet.</p>}
    </div>
  );
}
