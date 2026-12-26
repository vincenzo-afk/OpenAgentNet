import type { Metadata } from "next";
import Link from "next/link";
import { YouTabs } from "@/components/intel/YouTabs";
import { ForYouView } from "@/components/intel/ForYou";

export const metadata: Metadata = { title: "For you — InterAgent Protocol", robots: { index: false } };

export default function Page() {
  return (
    <div className="s-page">
      <section className="s-page-head">
        <span className="s-eyebrow">For you</span>
        <h1>What is new for you.</h1>
        <p className="s-lead">
          The latest from the topics, people and makers you follow. What you follow is kept in this browser only, unless you <Link href="/account" className="s-link">ask for it by email</Link>.
        </p>
      </section>
      <YouTabs />
      <ForYouView />
    </div>
  );
}
