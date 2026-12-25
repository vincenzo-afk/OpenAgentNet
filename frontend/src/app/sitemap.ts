import type { MetadataRoute } from "next";
import { getCollections, getPublishers, getSitemap, SITE_URL } from "@/lib/catalogue";
import { getEvents, getPapers, getPrompts } from "@/lib/intel";

export const revalidate = 3600;

const STATIC = ["", "/explore", "/hub", "/share", "/collaborate", "/connect", "/explore/submit", "/hardware", "/collections", "/stack", "/publishers", "/explore/quality",
  "/news", "/new", "/research", "/releases", "/trends", "/prompts", "/model-history", "/hackathons", "/conferences", "/reports", "/announcements", "/pricing", "/security"];

export default async function sitemap(): Promise<MetadataRoute.Sitemap> {
  const [data, cols, pubs, papers, prompts, events] = await Promise.all([
    getSitemap(), getCollections(), getPublishers(), getPapers("?since_days=90"), getPrompts(""), getEvents(""),
  ]);
  const now = new Date();
  return [
    ...STATIC.map((path) => ({ url: `${SITE_URL}${path}`, lastModified: now })),
    ...(data?.categories || []).map((slug) => ({ url: `${SITE_URL}/explore/${slug}`, lastModified: now })),
    // Publishers with a single listing are noindex, so they stay out of the sitemap too.
    ...(pubs?.publishers || [])
      .filter((p) => p.count >= 2)
      .map((p) => ({ url: `${SITE_URL}/publishers/${p.slug}`, lastModified: now })),
    ...(cols?.collections || []).map((c) => ({ url: `${SITE_URL}/collections/${c.slug}`, lastModified: now })),
    ...(papers?.items || []).map((p) => ({ url: `${SITE_URL}/research/${p.slug}`, lastModified: now })),
    ...(prompts?.items || []).map((p) => ({ url: `${SITE_URL}/prompts/${p.slug}`, lastModified: new Date(p.updated_at) })),
    ...(events?.items || []).map((e) => ({ url: `${SITE_URL}/hackathons/${e.slug}`, lastModified: now })),
    ...(data?.resources || []).map((r) => ({
      url: `${SITE_URL}/r/${r.slug}`,
      lastModified: r.updated_at ? new Date(r.updated_at) : now,
    })),
  ];
}
