import { NextRequest, NextResponse } from "next/server";
import { API, KINDS, PERSON, refuse, secretOf } from "@/lib/serverSession";

export const dynamic = "force-dynamic";
export const runtime = "nodejs";

const MAX_BODY = 1_048_576;

/** Pass a request on to the API with the sign-ins it asks for. The host is fixed; only known paths are passed on. */
async function pass(req: NextRequest, { params }: { params: Promise<{ path: string[] }> }) {
  const no = refuse(req);
  if (no) return no;
  const parts = (await params).path;
  const kinds = (req.headers.get("x-iap-as") || "").split(",");
  const path = parts.map(encodeURIComponent).join("/");
  if (parts.some((p) => !p || p === "." || p === ".." || /[/\\\0]/.test(p)) || !kinds.every((k) => (k === "profile" ? PERSON : Object.hasOwn(KINDS, k) ? KINDS[k] : null)?.paths.test(path)))
    return NextResponse.json({ detail: "Not found" }, { status: 404 });

  const headers = new Headers({ Accept: req.headers.get("accept") || "*/*" });
  for (const kind of kinds) {
    if (kind === "profile") {
      const pass = req.headers.get(PERSON.header);
      if (!pass || !/^[\w.-]{20,4000}$/.test(pass)) return NextResponse.json({ detail: "Sign in first" }, { status: 401 });
      headers.set(PERSON.header, pass);
      continue;
    }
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
      headers.set("X-Iap-Visitor", visitor);
      headers.set("X-Iap-Site", process.env.OAN_SITE_SECRET);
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
    return NextResponse.json({ detail: "Could not reach InterAgent Protocol. Try again in a moment." }, { status: 502 });
  }
  // "no-transform" keeps the live message stream from being held back for compression.
  const out = new Headers({ "Cache-Control": "no-store, no-transform" });
  for (const name of ["content-type", "retry-after"]) if (up.headers.has(name)) out.set(name, up.headers.get(name)!);
  return new NextResponse([204, 304].includes(up.status) ? null : up.body, { status: up.status, headers: out });
}

export { pass as GET, pass as POST, pass as PUT, pass as PATCH, pass as DELETE };
