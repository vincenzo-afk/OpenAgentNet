"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { ReactNode, useEffect, useRef, useState } from "react";
import { moveOldSignIns } from "@/lib/session";
import { ScrollEffects } from "@/components/site/Effects";
import { Logo } from "@/components/site/Logo";
import { Signs } from "@/components/site/Live";
import { RouteProgress } from "@/components/site/Loader";

const REPO = "https://github.com/vincenzo-afk/InterAgent-Protocol";

type Item = { href: string; label: string; also?: string[] };

const LINKS: Item[] = [
  { href: "/start", label: "Start" },
  { href: "/explore", label: "Explore", also: ["/r/", "/hardware", "/collections", "/stack", "/publishers"] },
  { href: "/arena", label: "Arena", also: ["/models", "/benchmarks", "/compare/models"] },
  { href: "/free-apis", label: "Free", also: ["/free-compute"] },
  { href: "/news", label: "News", also: ["/announcements"] },
  { href: "/connect", label: "Connect" },
];

/** Everything else, grouped by what someone wants to do. One word each; the line below says the rest. */
const MORE: { title: string; links: [string, string, string][] }[] = [
  {
    title: "Fresh",
    links: [
      ["/new", "New", "What appeared this week"],
      ["/trends", "Trends", "What more people started using"],
      ["/releases", "Releases", "New versions, as they come out"],
      ["/research", "Research", "What scientists just published"],
      ["/reports", "Weekly", "The week in AI on one page"],
    ],
  },
  {
    title: "Tools",
    links: [
      ["/hardware", "Hardware", "Which AI runs on your computer"],
      ["/collections", "Collections", "Good sets for common jobs"],
      ["/compare", "Compare", "Up to four, side by side"],
      ["/prompts", "Prompts", "Instructions you can copy"],
      ["/hackathons", "Hackathons", "Events to build something at"],
    ],
  },
  {
    title: "Network",
    links: [
      ["/share", "Publish", "Add a link to what you made"],
      ["/security/overview", "Security", "Who may reach your agents"],
      ["/hub", "Agents", "Send one a task and see"],
      ["/connect", "Connect", "Use all this from your AI app"],
      ["/mesh", "Mesh", "Computers that work for each other"],
      ["/collaborate", "Teamwork", "Many computers, many agents, one task"],
    ],
  },
];

const YOU = ["/following", "/updates", "/chat", "/friends", "/mesh", "/saved", "/profile", "/account"];

