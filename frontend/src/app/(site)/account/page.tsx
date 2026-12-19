import type { Metadata } from "next";
import { AccountView } from "@/components/intel/Account";

export const metadata: Metadata = { title: "Account — OpenAgentNet", robots: { index: false } };

export default function AccountPage() {
  return (
    <div className="s-page">
      <section className="s-page-head">
        <span className="s-eyebrow">Account</span>
        <h1>Get what you follow by email.</h1>
        <p className="s-lead">
          Optional. Following works without an account; an account keeps your follows across browsers and sends a daily
          or weekly email listing new releases, papers and hackathons for them.
        </p>
      </section>
      <AccountView />
    </div>
  );
}
