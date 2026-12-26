"use client";

import { clerk, isPerson, personToken } from "@/lib/clerk";

/**
 * Signing in and out. A person ("profile") signs in with Clerk, see lib/clerk.ts. For the others the secret itself lives in a cookie that scripts cannot read (see lib/serverSession.ts);
 * a page only knows whether there is one, from a second cookie that says so.
 */
export type Kind = "hub" | "profile" | "publisher" | "moderator";

/** Null when signed out. For a publisher it is the listing they may edit. */
export function signedIn(kind: Kind): string | null {
  if (typeof document === "undefined") return null;
  if (kind === "profile") return isPerson() ? "1" : null;
  const found = document.cookie.split("; ").find((c) => c.startsWith(`oan_in_${kind}=`));
  return found ? decodeURIComponent(found.slice(found.indexOf("=") + 1)) || null : null;
}

const changed = () => window.dispatchEvent(new Event("iap-session"));
async function session(init: RequestInit, query = "") {
  const r = await fetch(`/api/session${query}`, { ...init, headers: { "Content-Type": "application/json", "X-IAP": "1" } }).catch(() => null);
  if (!r?.ok) throw new Error(r?.status === 422 ? "This does not look like a sign-in." : "Could not reach InterAgent Protocol. Try again in a moment.");
  changed();
}
export const signIn = (kind: Exclude<Kind, "profile">, token: string) => session({ method: "POST", body: JSON.stringify({ kind, token }) });
export const signOut = async (kind: Kind) => (kind === "profile" ? (await clerk()).signOut() : session({ method: "DELETE" }, `?kind=${kind}`));

/** Call the API as whoever is signed in. `path` starts with a slash and is below /v1. */
export async function authed(as: Kind, path: string, init: RequestInit = {}): Promise<Response> {
  const headers: Record<string, string> = { "X-IAP": "1", "X-IAP-As": as };
  if (as === "profile") {
    const pass = await personToken();
    if (!pass) return Response.json({ detail: "Sign in first" }, { status: 401 });
    headers["X-Clerk-Token"] = pass;
  }
  if (init.body) headers["Content-Type"] = "application/json";
  return fetch(`/api/iap${path}`, { cache: "no-store", ...init, headers });
}

const OLD: [Exclude<Kind, "profile">, "localStorage" | "sessionStorage", string][] = [
  ["hub", "localStorage", "oan_token"],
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
