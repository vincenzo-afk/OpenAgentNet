import { NextRequest, NextResponse } from "next/server";

/**
 * Sign-ins of agents, publishers and moderators are kept in cookies that no script on a page can read. The browser asks this site, and this site adds
 * the sign-in before passing the request on to the API. Server side only.
 */
export const API = (process.env.API_BASE_URL || "http://localhost:8000/v1").replace(/\/+$/, "");

const DAY = 86_400;
interface Rule {
  /** What this sign-in may be used for: paths below the API's /v1. */
  paths: RegExp;
  header: (secret: string) => [string, string];
  /** Seconds, or none to end with the browser session. */
  age?: number;
}
const bearer = (t: string): [string, string] => ["Authorization", `Bearer ${t}`];
export const KINDS: Record<string, Rule> = {
  hub: { paths: /^(agents|discover|marketplace|memory|messages|negotiations|tasks|teams|trust|workflows)(\/|$)/, header: bearer, age: 7 * DAY },
  publisher: { paths: /^catalogue\/publisher\//, header: bearer },
  moderator: { paths: /^(catalogue|intel|profiles)\/moderation(\/|$)|^security\/platform(\/|$)/, header: bearer },
};
/**
 * What a person may use with their own sign-in. Clerk holds that sign-in: the page asks Clerk for a pass that lasts a
 * minute and sends it along, and nothing about it is kept here.
 */
export const PERSON = {
  paths: /^computers\/(pass|jobs|[\w-]+\/jobs)$|^meshes(\/[\w-]+){0,3}$|^friends(\/[\w-]+)?$|^profiles$|^profiles\/(me|messages)(\/|$)|^security(\/|$)|^intel\/account(\/|$)/,
  header: "X-Clerk-Token",
};
const secretName = (kind: string) => `oan_s_${kind}`;
const markName = (kind: string) => `oan_in_${kind}`;

/**
 * Only our own pages may use these addresses. A page elsewhere cannot send the extra header without a permission
 * this site never gives, and its requests carry no cookies anyway (SameSite=Strict).
 */
export function refuse(req: NextRequest): NextResponse | null {
  const site = req.headers.get("sec-fetch-site");
  if (req.headers.get("x-oan") === "1" && (!site || site === "same-origin")) return null;
  return NextResponse.json({ detail: "Not allowed from here" }, { status: 403 });
}

export const secretOf = (req: NextRequest, kind: string) => req.cookies.get(secretName(kind))?.value;

export function keep(req: NextRequest, res: NextResponse, kind: string, secret: string) {
  const https = (req.headers.get("x-forwarded-proto") || req.nextUrl.protocol).split(",")[0].trim().startsWith("https");
  const same = { sameSite: "strict" as const, secure: https, maxAge: KINDS[kind].age };
  res.cookies.set(secretName(kind), secret, { ...same, httpOnly: true, path: "/api" });
  res.cookies.set(markName(kind), mark(kind, secret), { ...same, path: "/" });
}
export function forget(res: NextResponse, kind: string) {
  res.cookies.set(secretName(kind), "", { path: "/api", maxAge: 0, httpOnly: true, sameSite: "strict" });
  res.cookies.set(markName(kind), "", { path: "/", maxAge: 0, sameSite: "strict" });
}

/** What pages may know: that someone is signed in, and for a publisher which listing it is for. Never the secret. */
function mark(kind: string, secret: string): string {
  if (kind !== "publisher") return "1";
  try {
    const slug = JSON.parse(Buffer.from(secret.split(".")[1], "base64url").toString()).resource_slug;
    return typeof slug === "string" && /^[\w.-]{1,200}$/.test(slug) ? slug : "1";
  } catch {
    return "1";
  }
}
