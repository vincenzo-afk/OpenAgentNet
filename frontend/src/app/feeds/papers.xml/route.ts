import { CATALOGUE_API, SITE_URL } from "@/lib/catalogue";
import { atom } from "../atom";

export const revalidate = 1800;

/** Atom feed of new papers. `?topic=agents` or `?author=Name` narrows it. */
export async function GET(request: Request) {
  const url = new URL(request.url);
  const params = new URLSearchParams({ since_days: "14" });
  const topic = url.searchParams.get("topic");
  const author = url.searchParams.get("author");
  if (topic && /^[a-z-]{1,40}$/.test(topic)) params.set("topic", topic);
  if (author && author.length <= 100) params.set("author", author);
  try {
    const resp = await fetch(`${CATALOGUE_API}/intel/papers?${params}`, { next: { revalidate: 1800 } });
    if (resp.status === 400) return new Response("Unknown topic", { status: 404 });
    if (!resp.ok) throw new Error();
    const data = await resp.json();
    return atom(`${SITE_URL}/feeds/papers.xml?${params}`, "InterAgent Protocol: new AI papers", `${SITE_URL}/research`,
      data.items.map((p: { slug: string; title: string; published_at: string; abstract: string }) => ({
        id: `${SITE_URL}/research/${p.slug}`,
        title: p.title,
        updated: p.published_at,
        summary: p.abstract,
      })),
    );
  } catch {
    return new Response("Unavailable", { status: 503, headers: { "Retry-After": "300" } });
  }
}
