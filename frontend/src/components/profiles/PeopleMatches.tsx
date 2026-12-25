import Link from "next/link";
import { EntryRow } from "@/components/profiles/Rows";
import { getEntries } from "@/lib/profiles";

/** What members published that contains every word of a site-wide search. */
export async function PeopleMatches({ q }: { q: string }) {
  const found = await getEntries(`?q=${encodeURIComponent(q.slice(0, 80))}`);
  if (!found?.items.length) return null;
  return (
    <section className="s-res-section" aria-labelledby="people-matches">
      <h2 id="people-matches">Published by people here</h2>
      <ul className="s-feed s-free-list">
        {found.items.slice(0, 2).map((e) => (
          <EntryRow key={e.id} e={e} />
        ))}
      </ul>
      {found.total > 2 && (
        <p className="s-note">
          <Link href={`/people?q=${encodeURIComponent(q)}`} className="s-link">
            See all {found.total}
          </Link>
        </p>
      )}
    </section>
  );
}
