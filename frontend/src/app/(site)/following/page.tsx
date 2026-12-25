import type { Metadata } from "next";
import { YouTabs } from "@/components/intel/YouTabs";
import { ForYouView } from "@/components/intel/ForYou";

export const metadata: Metadata = { title: "For you — OpenAgentNet", robots: { index: false } };

export default function Page() {
  return (
    <div className="s-page">
      <section className="s-page-head">
        <span className="s-eyebrow">For you</span>
        <h1>What is new for you.</h1>
        <p className="s-lead">
          New listings, releases, papers and news from the topics, people and publishers you follow. What you follow is kept in this browser only, unless you <a href="/account" className="s-link">ask for it by email</a>.
        </p>
      </section>
      <YouTabs />
      <ForYouView />
    </div>
  );
}
