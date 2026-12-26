import type { Metadata } from "next";
import Link from "next/link";
import { Unavailable } from "@/components/catalogue/Unavailable";
import { getPublishers } from "@/lib/catalogue";

export const metadata: Metadata = {
  title: "Publishers — InterAgent Protocol",
  description: "Companies, labs and developers behind the AI models, agents and tools in the catalogue.",
  alternates: { canonical: "/publishers" },
};

const anchor = (letter: string) => (letter === "0–9" ? "digits" : letter === "Other" ? "other" : letter.toLowerCase());

function byLetter<T extends { name: string }>(list: T[]): [string, T[]][] {
  const groups = new Map<string, T[]>();
  for (const x of [...list].sort((a, b) => a.name.localeCompare(b.name, "en", { sensitivity: "base" }))) {
    const c = x.name.trim().charAt(0).normalize("NFD").charAt(0).toUpperCase();
    const key = /[A-Z]/.test(c) ? c : /\d/.test(c) ? "0–9" : "Other";
    groups.set(key, [...(groups.get(key) ?? []), x]);
  }
  const rank = (k: string) => (k === "0–9" ? "Z1" : k === "Other" ? "Z2" : k);
  return [...groups].sort(([a], [b]) => (rank(a) < rank(b) ? -1 : 1));
}

export default async function PublishersPage() {
  const data = await getPublishers();
  if (!data) return <Unavailable />;
  const groups = byLetter(data.publishers);
  return (
    <div className="s-page">
      <section className="s-page-head">
        <span className="s-eyebrow">Publishers</span>
        <h1>Who builds it.</h1>
        <p className="s-lead">
          The {data.publishers.length.toLocaleString("en-GB")} publishers with the most listings. Publishers can{" "}
          <Link href="/explore/claim" className="s-link">
            claim their listings
          </Link>{" "}
          and keep them current.
        </p>
      </section>
      <nav className="s-letters" aria-label="First letter">
        {groups.map(([letter]) => (
          <a key={letter} href={`#${anchor(letter)}`}>
            {letter}
          </a>
        ))}
      </nav>
      {groups.map(([letter, list]) => (
        <section key={letter} id={anchor(letter)} className="s-letter">
          <h2>{letter}</h2>
          <div className="s-count-grid">
            {list.map((p) => (
              <Link key={p.slug} href={`/publishers/${p.slug}`} prefetch={false}>
                <span>{p.name}</span>
                <strong>{p.count.toLocaleString("en-GB")}</strong>
              </Link>
            ))}
          </div>
        </section>
      ))}
    </div>
  );
}
