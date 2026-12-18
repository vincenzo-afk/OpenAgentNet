export const esc = (s: string) =>
  String(s ?? "").replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");

export function atom(self: string, title: string, home: string, items: { id: string; title: string; updated: string | null; summary: string }[]) {
  const updated = items[0]?.updated || new Date().toISOString();
  const entries = items
    .map(
      (e) => `  <entry>
    <id>${esc(e.id)}</id>
    <title>${esc(e.title)}</title>
    <link href="${esc(e.id)}"/>
    <updated>${esc(e.updated || updated)}</updated>
    <summary>${esc(e.summary || "")}</summary>
  </entry>`,
    )
    .join("\n");
  const xml = `<?xml version="1.0" encoding="utf-8"?>
<feed xmlns="http://www.w3.org/2005/Atom">
  <id>${esc(self)}</id>
  <title>${esc(title)}</title>
  <link rel="self" href="${esc(self)}"/>
  <link href="${esc(home)}"/>
  <updated>${esc(updated)}</updated>
${entries}
</feed>
`;
  return new Response(xml, { headers: { "Content-Type": "application/atom+xml; charset=utf-8" } });
}
