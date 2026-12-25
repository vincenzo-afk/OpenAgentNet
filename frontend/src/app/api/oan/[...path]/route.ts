import { NextRequest, NextResponse } from "next/server";
import { API, keep, KINDS, refuse, secretOf } from "@/lib/serverSession";

export const dynamic = "force-dynamic";
export const runtime = "nodejs";

const MAX_BODY = 1_048_576;

/** Pass a request on to the API with the sign-ins it asks for. The host is fixed; only known paths are passed on. */
async function pass(req: NextRequest, { params }: { params: Promise<{ path: string[] }> }) {
  const no = refuse(req);
  if (no) return no;
  const parts = (await params).path;
  const kinds = (req.headers.get("x-oan-as") || "").split(",");
  const path = parts.map(encodeURIComponent).join("/");
  if (parts.some((p) => !p || p === "." || p === ".." || /[/\\\0]/.test(p)) || !kinds.every((k) => Object.hasOwn(KINDS, k) && KINDS[k].paths.test(path)))
    return NextResponse.json({ detail: "Not found" }, { status: 404 });

  const headers = new Headers({ Accept: req.headers.get("accept") || "*/*" });
  for (const kind of kinds) {
    const secret = secretOf(req, kind);
    if (!secret) return NextResponse.json({ detail: "Sign in first" }, { status: 401 });
    headers.set(...KINDS[kind].header(secret));
  }
  // The last address is the one the nearest server saw; earlier ones are only claims.
  const visitor = req.headers.get("x-forwarded-for")?.split(",").pop()?.trim();
  if (visitor) {
    headers.set("X-Forwarded-For", visitor);
    // Where the network between here and the API writes that header itself, the API believes this one instead.
    if (process.env.OAN_SITE_SECRET) {
      headers.set("X-Oan-Visitor", visitor);
      headers.set("X-Oan-Site", process.env.OAN_SITE_SECRET);
    }
  }

  let body: ArrayBuffer | undefined;
  if (req.method !== "GET" && req.method !== "HEAD") {
    if (Number(req.headers.get("content-length") || 0) > MAX_BODY) return NextResponse.json({ detail: "Too large" }, { status: 413 });
    body = await req.arrayBuffer();
    if (body.byteLength > MAX_BODY) return NextResponse.json({ detail: "Too large" }, { status: 413 });
    if (body.byteLength) headers.set("Content-Type", req.headers.get("content-type") || "application/json");
    else body = undefined;
  }
  let up: Response;
  try {
    up = await fetch(`${API}/${path}${req.nextUrl.search}`, { method: req.method, headers, body, signal: req.signal, cache: "no-store", redirect: "manual" });
  } catch {
    return NextResponse.json({ detail: "Could not reach OpenAgentNet. Try again in a moment." }, { status: 502 });
  }
  // "no-transform" keeps the live message stream from being held back for compression.
  const out = new Headers({ "Cache-Control": "no-store, no-transform" });
  for (const name of ["content-type", "retry-after"]) if (up.headers.has(name)) out.set(name, up.headers.get(name)!);
  if (path === "profiles/me/key" && up.ok) {
    // The old key has just stopped working, so the new one is kept before the page hears of it.
    const made = (await up.json()) as { key: string };
    const res = NextResponse.json(made, { headers: out });
    keep(req, res, "profile", made.key);
    return res;
  }
  const res = new NextResponse([204, 304].includes(up.status) ? null : up.body, { status: up.status, headers: out });
  // Whoever keeps coming back stays signed in.
  if (up.ok && req.method === "GET" && (path === "profiles/me" || path === "intel/account")) keep(req, res, kinds[0], secretOf(req, kinds[0])!);
  return res;
}

export { pass as GET, pass as POST, pass as PUT, pass as PATCH, pass as DELETE };
