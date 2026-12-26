import type { Metadata } from "next";
import { YouTabs } from "@/components/intel/YouTabs";
import { MeshView } from "@/components/profiles/Mesh";

export const metadata: Metadata = { title: "Mesh — InterAgent Protocol", robots: { index: false }, referrer: "no-referrer" };

export default function Page() {
  return (
    <div className="s-page">
      <section className="s-page-head">
        <h1>Mesh.</h1>
        <p className="s-lead">Every computer here can work for every other one. Send one link, and whoever joins is part of it.</p>
      </section>
      <YouTabs />
      <MeshView />
    </div>
  );
}
