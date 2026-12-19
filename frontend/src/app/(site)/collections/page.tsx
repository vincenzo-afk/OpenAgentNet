import type { Metadata } from "next";
import Link from "next/link";
import { CollectionForm } from "@/components/catalogue/CollectionForm";
import { Unavailable } from "@/components/catalogue/Unavailable";
import { getCollections } from "@/lib/catalogue";

export const metadata: Metadata = {
  title: "Collections — OpenAgentNet",
  description: "Hand-picked sets of AI tools for common jobs: local AI, coding, RAG, agent tooling and more.",
  alternates: { canonical: "/collections" },
};

export default async function CollectionsPage() {
  const data = await getCollections();
  if (!data) return <Unavailable />;
  return (
    <div className="s-page">
      <section className="s-page-head">
        <span className="s-eyebrow">Collections</span>
        <h1>Start from a set.</h1>
        <p className="s-lead">
          Hand-picked resources for common jobs, by our editors and the community. Every item links to its full listing.
        </p>
        <CollectionForm />
      </section>
      <div className="s-cat-grid">
        {data.collections.map((c) => (
          <Link key={c.slug} href={`/collections/${c.slug}`} className="s-cat" data-hover>
            <span className="s-cat-count">{c.size}</span>
            <h3>{c.title}</h3>
            <p>{c.summary}</p>
            {c.curator && <p className="s-muted s-curator">by {c.curator}</p>}
          </Link>
        ))}
      </div>
    </div>
  );
}
