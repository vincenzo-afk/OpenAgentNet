import Link from "next/link";
import { SearchBox } from "@/components/catalogue/SearchBox";

export default function NotFound() {
  return (
    <div className="s-page">
      <section className="s-page-head">
        <h1>We could not find that page.</h1>
        <p className="s-lead">It may have moved, or the link may have a typo. Search for it, or start from a goal.</p>
        <SearchBox />
        <div className="s-toolbar">
          <Link href="/start" className="s-btn">
            Pick a goal
          </Link>
          <Link href="/" className="s-btn s-btn-ghost">
            Go to the start page
          </Link>
        </div>
      </section>
    </div>
  );
}
