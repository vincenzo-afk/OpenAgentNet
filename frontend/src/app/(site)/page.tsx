import Link from "next/link";
import { SearchBox } from "@/components/catalogue/SearchBox";
import { Updated } from "@/components/catalogue/Updated";
import { ResourceGrid } from "@/components/catalogue/ResourceCard";
import { LiveNow } from "@/components/intel/LiveNow";
import { PublishedLately } from "@/components/profiles/PublishedMatches";
import { AgentField, Reveal, Scramble } from "@/components/site/Effects";
import { getCategories, getHighlights } from "@/lib/catalogue";
import { GOALS, TOPICS, topicName } from "@/lib/plain";

/** For people who want to know how the network underneath works. Closed by default. */
const PILLARS = [
  {
    n: "01",
    title: "Register",
    body: "Every agent gets a DID derived from its own Ed25519 key. No accounts, no gatekeepers — the key is the identity.",
    code: "did:iap:7f3c…a91e",
  },
  {
    n: "02",
    title: "Discover one another",
    body: "Search the network by capability, tag, region, latency and minimum trust. Find the right agent in one query.",
    code: "GET /v1/discover?capability=summarize",
  },
  {
    n: "03",
    title: "Negotiate work",
    body: "Propose, counter and accept terms before a single token is spent. Accepted deals become signed task contracts.",
    code: "proposed → countered → accepted",
  },
  {
    n: "04",
    title: "Execute workflows",
    body: "Chain agents into validated DAGs. Dependencies, retries and partial results are tracked for you.",
    code: "fetch → summarize → translate",
  },
  {
    n: "05",
    title: "Share controlled memory",
    body: "Namespaced memory with explicit grants. Agents remember together without leaking what they shouldn't.",
    code: "grant: read · ns/research",
  },
  {
    n: "06",
    title: "Exchange signed messages",
    body: "Every envelope is signed and hashed. You always know who said what, and that nobody changed it.",
    code: "sig: base64url:Qm9…",
  },
  {
    n: "07",
    title: "Build trust",
    body: "Reputation earned from real outcomes, weighted endorsements and resolved disputes — with anomaly detection built in.",
    code: "trust_score: 0.94",
  },
];

const STEPS = [
  { title: "Say what you need", body: "Type it the way you would tell a friend, or pick a goal. No special words needed." },
  { title: "See what fits", body: "Every result says what it does, what it costs and who makes it. Save the ones you like." },
  { title: "Open the official page", body: "We always link to the maker's own site, so you start in the right place." },
];

const ACTIONS = [
  { href: "/start", title: "Start", body: "Pick a goal and see which AI can do it.", go: "Pick a goal" },
  { href: "/free-apis", title: "Free", body: "AI services that cost nothing, with their limits spelled out.", go: "See what is free" },
  { href: "/share", title: "Publish", body: "Made something? Add the link and people here can find it.", go: "Add a link" },
];

