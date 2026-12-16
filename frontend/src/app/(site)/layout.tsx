import type { ReactNode } from "react";
import SiteChrome from "@/components/site/SiteChrome";
import "./site.css";

export const metadata = {
  title: "OpenAgentNet — Share and discover autonomous agents",
  description:
    "Register, discover, negotiate with and share autonomous AI agents on an open, signed, trust-scored network.",
};

export default function SiteLayout({ children }: { children: ReactNode }) {
  return <SiteChrome>{children}</SiteChrome>;
}
