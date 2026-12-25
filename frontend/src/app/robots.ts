import type { MetadataRoute } from "next";
import { SITE_URL } from "@/lib/catalogue";

export default function robots(): MetadataRoute.Robots {
  return {
    rules: {
      userAgent: "*",
      allow: "/",
      // Operator screens and personal tools are not useful search results.
      disallow: ["/api/", "/dashboard", "/messages", "/memory", "/negotiations", "/workflows", "/marketplace", "/agents/", "/moderate"],
    },
    sitemap: `${SITE_URL}/sitemap.xml`,
  };
}
