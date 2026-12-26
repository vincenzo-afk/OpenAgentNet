import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";
import { Unavailable } from "@/components/catalogue/Unavailable";
import { day, first, getPromptDiff, type Search } from "@/lib/intel";

export const metadata: Metadata = { title: "Compare prompt versions — InterAgent Protocol", robots: { index: false } };

type Props = { params: Promise<{ slug: string }>; searchParams: Promise<Search> };

export default async function ComparePrompt({ params, searchParams }: Props) {
  const { slug } = await params;
  const q = await searchParams;
  const d = await getPromptDiff(slug, first(q.a) || "1", first(q.b) || "1");
  if (d === undefined) return <Unavailable />;
  if (!d) notFound();
  const added = d.lines.filter((l) => l.op === "+").length;
  const removed = d.lines.filter((l) => l.op === "-").length;
  return (
    <div className="s-page">
      <nav className="s-crumbs">
        <Link href="/prompts">Prompts</Link> / <Link href={`/prompts/${slug}`}>{d.title}</Link> /
      </nav>
      <section className="s-page-head">
        <span className="s-eyebrow">Compare versions</span>
        <h1 className="s-h1-sm">
          v{d.old.version} → v{d.new.version}
        </h1>
        <p className="s-lead">
          {day(d.old.created_at)} → {day(d.new.created_at)} · {added} line(s) added, {removed} removed
          {d.new.note && ` · “${d.new.note}”`}
        </p>
      </section>
      <pre className="s-code s-diff">
        {d.lines.map((l, i) => (
          <span key={i} className={l.op === "+" ? "is-add" : l.op === "-" ? "is-del" : ""}>
            {l.op === " " ? "  " : `${l.op} `}
            {l.text}
            {"\n"}
          </span>
        ))}
      </pre>
    </div>
  );
}
