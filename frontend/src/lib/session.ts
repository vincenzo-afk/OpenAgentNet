"use client";

/**
 * Signing in and out. The secret itself lives in a cookie that scripts cannot read (see lib/serverSession.ts);
 * a page only knows whether there is one, from a second cookie that says so.
 */
export type Kind = "hub" | "profile" | "account" | "publisher" | "moderator";

/** Null when signed out. For a publisher it is the listing they may edit. */
export function signedIn(kind: Kind): string | null {
  if (typeof document === "undefined") return null;
  const found = document.cookie.split("; ").find((c) => c.startsWith(`oan_in_${kind}=`));
  return found ? decodeURIComponent(found.slice(found.indexOf("=") + 1)) || null : null;
}

const changed = () => window.dispatchEvent(new Event("oan-session"));
async function session(init: RequestInit, query = "") {
  const r = await fetch(`/api/session${query}`, { ...init, headers: { "Content-Type": "application/json", "X-OAN": "1" } }).catch(() => null);
  if (!r?.ok) throw new Error(r?.status === 422 ? "This does not look like a sign-in." : "Could not reach OpenAgentNet. Try again in a moment.");
  changed();
}
export const signIn = (kind: Kind, token: string) => session({ method: "POST", body: JSON.stringify({ kind, token }) });
export const signOut = (kind: Kind) => session({ method: "DELETE" }, `?kind=${kind}`);

/** Call the API as whoever is signed in. `path` starts with a slash and is below /v1. */
export function authed(as: Kind | Kind[], path: string, init: RequestInit = {}): Promise<Response> {
  const headers: Record<string, string> = { "X-OAN": "1", "X-OAN-As": String(as) };
  if (init.body) headers["Content-Type"] = "application/json";
  return fetch(`/api/oan${path}`, { cache: "no-store", ...init, headers });
}

const OLD: [Kind, "localStorage" | "sessionStorage", string][] = [
  ["hub", "localStorage", "oan_token"],
  ["profile", "localStorage", "oan.profile.v1"],
  ["account", "localStorage", "oan.account.v1"],
  ["publisher", "sessionStorage", "oan_publisher_token"],
  ["moderator", "sessionStorage", "oan_moderator_token"],
];
let moving: Promise<void> | undefined;
/** Earlier versions kept sign-ins where every script on the page could read them. Move those over, once. */
export function moveOldSignIns(): Promise<void> {
  return (moving ??= (async () => {
    for (const [kind, where, key] of OLD) {
      try {
        const token = window[where].getItem(key);
        if (!token) continue;
        if (!signedIn(kind)) await signIn(kind, token).catch((e: Error) => {
          if (!e.message.startsWith("This does not")) throw e; // keep it for the next visit when the site could not be reached
        });
        window[where].removeItem(key);
      } catch {
        /* storage is off, or the site could not be reached */
      }
    }
  })());
}
