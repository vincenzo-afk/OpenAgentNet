import { CATALOGUE_API, SITE_URL } from "@/lib/catalogue";
import { atom } from "../atom";

export const revalidate = 900;

/** Atom feed of published releases. `?slugs=a,b` follows specific resources, `?category=` narrows. */
export async function GET(request: Request) {
  const url = new URL(request.url);
  const params = new URLSearchParams({ days: "30" });
  for (const k of ["slugs", "category", "flag"]) {
    const v = url.searchParams.get(k);
    if (v && /^[a-z0-9._,-]{1,2000}$/i.test(v)) params.set(k, v);
  }
  try {
    const resp = await fetch(`${CATALOGUE_API}/intel/releases?${params}`, { next: { revalidate: 900 } });
    if (!resp.ok) throw new Error();
    const data = await resp.json();
    return atom(`${SITE_URL}/feeds/releases.xml?${params}`, "InterAgent Protocol: AI releases", `${SITE_URL}/releases`,
      data.items.map((r: { id: string; tag: string; published_at: string; excerpt: string; resource: { name: string } }) => ({
        id: `${SITE_URL}/releases/${r.id}`,
        title: `${r.resource?.name} ${r.tag}`,
        updated: r.published_at,
        summary: r.excerpt,
      })),
    );
  } catch {
    return new Response("Unavailable", { status: 503, headers: { "Retry-After": "300" } });
  }
}
