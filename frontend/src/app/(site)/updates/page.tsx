import type { Metadata } from "next";
import { UpdatesView } from "@/components/intel/UpdatesView";
import { YouTabs } from "@/components/intel/YouTabs";

export const metadata: Metadata = { title: "Updates — InterAgent Protocol", robots: { index: false } };

export default function Page() {
  return (
    <div className="s-page">
      <section className="s-page-head">
        <h1>Updates for you.</h1>
        <p className="s-lead">What changed in the things you follow. This list is kept in this browser and nowhere else.</p>
      </section>
      <YouTabs />
      <UpdatesView />
    </div>
  );
}
