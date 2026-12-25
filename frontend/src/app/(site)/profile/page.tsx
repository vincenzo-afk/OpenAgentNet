import type { Metadata } from "next";
import { YouTabs } from "@/components/intel/YouTabs";
import { MyProfile } from "@/components/profiles/MyProfile";

export const metadata: Metadata = { title: "Your profile — OpenAgentNet", robots: { index: false } };

export default function Page() {
  return (
    <div className="s-page">
      <section className="s-page-head">
        <span className="s-eyebrow">Your profile</span>
        <h1>Show what you build.</h1>
        <p className="s-lead">
          A public page with the agents and tools you publish. Other people can follow it, and what you publish next reaches them.
        </p>
      </section>
      <YouTabs />
      <MyProfile />
    </div>
  );
}
