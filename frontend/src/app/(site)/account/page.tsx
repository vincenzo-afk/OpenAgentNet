import type { Metadata } from "next";
import { YouTabs } from "@/components/intel/YouTabs";
import { AccountView } from "@/components/intel/Account";

export const metadata: Metadata = { title: "Account — InterAgent Protocol", robots: { index: false } };

export default function AccountPage() {
  return (
    <div className="s-page">
      <section className="s-page-head">
        <span className="s-eyebrow">Account</span>
        <h1>Your sign-in.</h1>
        <p className="s-lead">
          Optional. Searching, saving and following work without it. With it you get a page of your own, keys for your AI, and a daily or
          weekly email about what you follow.
        </p>
      </section>
      <YouTabs />
      <AccountView />
    </div>
  );
}
