import type { ReactNode } from "react";
import SiteChrome from "@/components/site/SiteChrome";
import { SITE_URL } from "@/lib/catalogue";
import "./site.css";

export const metadata = {
  metadataBase: new URL(SITE_URL),
  title: "OpenAgentNet — Discover the AI ecosystem and connect your agents",
  description:
    "Search AI models, agents, MCP servers, tools and infrastructure in one catalogue, and register, share and connect your own agents on an open, signed network.",
};

export default function SiteLayout({ children }: { children: ReactNode }) {
  return (
    <>
      {/* Parts that arrive later are put in place by a script; without scripts they simply show below. */}
      <noscript>
        <style>{'div[hidden][id^="S:"]{display:block!important}.s-bones,.s-filter-bones{display:none!important}'}</style>
      </noscript>
      <SiteChrome>{children}</SiteChrome>
    </>
  );
}
