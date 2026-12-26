import type { Metadata } from "next";
import { Suspense } from "react";
import { ClaimFlow } from "@/components/moderation/ClaimFlow";

export const metadata: Metadata = {
  title: "Claim a listing — InterAgent Protocol",
  description: "Publishers prove they control a listing's website or repository, then keep its details up to date.",
  robots: { index: false, follow: true },
};

export default function ClaimPage() {
  return (
    <div className="s-page">
      <section className="s-page-head">
        <span className="s-eyebrow">For publishers</span>
        <h1>
          Claim your
          <br />
          <span className="s-outline-text">listing.</span>
        </h1>
        <p className="s-lead">
          Prove you control the listing&apos;s website or GitHub repository by publishing a one-time code. Then you
          can update its description, docs link, install command and details. Licence and links stay with moderators.
        </p>
      </section>
      <Suspense>
        <ClaimFlow />
      </Suspense>
    </div>
  );
}
