import type { Metadata } from "next";
import { ArenaTabs } from "@/components/arena/Bits";
import { ClimbChart } from "@/components/arena/Climb";
import { Unavailable } from "@/components/catalogue/Unavailable";
import { getProgress } from "@/lib/arena";

export const metadata: Metadata = {
  title: "How fast AI models get better — InterAgent Protocol",
  description: "The best published score of each benchmark over time, with the model behind every step and, where known, what people reach.",
  alternates: { canonical: "/arena/progress" },
};

export default async function ProgressPage() {
  const data = await getProgress();
  if (!data) return <Unavailable />;
  return (
    <div className="s-page">
      <section className="s-page-head">
        <span className="s-eyebrow">Progress</span>
        <h1>How fast do models get better?</h1>
        <p className="s-lead">The best published score in {data.items.length} tests over time. A flat line near the top means the test has become too easy.</p>
      </section>
      <ArenaTabs here="/arena/progress" />
      {data.items.length ? <ClimbChart items={data.items} /> : <p className="s-empty">No test has enough dated results yet.</p>}
    </div>
  );
}