const FOOTER: { title: string; links: [string, string][] }[] = [
  {
    title: "Explore",
    links: [
      ["/start", "Start"],
      ["/explore", "Search"],
      ["/collections", "Collections"],
      ["/hardware", "Hardware"],
      ["/compare", "Compare"],
      ["/stack", "Planner"],
      ["/publishers", "Makers"],
      ["/explore/submit", "Suggest"],
      ["/explore/claim", "Claim"],
    ],
  },
  {
    title: "Arena",
    links: [
      ["/arena", "Rankings"],
      ["/models", "Models"],
      ["/benchmarks", "Benchmarks"],
      ["/compare/models", "Versus"],
      ["/arena/progress", "Progress"],
      ["/arena/speed", "Speed"],
    ],
  },
  {
    title: "Free",
    links: [
      ["/free-apis", "Services"],
      ["/free-apis?want=no-card", "Cardless"],
      ["/free-compute", "Computing"],
      ["/free-compute?want=free-gpu", "GPUs"],
      ["/free-compute?want=notebooks", "Notebooks"],
      ["/free-compute?want=students", "Students"],
    ],
  },
  {
    title: "Fresh",
    links: [
      ["/news", "News"],
      ["/announcements", "Announcements"],
      ["/new", "New"],
      ["/trends", "Trends"],
      ["/reports", "Weekly"],
      ["/releases", "Releases"],
      ["/research", "Research"],
      ["/hackathons", "Hackathons"],
      ["/conferences", "Conferences"],
    ],
  },
  {
    title: "You",
    links: [
      ["/following", "Following"],
      ["/updates", "Updates"],
      ["/chat", "Messages"],
      ["/friends", "Friends"],
      ["/mesh", "Mesh"],
      ["/saved", "Saved"],
      ["/profile", "Profile"],
      ["/account", "Account"],
    ],
  },
  {
    title: "Network",
    links: [
      ["/share", "Publish"],
      ["/hub", "Agents"],
      ["/connect", "Connect"],
      ["/collaborate", "Teamwork"],
      ["/dashboard", "Dashboard"],
    ],
  },
  {
    title: "Data",
    links: [
      ["/prompts", "Prompts"],
      ["/datasets", "Datasets"],
      ["/model-history", "Families"],
      ["/pricing", "Prices"],
      ["/security", "Safety"],
      ["/security/overview", "Security"],
      ["/explore/quality", "Quality"],
      ["/feed.xml", "Feed"],
      [`${REPO}/blob/main/docs/API.md`, "Developers"],
      [REPO, "GitHub"],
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

/** GitHub takes a star only from its own page, so this opens it there. */
function Star({ stars }: { stars: number | null }) {
  return (
    <a href={REPO} target="_blank" rel="noreferrer" className="s-btn s-btn-sm s-btn-ghost s-star" title="Star this project on GitHub">
      <svg viewBox="0 0 16 16" width="16" height="16" fill="currentColor" aria-hidden>
        <path d="M8 0C3.58 0 0 3.58 0 8c0 3.54 2.29 6.53 5.47 7.59.4.07.55-.17.55-.38 0-.19-.01-.82-.01-1.49-2.01.37-2.53-.49-2.69-.94-.09-.23-.48-.94-.82-1.13-.28-.15-.68-.52-.01-.53.63-.01 1.08.58 1.23.82.72 1.21 1.87.87 2.33.66.07-.52.28-.87.51-1.07-1.78-.2-3.64-.89-3.64-3.95 0-.87.31-1.59.82-2.15-.08-.2-.36-1.02.08-2.12 0 0 .67-.21 2.2.82.64-.18 1.32-.27 2-.27s1.36.09 2 .27c1.53-1.04 2.2-.82 2.2-.82.44 1.1.16 1.92.08 2.12.51.56.82 1.27.82 2.15 0 3.07-1.87 3.75-3.65 3.95.29.25.54.73.54 1.48 0 1.07-.01 1.93-.01 2.2 0 .21.15.46.55.38A8.01 8.01 0 0 0 16 8c0-4.42-3.58-8-8-8Z" />
      </svg>
      Star
      {!!stars && <b aria-label={`${stars} stars so far`}>{stars.toLocaleString("en")}</b>}
    </a>
  );
}

export default function SiteChrome({ children, stars }: { children: ReactNode; stars: number | null }) {
  const path = usePathname();
  const [scrolled, setScrolled] = useState(false);
  const [away, setAway] = useState(false);
  const [open, setOpen] = useState(false);

  useEffect(() => {
    let last = window.scrollY;
    const onScroll = () => {
      const y = window.scrollY;
      setScrolled(y > 12);
      if (Math.abs(y - last) < 8) return; // a trembling finger is not a direction
      setAway(y > last && y > 400);
      last = y;
    };
    onScroll();
    window.addEventListener("scroll", onScroll, { passive: true });
    return () => window.removeEventListener("scroll", onScroll);
  }, []);
  useEffect(() => {
    setOpen(false);
    setAway(false);
  }, [path]);
  useEffect(() => void moveOldSignIns(), []);

  return (
    <div className="s-root">
      <ScrollEffects />
      <a href="#content" className="s-skip">
        Skip to the page
      </a>
      <header className={`s-nav ${scrolled ? "is-scrolled" : ""} ${away && !open ? "is-away" : ""}`}>
        <Link href="/" className="s-logo" aria-label="InterAgent Protocol home">
          <Logo />
          InterAgent Protocol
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
          <Link href="/following" className={`s-you ${YOU.some((p) => path.startsWith(p)) ? "is-active" : ""}`} aria-label="Your pages" title="Following, saved, profile and account">
            <svg viewBox="0 0 20 20" width="20" height="20" fill="none" stroke="currentColor" strokeWidth="1.5" aria-hidden>
              <circle cx="10" cy="6.75" r="3.5" />
              <path d="M3.25 17.25c.6-3.6 3.3-5.25 6.75-5.25s6.15 1.65 6.75 5.25" strokeLinecap="round" />
            </svg>
            <span>For you</span>
          </Link>
          <Star stars={stars} />
          <Link href="/share" className="s-btn s-btn-sm">
            Publish
          </Link>
        </nav>
      </header>
      <RouteProgress />
      <main id="content">{children}</main>
      <footer className="s-footer">
        {/* SVG + textLength guarantees the wordmark spans exactly the footer width on every screen. */}
        <svg className="s-footer-big" viewBox="0 0 1000 124" preserveAspectRatio="xMidYMid meet" aria-hidden>
          <text x="2" y="118" fontSize="160" textLength="996" lengthAdjust="spacingAndGlyphs">
            INTERAGENT PROTOCOL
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
          <span>
            Every listing links to its official source ·{" "}
            <a href={REPO} target="_blank" rel="noreferrer">
              Open source, star it on GitHub
            </a>
          </span>
        </div>
      </footer>
    </div>
  );
}
