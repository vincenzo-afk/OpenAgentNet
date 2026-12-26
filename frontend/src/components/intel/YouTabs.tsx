"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";

const TABS = [
  ["/following", "Following"],
  ["/updates", "Updates"],
  ["/chat", "Messages"],
  ["/friends", "Friends"],
  ["/mesh", "Mesh"],
  ["/saved", "Saved"],
  ["/profile", "Profile"],
  ["/account", "Account"],
];

/** Moves between the pages about the visitor. */
export function YouTabs() {
  const path = usePathname();
  return (
    <nav className="s-chips s-you-tabs" aria-label="Your pages">
      {TABS.map(([href, name]) => (
        <Link key={href} href={href} className={path === href ? "is-on" : ""} aria-current={path === href ? "page" : undefined}>
          {name}
        </Link>
      ))}
    </nav>
  );
}
