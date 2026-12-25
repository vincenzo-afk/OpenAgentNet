"use client";

import Link from "next/link";

export default function SiteError({ reset }: { error: Error; reset: () => void }) {
  return (
    <div className="s-page">
      <section className="s-page-head" role="alert">
        <h1>Something went wrong.</h1>
        <p className="s-lead">It is a problem on our side, not yours. What you saved is still safe in this browser.</p>
        <div className="s-toolbar">
          <button type="button" className="s-btn" onClick={reset}>
            Try again
          </button>
          <Link href="/" className="s-btn s-btn-ghost">
            Go to the start page
          </Link>
        </div>
      </section>
    </div>
  );
}
