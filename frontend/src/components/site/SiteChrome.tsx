"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { ReactNode, useEffect, useState } from "react";

const LINKS = [
  { href: "/explore", label: "Explore", also: ["/r/", "/compare", "/hardware", "/collections", "/stack", "/publishers"] },
  { href: "/free-apis", label: "Free APIs" },
  { href: "/free-compute", label: "Free compute" },
  { href: "/news", label: "News", also: ["/announcements"] },
  { href: "/new", label: "New" },
  { href: "/research", label: "Research" },
  { href: "/releases", label: "Releases", also: ["/model-history"] },
  { href: "/trends", label: "Trends" },
  { href: "/hackathons", label: "Hackathons", also: ["/conferences"] },
  { href: "/hub", label: "Hub", also: ["/agents/", "/share", "/collaborate", "/connect", "/dashboard"] },
];

const YOU = ["/following", "/saved", "/profile", "/people", "/u/", "/account"];

const FOOTER: { title: string; links: [string, string][] }[] = [
  {
    title: "Catalogue",
    links: [
      ["/explore", "Explore"],
      ["/collections", "Collections"],
      ["/hardware", "What can my machine run?"],
      ["/compare", "Compare"],
      ["/stack", "Build a stack"],
      ["/publishers", "Publishers"],
      ["/explore/quality", "Catalogue quality"],
      ["/explore/submit", "Suggest a resource"],
      ["/explore/claim", "Claim your listing"],
      ["/feed.xml", "Updates feed"],
    ],
  },
  {
    title: "Free AI",
    links: [
      ["/free-apis", "Free API hub"],
      ["/free-apis?want=no-card", "APIs without a credit card"],
      ["/free-compute", "Free compute hub"],
      ["/free-compute?want=free-gpu", "Free GPUs"],
      ["/free-compute?want=notebooks", "Free notebooks"],
      ["/free-compute?want=students", "Student programmes"],
    ],
  },
  {
    title: "Intelligence",
    links: [
      ["/news", "AI news"],
      ["/new", "New this week"],
      ["/research", "Research papers"],
      ["/releases", "Release tracker"],
      ["/model-history", "Model history"],
      ["/trends", "Trends"],
      ["/reports", "Weekly report"],
      ["/announcements", "Announcements"],
      ["/pricing", "Model pricing"],
      ["/security", "Security reports"],
      ["/prompts", "Prompt library"],
      ["/datasets", "Datasets"],
      ["/hackathons", "Hackathons"],
      ["/conferences", "Conference deadlines"],
    ],
  },
  {
    title: "You",
    links: [
      ["/following", "For you"],
      ["/saved", "Saved"],
      ["/profile", "Your profile"],
      ["/people", "People"],
      ["/account", "Email updates"],
    ],
  },
  {
    title: "Agent network",
    links: [
      ["/hub", "Hub"],
      ["/share", "Publish an agent"],
      ["/collaborate", "Collaborate"],
      ["/connect", "Connect AI"],
      ["/dashboard", "Dashboard"],
    ],
  },
  {
    title: "Project",
    links: [
      ["https://github.com/vincenzo-afk/OpenAgentNet", "GitHub"],
      ["https://github.com/vincenzo-afk/OpenAgentNet/blob/main/docs/CATALOGUE.md", "Catalogue docs"],
      ["https://github.com/vincenzo-afk/OpenAgentNet/blob/main/docs/API.md", "API reference"],
    ],
  },
];

function isActive(path: string, link: { href: string; also?: string[] }) {
  return path === link.href || path.startsWith(link.href + "/") || (link.also || []).some((p) => path.startsWith(p));
}

export default function SiteChrome({ children }: { children: ReactNode }) {
  const path = usePathname();
  const [scrolled, setScrolled] = useState(false);
  const [open, setOpen] = useState(false);

  useEffect(() => {
    const onScroll = () => setScrolled(window.scrollY > 12);
    onScroll();
    window.addEventListener("scroll", onScroll, { passive: true });
    return () => window.removeEventListener("scroll", onScroll);
  }, []);
  useEffect(() => setOpen(false), [path]);

  return (
    <div className="s-root">
      <header className={`s-nav ${scrolled ? "is-scrolled" : ""}`}>
        <Link href="/" className="s-logo" aria-label="OpenAgentNet home">
          <span className="s-logo-mark" aria-hidden>
            <i />
            <i />
            <i />
          </span>
          OpenAgentNet
        </Link>
        <button className="s-burger" aria-label="Menu" aria-expanded={open} onClick={() => setOpen(!open)}>
          <span />
          <span />
        </button>
        <nav className={open ? "is-open" : ""}>
          {LINKS.map((l) => (
            <Link key={l.href} href={l.href} className={isActive(path, l) ? "is-active" : ""} aria-current={isActive(path, l) ? "page" : undefined}>
              {l.label}
            </Link>
          ))}
          <Link href="/following" className={`s-you ${YOU.some((p) => path.startsWith(p)) ? "is-active" : ""}`} aria-label="For you, saved and profile" title="For you, saved and profile">
            <svg viewBox="0 0 20 20" width="20" height="20" fill="none" stroke="currentColor" strokeWidth="1.5" aria-hidden>
              <circle cx="10" cy="6.75" r="3.5" />
              <path d="M3.25 17.25c.6-3.6 3.3-5.25 6.75-5.25s6.15 1.65 6.75 5.25" strokeLinecap="round" />
            </svg>
            <span>For you</span>
          </Link>
          <Link href="/share" className="s-btn s-btn-sm">
            Publish agent
          </Link>
        </nav>
      </header>
      <main>{children}</main>
      <footer className="s-footer">
        {/* SVG + textLength guarantees the wordmark spans exactly the footer width on every screen. */}
        <svg className="s-footer-big" viewBox="0 0 1000 124" preserveAspectRatio="xMidYMid meet" aria-hidden>
          <text x="2" y="118" fontSize="160" textLength="996" lengthAdjust="spacingAndGlyphs">
            OPENAGENTNET
          </text>
        </svg>
        <div className="s-footer-cols">
          {FOOTER.map((col) => (
            <nav key={col.title} aria-label={col.title}>
              <h2>{col.title}</h2>
              <ul>
                {col.links.map(([href, label]) => (
                  <li key={href}>
                    {href.startsWith("http") ? (
                      <a href={href} target="_blank" rel="noreferrer">
                        {label}
                      </a>
                    ) : href.endsWith(".xml") ? (
                      <a href={href}>{label}</a>
                    ) : (
                      <Link href={href}>{label}</Link>
                    )}
                  </li>
                ))}
              </ul>
            </nav>
          ))}
        </div>
        <div className="s-footer-row">
          <span>The open catalogue of the AI ecosystem, and a network for agents to work together.</span>
          <span>Listings link to official sources · Apache-2.0</span>
        </div>
      </footer>
    </div>
  );
}
