"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { ReactNode, useEffect, useRef, useState } from "react";
import { Signs } from "@/components/site/Live";
import { RouteProgress } from "@/components/site/Loader";

type Item = { href: string; label: string; also?: string[] };

const LINKS: Item[] = [
  { href: "/start", label: "Start here" },
  { href: "/explore", label: "Find AI", also: ["/r/", "/compare", "/hardware", "/collections", "/stack", "/publishers"] },
  { href: "/free-apis", label: "Free AI", also: ["/free-compute"] },
  { href: "/news", label: "News", also: ["/announcements"] },
  { href: "/people", label: "People", also: ["/u/"] },
];

/** Everything else, grouped by what someone wants to do. */
const MORE: { title: string; links: [string, string, string][] }[] = [
  {
    title: "Keep up",
    links: [
      ["/new", "New this week", "The latest apps, models and helpers"],
      ["/trends", "What is growing", "What more people started using"],
      ["/releases", "Software updates", "New versions, as they come out"],
      ["/research", "Research papers", "What scientists just published"],
      ["/reports", "The week in AI", "One page, once a week"],
    ],
  },
  {
    title: "Useful tools",
    links: [
      ["/hardware", "Will it run on my computer?", "Find AI that fits your machine"],
      ["/collections", "Ready-made picks", "Good sets for common jobs"],
      ["/compare", "Compare", "Up to four, side by side"],
      ["/prompts", "Prompt library", "Instructions you can copy"],
      ["/hackathons", "Hackathons", "Events to build something at"],
    ],
  },
  {
    title: "Share and connect",
    links: [
      ["/share", "Share what you made", "Show it to everyone here"],
      ["/hub", "Try shared agents", "Send one a task and see"],
      ["/connect", "Use it from your AI app", "Claude, Cursor and others"],
      ["/collaborate", "Work with a friend", "Two computers, one task"],
    ],
  },
];

const YOU = ["/following", "/saved", "/profile", "/account"];

const FOOTER: { title: string; links: [string, string][] }[] = [
  {
    title: "Find AI",
    links: [
      ["/start", "Start here"],
      ["/explore", "Search everything"],
      ["/collections", "Ready-made picks"],
      ["/hardware", "Will it run on my computer?"],
      ["/compare", "Compare"],
      ["/stack", "Plan a project"],
      ["/publishers", "Who makes it"],
      ["/explore/submit", "Suggest something"],
      ["/explore/claim", "Claim your listing"],
    ],
  },
  {
    title: "Free AI",
    links: [
      ["/free-apis", "Free AI services"],
      ["/free-apis?want=no-card", "Without a credit card"],
      ["/free-compute", "Free computing power"],
      ["/free-compute?want=free-gpu", "Free graphics cards (GPUs)"],
      ["/free-compute?want=notebooks", "Free online notebooks"],
      ["/free-compute?want=students", "For students"],
    ],
  },
  {
    title: "Keep up",
    links: [
      ["/news", "AI news"],
      ["/announcements", "Announcements"],
      ["/new", "New this week"],
      ["/trends", "What is growing"],
      ["/reports", "The week in AI"],
      ["/releases", "Software updates"],
      ["/research", "Research papers"],
      ["/hackathons", "Hackathons"],
      ["/conferences", "Conference deadlines"],
    ],
  },
  {
    title: "You",
    links: [
      ["/following", "For you"],
      ["/updates", "Updates"],
      ["/chat", "Messages"],
      ["/saved", "Saved"],
      ["/profile", "Your profile"],
      ["/people", "People"],
      ["/account", "Email updates"],
    ],
  },
  {
    title: "Share and connect",
    links: [
      ["/share", "Share what you made"],
      ["/hub", "Try shared agents"],
      ["/connect", "Use it from your AI app"],
      ["/collaborate", "Work with a friend"],
      ["/dashboard", "Network dashboard"],
    ],
  },
  {
    title: "For the curious",
    links: [
      ["/prompts", "Prompt library"],
      ["/datasets", "Data collections"],
      ["/model-history", "Model family trees"],
      ["/pricing", "What AI models cost"],
      ["/security", "Safety checks"],
      ["/explore/quality", "How good is our data?"],
      ["/feed.xml", "Updates feed"],
      ["https://github.com/vincenzo-afk/OpenAgentNet/blob/main/docs/API.md", "Developer docs"],
      ["https://github.com/vincenzo-afk/OpenAgentNet", "GitHub"],
    ],
  },
];

function isActive(path: string, link: Item) {
  return path === link.href || path.startsWith(link.href + "/") || (link.also || []).some((p) => path.startsWith(p));
}

function More({ path }: { path: string }) {
  const [open, setOpen] = useState(false);
  const box = useRef<HTMLDivElement>(null);
  useEffect(() => setOpen(false), [path]);
  useEffect(() => {
    if (!open) return;
    const away = (e: PointerEvent | FocusEvent) => !box.current?.contains(e.target as Node) && setOpen(false);
    const esc = (e: KeyboardEvent) => {
      if (e.key !== "Escape") return;
      setOpen(false);
      box.current?.querySelector("button")?.focus();
    };
    document.addEventListener("pointerdown", away);
    document.addEventListener("focusin", away);
    document.addEventListener("keydown", esc);
    return () => {
      document.removeEventListener("pointerdown", away);
      document.removeEventListener("focusin", away);
      document.removeEventListener("keydown", esc);
    };
  }, [open]);
  const here = MORE.some((g) => g.links.some(([href]) => path === href || path.startsWith(href + "/")));
  return (
    <div className="s-more-menu" ref={box}>
      <button type="button" aria-expanded={open} aria-controls="more-menu" className={here ? "is-active" : ""} onClick={() => setOpen(!open)}>
        More
        <svg viewBox="0 0 10 6" width="10" height="6" fill="none" stroke="currentColor" strokeWidth="1.5" aria-hidden>
          <path d="m1 1 4 4 4-4" />
        </svg>
      </button>
      <div id="more-menu" className="s-more-panel" hidden={!open}>
        {MORE.map((g) => (
          <section key={g.title}>
            <h2>{g.title}</h2>
            <ul>
              {g.links.map(([href, name, body]) => (
                <li key={href}>
                  <Link href={href} onClick={() => setOpen(false)} aria-current={path === href ? "page" : undefined}>
                    <b>{name}</b>
                    <small>{body}</small>
                  </Link>
                </li>
              ))}
            </ul>
          </section>
        ))}
      </div>
    </div>
  );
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
      <a href="#content" className="s-skip">
        Skip to the page
      </a>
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
          <More path={path} />
          <Signs />
          <Link href="/following" className={`s-you ${YOU.some((p) => path.startsWith(p)) ? "is-active" : ""}`} aria-label="For you, saved and profile" title="For you, saved and profile">
            <svg viewBox="0 0 20 20" width="20" height="20" fill="none" stroke="currentColor" strokeWidth="1.5" aria-hidden>
              <circle cx="10" cy="6.75" r="3.5" />
              <path d="M3.25 17.25c.6-3.6 3.3-5.25 6.75-5.25s6.15 1.65 6.75 5.25" strokeLinecap="round" />
            </svg>
            <span>For you</span>
          </Link>
          <Link href="/share" className="s-btn s-btn-sm">
            Share yours
          </Link>
        </nav>
      </header>
      <RouteProgress />
      <main id="content">{children}</main>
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
          <span>Find, compare and share AI, in plain words.</span>
          <span>Every listing links to its official source · Open source</span>
        </div>
      </footer>
    </div>
  );
}
