"use client";

/**
 * Who a person is. Clerk keeps that: address, password and sessions are on its side only, and this site asks it for
 * a pass that lasts a minute. Its code is fetched from Clerk's own address, and only when a page needs it, so pages
 * anyone may read stay as light as they were.
 */
const KEY = process.env.NEXT_PUBLIC_CLERK_PUBLISHABLE_KEY || "";

export interface ClerkUser {
  id: string;
  fullName: string | null;
  primaryEmailAddress: { emailAddress: string } | null;
}
type Mount = (node: HTMLDivElement, props?: Record<string, unknown>) => void;
export interface ClerkApp {
  load(options: Record<string, unknown>): Promise<void>;
  user: ClerkUser | null | undefined;
  session: { getToken(): Promise<string | null> } | null | undefined;
  addListener(fn: () => void): () => void;
  signOut(): Promise<void>;
  openUserProfile(props?: Record<string, unknown>): void;
  mountSignIn: Mount;
  unmountSignIn: (node: HTMLDivElement) => void;
  mountAPIKeys: Mount;
  unmountAPIKeys: (node: HTMLDivElement) => void;
}
declare global {
  interface Window {
    Clerk?: ClerkApp;
    __internal_ClerkUICtor?: unknown;
  }
}

/** Clerk's address for this site is written inside the public key. */
function host(): string | null {
  try {
    const name = atob(KEY.split("_")[2] || "").replace(/\$$/, "");
    return /^pk_(test|live)_/.test(KEY) && /^[a-z0-9.-]+\.[a-z]+$/i.test(name) ? name : null;
  } catch {
    return null;
  }
}
/** Whether this copy of the site can sign people in at all. */
export const canSignIn = () => host() !== null;

/** Whether somebody is signed in here, without loading anything: Clerk leaves the time of the sign-in in a cookie. */
export const isPerson = () => canSignIn() && typeof document !== "undefined" && /(?:^|; )__client_uat(?:_[\w-]+)?=[1-9]/.test(document.cookie);

function script(src: string, key?: string) {
  return new Promise<void>((ok, no) => {
    const s = document.createElement("script");
    s.src = src;
    s.async = true;
    s.crossOrigin = "anonymous";
    if (key) s.dataset.clerkPublishableKey = key;
    s.onload = () => ok();
    s.onerror = () => {
      s.remove();
      no(new Error("The sign-in service did not answer. Try again in a moment."));
    };
    document.head.appendChild(s);
  });
}

const LOOK = {
  variables: {
    colorPrimary: "#ffffff",
    colorPrimaryForeground: "#000000",
    colorBackground: "#0a0a0a",
    colorForeground: "#ffffff",
    colorMutedForeground: "#a3a3a3",
    colorMuted: "#161616",
    colorNeutral: "#ffffff",
    colorInput: "#111111",
    colorInputForeground: "#ffffff",
    colorDanger: "#ffffff",
    borderRadius: "10px",
    fontFamily: "inherit",
  },
};

let loading: Promise<ClerkApp> | undefined;
/** Clerk, ready to use. A failure is not remembered, so the next call tries again. */
export function clerk(): Promise<ClerkApp> {
  return (loading ??= (async () => {
    const at = host();
    if (!at) throw new Error("Sign-in is not set up here yet.");
    await Promise.all([script(`https://${at}/npm/@clerk/ui@1/dist/ui.browser.js`), script(`https://${at}/npm/@clerk/clerk-js@6/dist/clerk.browser.js`, KEY)]);
    const app = window.Clerk;
    if (!app) throw new Error("The sign-in service did not answer. Try again in a moment.");
    await app.load({ ui: { ClerkUI: window.__internal_ClerkUICtor }, appearance: LOOK, signInUrl: "/account", signUpUrl: "/account", afterSignOutUrl: "/account" });
    let last = app.user?.id;
    app.addListener(() => {
      if (app.user?.id === last) return;
      last = app.user?.id;
      if (!last) localStorage.removeItem("oan.chat.me"); // messages stop arriving for whoever left
      window.dispatchEvent(new Event("iap-session"));
    });
    return app;
  })().catch((e: Error) => {
    loading = undefined;
    throw e;
  }));
}

/** A pass for one request, or null when nobody is signed in. */
export async function personToken(): Promise<string | null> {
  if (!canSignIn()) return null;
  return (await (await clerk()).session?.getToken()) ?? null;
}
