import { NextRequest, NextResponse } from "next/server";
import { forget, keep, KINDS, refuse } from "@/lib/serverSession";

export const dynamic = "force-dynamic";

/** Sign in: put a token the page was just given into a cookie it cannot read back. */
export async function POST(req: NextRequest) {
  const no = refuse(req);
  if (no) return no;
  const body = (await req.json().catch(() => null)) as { kind?: unknown; token?: unknown } | null;
  const { kind, token } = body ?? {};
  if (typeof kind !== "string" || !Object.hasOwn(KINDS, kind) || typeof token !== "string" || !/^[\w.~+/=-]{8,3500}$/.test(token))
    return NextResponse.json({ detail: "This does not look like a sign-in" }, { status: 422 });
  const res = new NextResponse(null, { status: 204 });
  keep(req, res, kind, token);
  return res;
}

/** Sign out of this browser. */
export async function DELETE(req: NextRequest) {
  const no = refuse(req);
  if (no) return no;
  const kind = req.nextUrl.searchParams.get("kind") || "";
  if (!Object.hasOwn(KINDS, kind)) return NextResponse.json({ detail: "Unknown sign-in" }, { status: 422 });
  const res = new NextResponse(null, { status: 204 });
  forget(res, kind);
  return res;
}
