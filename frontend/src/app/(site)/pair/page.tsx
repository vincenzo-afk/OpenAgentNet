import type { Metadata } from "next";
import { Pair } from "@/components/site/Pair";

export const metadata: Metadata = { title: "Connect a computer — InterAgent Protocol", robots: { index: false }, referrer: "no-referrer" };

export default function PairPage() {
  return (
    <div className="s-page">
      <section className="s-page-head">
        <h1>Connect.</h1>
        <p className="s-lead">Say yes to the computer in front of you.</p>
      </section>
      <Pair />
    </div>
  );
}
