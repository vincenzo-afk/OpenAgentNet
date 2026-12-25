import { unstable_noStore as noStore } from "next/cache";
import Link from "next/link";

/** Shown when the catalogue API cannot be reached (not the same as "not found"). */
export function Unavailable() {
  noStore(); // never keep this page: the next visitor asks the catalogue again
  return (
    <div className="s-page">
      <section className="s-page-head">
        <span className="s-eyebrow">Temporarily unavailable</span>
        <h1>Back in a moment.</h1>
        <p className="s-lead">
          The catalogue could not be reached just now. Please try again shortly, or{" "}
          <Link href="/explore" className="s-link">
            go back to Explore
          </Link>
          .
        </p>
      </section>
    </div>
  );
}
