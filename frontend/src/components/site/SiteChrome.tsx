"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { ReactNode, useEffect, useState } from "react";
import { Cursor } from "./Effects";

const LINKS = [
  { href: "/hub", label: "Hub" },
  { href: "/share", label: "Share" },
  { href: "/connect", label: "Connect AI" },
  { href: "/#protocol", label: "Protocol" },
  { href: "/dashboard", label: "Dashboard" },
];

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
      <Cursor />
      <div className="s-grain" aria-hidden />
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
            <Link key={l.href} href={l.href} className={path === l.href ? "is-active" : ""}>
              {l.label}
            </Link>
          ))}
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
        <div className="s-footer-row">
          <span>An open protocol for interoperable agent networks.</span>
          <span>
            <Link href="/hub">Hub</Link> · <Link href="/share">Share</Link> · <Link href="/connect">Connect AI</Link> ·{" "}
            <Link href="/dashboard">Dashboard</Link> ·{" "}
            <a href="https://github.com/vincenzo-afk/OpenAgentNet" target="_blank" rel="noreferrer">
              GitHub
            </a>
          </span>
        </div>
      </footer>
    </div>
  );
}
