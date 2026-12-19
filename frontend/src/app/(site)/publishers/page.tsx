import type { Metadata } from "next";
import Link from "next/link";
import { Unavailable } from "@/components/catalogue/Unavailable";
import { getPublishers } from "@/lib/catalogue";

export const metadata: Metadata = {
  title: "Publishers — OpenAgentNet",
  description: "Companies, labs and developers behind the AI models, agents and tools in the catalogue.",
  alternates: { canonical: "/publishers" },
};

export default async function PublishersPage() {
  const data = await getPublishers();
  if (!data) return <Unavailable />;
  return (
    <div className="s-page">
      <section className="s-page-head">
        <span className="s-eyebrow">Publishers</span>
        <h1>Who builds it.</h1>
        <p className="s-lead">
          {data.publishers.length.toLocaleString()} publishers. Publishers can{" "}
          <Link href="/explore/claim" className="s-link">
            claim their listings
          </Link>{" "}
          and keep them current.
        </p>
      </section>
      <ul className="s-pub-list">
        {data.publishers.map((p) => (
          <li key={p.slug}>
            <Link href={`/publishers/${p.slug}`}>
              <span>{p.name}</span>
              <span className="s-muted">{p.count}</span>
            </Link>
          </li>
        ))}
      </ul>
    </div>
  );
}
