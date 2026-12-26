import { CATALOGUE_API, SITE_URL, type ResourceCard } from "@/lib/catalogue";

export const revalidate = 900;

const esc = (s: string) =>
  s.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");

/** Atom feed of recently changed listings; `?category=models` narrows it. Readers poll it for notifications. */
export async function GET(request: Request) {
  const category = new URL(request.url).searchParams.get("category");
  const safe = category && /^[a-z0-9-]{1,60}$/.test(category) ? category : null;
  let items: ResourceCard[] = [];
  try {
    const resp = await fetch(`${CATALOGUE_API}/catalogue/changes?limit=50${safe ? `&category=${safe}` : ""}`, {
      next: { revalidate: 900 },
    });
    if (resp.status === 404) return new Response("Unknown category", { status: 404 });
    if (!resp.ok) return new Response("Catalogue unavailable", { status: 503, headers: { "Retry-After": "300" } });
    items = (await resp.json()).items;
  } catch {
    return new Response("Catalogue unavailable", { status: 503, headers: { "Retry-After": "300" } });
  }
  const self = `${SITE_URL}/feed.xml${safe ? `?category=${safe}` : ""}`;
  const updated = items[0]?.updated_at || new Date().toISOString();
  const entries = items
    .map(
      (r) => `  <entry>
    <id>${SITE_URL}/r/${esc(r.slug)}</id>
    <title>${esc(r.name)}</title>
    <link href="${SITE_URL}/r/${esc(r.slug)}"/>
    <updated>${esc(r.updated_at || updated)}</updated>
    <summary>${esc(r.summary || "")}</summary>
    <category term="${esc(r.resource_type)}"/>
  </entry>`,
    )
    .join("\n");
  const xml = `<?xml version="1.0" encoding="utf-8"?>
<feed xmlns="http://www.w3.org/2005/Atom">
  <id>${esc(self)}</id>
  <title>InterAgent Protocol catalogue${safe ? ` — ${esc(safe)}` : ""}: recent changes</title>
  <link rel="self" href="${esc(self)}"/>
  <link href="${SITE_URL}/explore${safe ? `/${safe}` : ""}"/>
  <updated>${esc(updated)}</updated>
${entries}
</feed>
`;
  return new Response(xml, { headers: { "Content-Type": "application/atom+xml; charset=utf-8" } });
}
