import { heading } from "@/lib/catalogue";
import { readJson } from "@/lib/clean";
import { API_BASE_URL } from "@/lib/hub";
import { authed, type Kind } from "@/lib/session";

export type Refusal = Error & { status?: number };

/** Calls the API below /v1 as whoever is signed in, or as nobody, and turns a refusal into words. */
export async function ask<T>(as: Kind | Kind[] | null, path: string, method = "GET", body?: unknown): Promise<T> {
  const init = { method, body: body === undefined ? undefined : JSON.stringify(body) };
  let r: Response;
  try {
    r = as ? await authed(as, path, init) : await fetch(API_BASE_URL + path, { ...init, headers: init.body ? { "Content-Type": "application/json" } : {} });
  } catch {
    throw new Error("Could not reach OpenAgentNet. Try again in a moment.");
  }
  if (r.status === 204) return undefined as T;
  if (r.ok) return readJson<T>(r);
  if (r.status === 429) throw Object.assign(new Error("Too many requests in a short time. Try again later."), { status: 429 });
  const d = (await r.json().catch(() => ({}))).detail as string | { loc: string[]; msg: string }[] | undefined;
  const words =
    typeof d === "string" ? d : d?.[0] ? `${heading(String(d[0].loc.filter((x) => typeof x === "string" && x !== "body").pop() || ""))}: ${d[0].msg.replace(/^Value error, /, "")}` : `Error ${r.status}`;
  throw Object.assign(new Error(words), { status: r.status });
}
