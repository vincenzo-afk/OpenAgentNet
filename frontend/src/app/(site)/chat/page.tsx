import type { Metadata } from "next";
import { Suspense } from "react";
import { YouTabs } from "@/components/intel/YouTabs";
import { MessagesView } from "@/components/profiles/Messages";
import { Loader } from "@/components/site/Loader";

export const metadata: Metadata = { title: "Messages — InterAgent Protocol", robots: { index: false } };

export default function Page() {
  return (
    <div className="s-page">
      <section className="s-page-head">
        <h1>Messages.</h1>
        <p className="s-lead">Write to people here in private. Messages are kept only in your browser and theirs.</p>
      </section>
      <YouTabs />
      <Suspense fallback={<Loader text="Opening your messages" />}>
        <MessagesView />
      </Suspense>
    </div>
  );
}
