import type { Metadata } from "next";
import { ArenaTabs } from "@/components/arena/Bits";
import { Evaluate } from "@/components/arena/Evaluate";

export const metadata: Metadata = {
  title: "Score AI answers — InterAgent Protocol",
  description: "Bring the answers your models gave and see which model was right how often. Scored in your browser; nothing is uploaded.",
  alternates: { canonical: "/arena/evaluate" },
};

export default function EvaluatePage() {
  return (
    <div className="s-page">
      <section className="s-page-head">
        <span className="s-eyebrow">Score</span>
        <h1>Test on your own questions.</h1>
        <p className="s-lead">Bring the answers your models already gave. They are scored here in your browser with a fixed rule. Nothing is uploaded and no AI is asked.</p>
      </section>
      <ArenaTabs here="/arena/evaluate" />
      <Evaluate />
    </div>
  );
}
