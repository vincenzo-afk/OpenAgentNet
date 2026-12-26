"use client";

import Link from "next/link";
import { FormEvent, ReactNode, useCallback, useEffect, useState } from "react";
import { MemberOnly } from "@/components/profiles/MyProfile";
import { VIEWS, type View } from "@/lib/security";
import { moveOldSignIns, signedIn, signIn, signOut } from "@/lib/session";
import { Agents, Quarantine } from "./Agents";
import { Audit, Events, Incidents, Overview, Permissions } from "./Records";
import { CheckText } from "./CheckText";
import { Operator } from "./Operator";
import { Policies, Spaces } from "./Policies";

/** Shows what is inside only to a signed-in operator; otherwise asks for the token. */
function OperatorOnly({ children }: { children: ReactNode }) {
  const [state, setState] = useState<"loading" | "out" | "in">("loading");
  const [error, setError] = useState("");
  const look = useCallback(() => setState(signedIn("moderator") ? "in" : "out"), []);
  useEffect(() => {
    void moveOldSignIns().then(look);
    window.addEventListener("oan-session", look);
    return () => window.removeEventListener("oan-session", look);
  }, [look]);
  function open(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    setError("");
    signIn("moderator", String(new FormData(e.currentTarget).get("key") || "").trim()).catch((err: Error) => setError(err.message));
  }
  if (state === "loading") return <p className="s-muted">Loading…</p>;
  if (state === "in")
    return (
      <>
        {children}
        <p><button type="button" className="s-btn s-btn-sm s-btn-ghost" onClick={() => void signOut("moderator")}>Sign out</button></p>
      </>
    );
  return (
    <form className="s-form s-mod-signin" onSubmit={open}>
      <label>
        Operator token
        <small>Made on the server by whoever runs this network</small>
        <input name="key" type="password" required autoComplete="off" />
      </label>
      {error && <p className="s-error" role="alert">{error}</p>}
      <div className="s-mod-actions">
        <button className="s-btn s-btn-sm">Open</button>
      </div>
    </form>
  );
}

const PRIVATE: Partial<Record<View, () => ReactNode>> = {
  overview: Overview, agents: () => <Agents />, permissions: Permissions, quarantine: Quarantine, events: Events, incidents: Incidents, audit: Audit,
};

export function SecurityConsole({ view }: { view: View | "workspaces" }) {
  const Inside = view === "workspaces" ? Spaces : PRIVATE[view];
  return (
    <>
      <nav className="s-chips" aria-label="Security pages">
        {(Object.keys(VIEWS) as View[]).map((v) => (
          <Link key={v} href={`/security/${v}`} className={v === view ? "is-on" : ""} aria-current={v === view ? "page" : undefined}>{VIEWS[v][0]}</Link>
        ))}
        <Link href="/workspace/security" className={view === "workspaces" ? "is-on" : ""} aria-current={view === "workspaces" ? "page" : undefined}>Workspaces</Link>
      </nav>
      {view === "check" ? <CheckText /> : view === "policies" ? <Policies /> : view === "operator" ? <OperatorOnly><Operator /></OperatorOnly> : <MemberOnly why="Sign in to see your agents.">{Inside && <Inside />}</MemberOnly>}
    </>
  );
}
