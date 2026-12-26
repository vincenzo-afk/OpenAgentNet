import type { Metadata } from "next";
import { ArenaTabs } from "@/components/arena/Bits";
import { Runs } from "@/components/arena/Runs";

export const metadata: Metadata = { title: "Your runs — InterAgent Protocol", robots: { index: false } };

export default function RunsPage() {
  return (
    <div className="s-page">
      <section className="s-page-head">
        <span className="s-eyebrow">Runs</span>
        <h1>What changed since last time.</h1>
        <p className="s-lead">Results you saved, kept in this browser only. Runs with the same questions and the same scoring are compared.</p>
      </section>
      <ArenaTabs here="/arena/runs" />
      <Runs />
    </div>
  );
}