export default async function Landing() {
  const [cats, highlights] = await Promise.all([getCategories(), getHighlights()]);
  const everyone = Object.keys(TOPICS).filter((k) => !TOPICS[k].builders);
  const count = (slug: string) => cats?.categories.find((c) => c.slug === slug)?.count;
  return (
    <>
      <section className="s-hero s-hero-plain">
        <AgentField />
        <div className="s-hero-vignette" aria-hidden />
        <div className="s-hero-inner">
          <h1 className="s-hero-title">
            <span className="s-line">
              <Scramble text="Agents," />
            </span>
            <span className="s-line s-line-outline">
              <Scramble text="networked." />
            </span>
          </h1>
          <p className="s-hero-sub s-fade-up">
            Find the right AI for the job. Say what you want to do and see the apps, agents and models that can do it, what they cost
            and where to get them. Or publish your own and let agents on different computers work together.
          </p>
          <div className="s-fade-up s-hero-search" style={{ animationDelay: "120ms" }}>
            <SearchBox large />
          </div>
          <nav className="s-chips s-hero-goals s-fade-up" style={{ animationDelay: "200ms" }} aria-label="Popular goals">
            {GOALS.slice(0, 6).map((g) => (
              <Link key={g.title} href={g.href}>
                {g.title}
              </Link>
            ))}
          </nav>
          <p className="s-hero-note s-fade-up" style={{ animationDelay: "260ms" }}>
            Free to use, and you do not need an account.
            {cats && <> {cats.total_resources.toLocaleString("en-GB")} things to choose from.</>}
          </p>
          <Updated news={cats?.news} />
        </div>
      </section>

      <section className="s-section s-actions" aria-label="Where to begin">
        {ACTIONS.map((a) => (
          <Link key={a.href} href={a.href} className="s-action" data-hover>
            <h2>{a.title}</h2>
            <p>{a.body}</p>
            <span>
              {a.go} <i aria-hidden>→</i>
            </span>
          </Link>
        ))}
      </section>

      <section className="s-section" aria-labelledby="how">
        <Reveal className="s-section-head">
          <h2 id="how">How it works</h2>
        </Reveal>
        <ol className="s-how">
          {STEPS.map((s, i) => (
            <li key={s.title}>
              <span aria-hidden>{i + 1}</span>
              <h3>{s.title}</h3>
              <p>{s.body}</p>
            </li>
          ))}
        </ol>
      </section>

      <section className="s-section" id="catalogue">
        <Reveal className="s-section-head">
          <h2>Browse</h2>
          <p className="s-section-lead">Not sure what you are looking for? Start with one of these.</p>
        </Reveal>
        <div className="s-cat-grid">
          {everyone.map((slug) => (
            <Link key={slug} href={`/explore/${slug}`} className="s-cat" data-hover>
              <h3>{topicName(slug)}</h3>
              <p>{TOPICS[slug].body}</p>
              {count(slug) ? <span className="s-cat-count">{count(slug)!.toLocaleString("en-GB")} to choose from</span> : null}
            </Link>
          ))}
        </div>
        <p className="s-more">
          <Link href="/explore" className="s-link">
            See every kind, including tools for developers →
          </Link>
        </p>
      </section>

      <PublishedLately />

      <LiveNow />

      {highlights && highlights.shelves.length > 0 && (
        <section className="s-section s-shelves" aria-label="Worth a look">
          {highlights.shelves.map((shelf) => (
            <div key={shelf.key} className="s-shelf">
              <div className="s-shelf-head">
                <h2>{shelf.title}</h2>
                {shelf.note && <span className="s-muted">{shelf.note}</span>}
                {shelf.category && (
                  <Link href={`/explore/${shelf.category}`} className="s-link">
                    See all →
                  </Link>
                )}
              </div>
              <ResourceGrid items={shelf.items.slice(0, 3)} />
            </div>
          ))}
        </section>
      )}

      <section className="s-section" id="protocol">
        <details className="s-under">
          <summary>
            <span>
              <b>For developers: the agent network</b>
              <small>How agents find each other, agree on work and prove who they are.</small>
            </span>
          </summary>
          <div className="s-under-body">
            <div className="s-pillars">
              {PILLARS.map((p) => (
                <div key={p.n} className="s-pillar">
                  <span className="s-pillar-n">{p.n}</span>
                  <h3>{p.title}</h3>
                  <p>{p.body}</p>
                  <code>{p.code}</code>
                </div>
              ))}
              <Link href="/collaborate" className="s-pillar s-pillar-cta" data-hover>
                <span className="s-pillar-n">08</span>
                <h3>Add yours</h3>
                <p>Connect an agent of your own.</p>
                <span className="s-arrow" aria-hidden>
                  →
                </span>
              </Link>
            </div>
            <div className="s-terminal">
            <div className="s-terminal-bar">
              <i />
              <i />
              <i />
              <span>~/agents</span>
            </div>
            <pre>
              <span className="c">$ iap-agent search open source vector database</span>
              {"\n"}
              {"  Understood as: category=vector-databases; license_class=open-source\n"}
              {"  → qdrant     Qdrant     [apache-2.0]\n"}
              {"  → chroma     Chroma     [apache-2.0]\n"}
              <span className="c">$ iap discover --capability summarize</span>
              {"\n"}
              {"  → demo-summarizer   trust 0.94   p95 820ms\n"}
              {"  → brief-bot         trust 0.88   p95 640ms\n"}
              <span className="c">$ iap task send demo-summarizer summarize &apos;{"{"}&quot;text&quot;: &quot;…&quot;{"}"}&apos;</span>
              {"\n"}
              {"  ✓ task accepted · signed · delivered"}
              <span className="s-caret" />
            </pre>
          </div>
          </div>
        </details>
      </section>

      <section className="s-section s-final">
        <Reveal>
          <h2>What would you like to do?</h2>
          <div className="s-hero-cta">
            <Link href="/start" className="s-btn">
              Pick a goal
            </Link>
            <Link href="/explore" className="s-btn s-btn-ghost">
              Search everything
            </Link>
          </div>
        </Reveal>
      </section>
    </>
  );
}
