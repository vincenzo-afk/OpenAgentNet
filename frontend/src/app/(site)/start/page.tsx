import type { Metadata } from "next";
import Link from "next/link";
import { SearchBox } from "@/components/catalogue/SearchBox";
import { TopicPicker } from "@/components/intel/ForYou";
import { GLOSSARY, GOALS } from "@/lib/plain";

export const metadata: Metadata = {
  title: "Start here — InterAgent Protocol",
  description: "New to AI? Pick what you want to do and see which AI can help, explained in plain words.",
  alternates: { canonical: "/start" },
};

const NEXT = [
  ["/free-apis", "Free", "Services with a free plan, and what the limits are."],
  ["/collections", "Collections", "Good sets for common jobs, chosen by people."],
  ["/news", "News", "Headlines from AI makers and the press."],
  ["/share", "Publish", "Add links to what you made on a page of your own, and let people follow you."],
];

export default function StartPage() {
  return (
    <div className="s-page">
      <section className="s-page-head">
        <h1>What do you want to do?</h1>
        <p className="s-lead">Pick a goal. You will see what can help, what it costs and where to get it. You cannot break anything here.</p>
      </section>

      <nav className="s-goals" aria-label="Goals">
        {GOALS.map((g) => (
          <Link key={g.title} href={g.href} data-hover>
            <h2>{g.title}</h2>
            <p>{g.body}</p>
          </Link>
        ))}
      </nav>

      <section className="s-res-section">
        <h2>Something else?</h2>
        <p>Describe it in your own words.</p>
        <SearchBox examples />
      </section>

      <section className="s-res-section">
        <h2>Get news about what you like</h2>
        <p>
          Choose a few topics and <Link href="/following" className="s-link">your own page</Link> shows what is new in them. Your choices stay in
          this browser.
        </p>
        <TopicPicker />
      </section>

      <section className="s-res-section">
        <h2>Good next steps</h2>
        <ul className="s-next">
          {NEXT.map(([href, title, body]) => (
            <li key={href}>
              <Link href={href}>{title}</Link>
              <p>{body}</p>
            </li>
          ))}
        </ul>
      </section>

      <section className="s-res-section" id="words">
        <h2>Words you may come across</h2>
        <dl className="s-words">
          {GLOSSARY.map(([word, meaning]) => (
            <div key={word}>
              <dt>{word}</dt>
              <dd>{meaning}</dd>
            </div>
          ))}
        </dl>
      </section>
    </div>
  );
}
