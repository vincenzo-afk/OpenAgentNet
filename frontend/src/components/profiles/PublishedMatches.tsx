import Link from "next/link";
import { EntryRow } from "@/components/profiles/Rows";
import { getEntries } from "@/lib/profiles";

/** What visitors published that contains every word of a site-wide search. Nothing is shown when there is none. */
export async function PublishedMatches({ q }: { q: string }) {
  const found = await getEntries(`?q=${encodeURIComponent(q.slice(0, 80))}`);
  if (!found?.items.length) return null;
  return (
    <section className="s-res-section" aria-labelledby="published-matches">
      <h2 id="published-matches">Published here</h2>
      <ul className="s-feed s-free-list">
        {found.items.slice(0, 3).map((e) => (
          <EntryRow key={e.id} e={e} />
        ))}
      </ul>
      {found.total > 3 && (
        <p className="s-note">
          <Link href={`/published?q=${encodeURIComponent(q)}`} className="s-link">
            See all {found.total}
          </Link>
        </p>
      )}
    </section>
  );
}

/** The newest things people published, for a page that is about more than them. Hidden while there are none. */
export async function PublishedLately() {
  const found = await getEntries();
  if (!found?.items.length) return null;
  return (
    <section className="s-section" aria-labelledby="published-lately">
      <div className="s-shelf-head">
        <h2 id="published-lately">Published here</h2>
        <Link href="/published" className="s-link">
          See all →
        </Link>
      </div>
      <ul className="s-feed">
        {found.items.slice(0, 4).map((e) => (
          <EntryRow key={e.id} e={e} />
        ))}
      </ul>
    </section>
  );
}
