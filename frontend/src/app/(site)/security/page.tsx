import type { Metadata } from "next";
import Link from "next/link";
import { Unavailable } from "@/components/catalogue/Unavailable";
import { getSecurityFlagged } from "@/lib/intel";

export const metadata: Metadata = {
  title: "Security reports — InterAgent Protocol",
  description: "Resources where an automated security check found a problem, such as known advisories for the published package.",
  alternates: { canonical: "/security" },
};

export default async function SecurityPage() {
  const data = await getSecurityFlagged();
  if (!data) return <Unavailable />;
  return (
    <div className="s-page">
      <section className="s-page-head">
        <span className="s-eyebrow">Security</span>
        <h1>Resources with a failed check.</h1>
        <p className="s-lead">
          Only checks that were run and failed are listed. A resource missing from this page has not necessarily been
          checked, and a listing is never an endorsement. Open a resource to see which checks exist for it.
        </p>
        <p className="s-toolbar">
          <Link href="/security/overview" className="s-btn s-btn-sm">Protect your agents</Link>
          <Link href="/security/check" className="s-btn s-btn-sm s-btn-ghost">Check a text</Link>
        </p>
      </section>
      {data.items.length === 0 ? (
        <p className="s-muted">No resource currently has a failed security check.</p>
      ) : (
        <ul className="s-feed">
          {data.items.map((r) => (
            <li key={r.slug}>
              <Link className="s-link" href={`/security/${r.slug}`}>{r.name}</Link>
              <p className="s-muted">
                {r.flagged} failed · {r.checked} of {r.checks.length} checks run
              </p>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
