import type { Metadata } from "next";
import { ModerationConsole } from "@/components/moderation/ModerationConsole";

export const metadata: Metadata = {
  title: "Moderation — InterAgent Protocol",
  robots: { index: false, follow: false },
};

export default function ModeratePage() {
  return (
    <div className="s-page">
      <section className="s-page-head">
        <span className="s-eyebrow">Operators only</span>
        <h1>Moderation.</h1>
        <p className="s-lead">
          Review submissions, correct listings, record verification checks and link related resources. Every check
          you record is signed with your name and shown on the listing.
        </p>
      </section>
      <ModerationConsole />
    </div>
  );
}
