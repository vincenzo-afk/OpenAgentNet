import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";
import { ResourceGrid } from "@/components/catalogue/ResourceCard";
import { Unavailable } from "@/components/catalogue/Unavailable";
import { FollowButton } from "@/components/intel/Tracking";
import { getPublisher } from "@/lib/catalogue";

type Props = { params: Promise<{ slug: string }> };

export async function generateMetadata({ params }: Props): Promise<Metadata> {
  const { slug } = await params;
  const p = await getPublisher(slug);
  if (!p) return { title: "Publisher — InterAgent Protocol", robots: { index: false } };
  return {
    title: `${p.name} — AI resources — InterAgent Protocol`,
    description: `${p.count} AI resources published by ${p.name}: ${p.items.slice(0, 4).map((i) => i.name).join(", ")}.`,
    alternates: { canonical: `/publishers/${p.slug}` },
    // A publisher with one listing adds little beyond that listing's own page.
    robots: p.count < 2 ? { index: false, follow: true } : undefined,
  };
}

export default async function PublisherPage({ params }: Props) {
  const { slug } = await params;
  const p = await getPublisher(slug);
  if (p === null) notFound();
  if (p === undefined) return <Unavailable />;
  return (
    <div className="s-page">
      <section className="s-page-head">
        <Link href="/publishers" className="s-eyebrow">
          ← Publishers
        </Link>
        <h1>{p.name}</h1>
        <p className="s-lead">
          {p.count} {p.count === 1 ? "resource" : "resources"} in{" "}
          {p.categories.map((c, i) => (
            <span key={c}>
              {i > 0 && ", "}
              <Link href={`/explore/${c}`} className="s-link">
                {c.replace(/-/g, " ")}
              </Link>
            </span>
          ))}
          .
        </p>
        <p className="s-count">
          {p.verified_listings.length > 0
            ? `${p.verified_listings.length} listing(s) claimed by the publisher and kept up to date by them`
            : "No listing claimed by this publisher yet"}
          {p.last_updated ? ` · last change ${p.last_updated.slice(0, 10)}` : ""} ·{" "}
          <Link href="/explore/claim">Is this you? Claim a listing</Link>
        </p>
        <div className="s-toolbar">
          <FollowButton kind="publisher" value={p.name} label={`Follow ${p.name}`} />
        </div>
      </section>
      <ResourceGrid items={p.items} />
    </div>
  );
}
