import type { Metadata } from "next";
import { Suspense } from "react";
import { YouTabs } from "@/components/intel/YouTabs";
import { FriendsView } from "@/components/profiles/Friends";
import { Loader } from "@/components/site/Loader";

export const metadata: Metadata = { title: "Friends — InterAgent Protocol", robots: { index: false } };

export default function Page() {
  return (
    <div className="s-page">
      <section className="s-page-head">
        <h1>Friends.</h1>
        <p className="s-lead">Add people you know. Once you both say yes, your computers can work for each other, and you are asked before each job.</p>
      </section>
      <YouTabs />
      <Suspense fallback={<Loader text="Opening your friends" />}>
        <FriendsView />
      </Suspense>
    </div>
  );
}
