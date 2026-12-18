import type { Metadata } from "next";
import { FollowingView } from "@/components/intel/Tracking";

export const metadata: Metadata = { title: "Following — OpenAgentNet", robots: { index: false } };

export default function FollowingPage() {
  return (
    <div className="s-page">
      <section className="s-page-head">
        <span className="s-eyebrow">Following</span>
        <h1>Your tracked items.</h1>
        <p className="s-lead">
          Follows, saved items and reading status are kept in this browser only. There is no account and nothing is sent
          to OpenAgentNet. For updates elsewhere, use the{" "}
          <a href="/feeds/releases.xml" className="s-link">
            releases
          </a>{" "}
          and{" "}
          <a href="/feeds/papers.xml" className="s-link">
            papers
          </a>{" "}
          Atom feeds or the{" "}
          <a href="/feeds/hackathons.ics" className="s-link">
            hackathon calendar
          </a>
          .
        </p>
      </section>
      <FollowingView />
    </div>
  );
}
