"use client";

import Link from "next/link";
import { FormEvent, ReactNode, useCallback, useEffect, useState } from "react";
import { ask } from "@/lib/ask";
import { VIEWS, type View } from "@/lib/security";
import { moveOldSignIns, signedIn, signIn, signOut, type Kind } from "@/lib/session";
import { Agents, Quarantine } from "./Agents";
import { Audit, Events, Incidents, Overview, Permissions } from "./Records";
import { CheckText } from "./CheckText";
import { Operator } from "./Operator";
import { Policies, Spaces } from "./Policies";

/** Shows what is inside only to whoever is signed in; otherwise asks for the key. */
function Gate({ as, children }: { as: Extract<Kind, "profile" | "moderator">; children: ReactNode }) {
  const [state, setState] = useState<"loading" | "out" | "in">("loading");
  const [error, setError] = useState("");
  const look = useCallback(() => setState(signedIn(as) ? "in" : "out"), [as]);
  useEffect(() => {
    void moveOldSignIns().then(look);
    window.addEventListener("oan-session", look);
    return () => window.removeEventListener("oan-session", look);
  }, [look]);
  async function open(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const raw = String(new FormData(e.currentTarget).get("key") || "").trim();
    setError("");
    try {
      await signIn(as, as === "profile" ? raw.match(/oanp_[\w-]+/)?.[0] || raw.slice(0, 200) : raw);
      if (as === "profile") await ask("profile", "/profiles/me");
    } catch (err) {
      const e2 = err as Error & { status?: number };
      if (e2.status === 401) await signOut(as).catch(() => undefined);
      setError(e2.status === 401 ? "That key does not open a profile." : e2.message);
    }
  }
  if (state === "loading") return <p className="s-muted">Loading…</p>;
  if (state === "in")
    return (
      <>
        {children}
        {as === "moderator" && (
          <p><button type="button" className="s-btn s-btn-sm s-btn-ghost" onClick={() => void signOut(as)}>Sign out</button></p>
        )}
      </>
    );
  return (
    <form className="s-form s-mod-signin" onSubmit={open}>
      <label>
        {as === "profile" ? "Profile key" : "Operator token"}
        <small>{as === "profile" ? "Paste the key, or everything in the file you downloaded" : "Made on the server by whoever runs this network"}</small>
        <input name="key" type="password" required autoComplete="off" />
      </label>
      {error && <p className="s-error" role="alert">{error}</p>}
      <div className="s-mod-actions">
        <button className="s-btn s-btn-sm">Open</button>
        {as === "profile" && <Link href="/profile" className="s-btn s-btn-sm s-btn-ghost">Create a profile</Link>}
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
      {view === "check" ? <CheckText /> : view === "policies" ? <Policies /> : view === "operator" ? <Gate as="moderator"><Operator /></Gate> : <Gate as="profile">{Inside && <Inside />}</Gate>}
    </>
  );
}
