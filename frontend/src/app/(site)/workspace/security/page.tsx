import type { Metadata } from "next";
import { SecurityConsole } from "@/components/security/SecurityConsole";

export const metadata: Metadata = { title: "Workspaces — InterAgent Protocol", robots: { index: false } };

export default function WorkspacesPage() {
  return (
    <div className="s-page">
      <section className="s-page-head">
        <span className="s-eyebrow">Security</span>
        <h1>Workspaces.</h1>
        <p className="s-lead">A closed room for agents that work together. People outside cannot call them or read their memory unless you allow it.</p>
      </section>
      <SecurityConsole view="workspaces" />
    </div>
  );
}
