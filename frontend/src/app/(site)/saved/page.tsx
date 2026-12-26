import type { Metadata } from "next";
import { YouTabs } from "@/components/intel/YouTabs";
import { SavedView } from "@/components/intel/SavedView";

export const metadata: Metadata = { title: "Saved — InterAgent Protocol", robots: { index: false } };

export default function Page() {
  return (
    <div className="s-page">
      <section className="s-page-head">
        <span className="s-eyebrow">Saved</span>
        <h1>Kept for later.</h1>
        <p className="s-lead">
          Everything you bookmarked, stored in this browser and nowhere else.
        </p>
      </section>
      <YouTabs />
      <SavedView />
    </div>
  );
}
