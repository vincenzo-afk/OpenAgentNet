import type { MetadataRoute } from "next";
import { getCollections, getPublishers, getSitemap, SITE_URL } from "@/lib/catalogue";

export const revalidate = 3600;

const STATIC = ["", "/explore", "/hub", "/share", "/collaborate", "/connect", "/explore/submit", "/hardware", "/collections", "/stack", "/publishers", "/explore/quality"];

export default async function sitemap(): Promise<MetadataRoute.Sitemap> {
  const [data, cols, pubs] = await Promise.all([getSitemap(), getCollections(), getPublishers()]);
  const now = new Date();
  return [
    ...STATIC.map((path) => ({ url: `${SITE_URL}${path}`, lastModified: now })),
    ...(data?.categories || []).map((slug) => ({ url: `${SITE_URL}/explore/${slug}`, lastModified: now })),
    // Publishers with a single listing are noindex, so they stay out of the sitemap too.
    ...(pubs?.publishers || [])
      .filter((p) => p.count >= 2)
      .map((p) => ({ url: `${SITE_URL}/publishers/${p.slug}`, lastModified: now })),
    ...(cols?.collections || []).map((c) => ({ url: `${SITE_URL}/collections/${c.slug}`, lastModified: now })),
    ...(data?.resources || []).map((r) => ({
      url: `${SITE_URL}/r/${r.slug}`,
      lastModified: r.updated_at ? new Date(r.updated_at) : now,
    })),
  ];
}
