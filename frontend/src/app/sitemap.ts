import type { MetadataRoute } from "next";
import { getCollections, getSitemap, SITE_URL } from "@/lib/catalogue";

export const revalidate = 3600;

const STATIC = ["", "/explore", "/hub", "/share", "/collaborate", "/connect", "/explore/submit", "/hardware", "/collections"];

export default async function sitemap(): Promise<MetadataRoute.Sitemap> {
  const [data, cols] = await Promise.all([getSitemap(), getCollections()]);
  const now = new Date();
  return [
    ...STATIC.map((path) => ({ url: `${SITE_URL}${path}`, lastModified: now })),
    ...(data?.categories || []).map((slug) => ({ url: `${SITE_URL}/explore/${slug}`, lastModified: now })),
    ...(cols?.collections || []).map((c) => ({ url: `${SITE_URL}/collections/${c.slug}`, lastModified: now })),
    ...(data?.resources || []).map((r) => ({
      url: `${SITE_URL}/r/${r.slug}`,
      lastModified: r.updated_at ? new Date(r.updated_at) : now,
    })),
  ];
}
