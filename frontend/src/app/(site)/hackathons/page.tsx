import type { Metadata } from "next";
import Link from "next/link";
import { Unavailable } from "@/components/catalogue/Unavailable";
import { Chips, MoreFilters, Pager, SearchForm } from "@/components/intel/Pager";
import { Endless } from "@/components/site/Endless";
import { first, getEvents, pages, qs, type Search } from "@/lib/intel";

export const metadata: Metadata = {
  title: "AI hackathons and competitions — OpenAgentNet",
  description: "Upcoming AI hackathons, ML competitions and developer challenges, with deadlines from the organisers.",
  alternates: { canonical: "/hackathons" },
};

export default async function HackathonsPage({ searchParams }: { searchParams: Promise<Search> }) {
  const params = await searchParams;
  const view = first(params.view) || "upcoming";
  const keep = ["q", "country", "city", "format", "students", "individuals", "beginner", "free", "organizer", "organizer_type", "theme", "min_prize"];
  const data = await getEvents(qs(params, [...keep, "page"], { view }));
  const path = `/intel/hackathons${qs(params, keep, { view })}`;
  if (!data) return <Unavailable />;
  const p = { ...params, view };
  return (
    <div className="s-page">
      <section className="s-page-head">
        <span className="s-eyebrow">Hackathons</span>
        <h1>Build something, with a deadline.</h1>
        <p className="s-lead">
          {data.total.toLocaleString()} events. Dates, prizes and eligibility are copied from the organiser&apos;s own page; the
          status shown is worked out from those dates. Always check the official page before registering.{" "}
          <Link href="/hackathons/submit" className="s-link">
            List an event
          </Link>
          . Writing a paper instead? See{" "}
          <Link href="/conferences" className="s-link">
            conference deadlines
          </Link>
          .
        </p>
      </section>
      <Chips
        base="/hackathons"
        params={p}
        name="view"
        allLabel={null}
        options={[["upcoming", "Upcoming and running"], ["active", "Running now"], ["closing-soon", "Registration closing in 7 days"], ["new", "Recently announced"], ["past", "Past"]]}
      />
      <SearchForm base="/hackathons" params={p} placeholder="Technology, theme, place or organiser" keep={["view"]} />
      <MoreFilters active={["format", "organizer_type", "students", "individuals", "beginner", "free"].filter((k) => first(params[k])).length}>
      <Chips base="/hackathons" params={p} name="format" allLabel="Any format" options={[["online", "Online"], ["offline", "In person"], ["hybrid", "Hybrid"]]} />
      <Chips
        base="/hackathons"
        params={p}
        name="organizer_type"
        allLabel="Any organiser"
        options={[["company", "Company"], ["university", "University"], ["government", "Government"], ["community", "Community"]]}
      />
      <Chips base="/hackathons" params={p} name="students" allLabel="Anyone" options={[["true", "Open to students"]]} />
      <Chips base="/hackathons" params={p} name="individuals" allLabel="Teams or solo" options={[["true", "Solo entries allowed"]]} />
      <Chips base="/hackathons" params={p} name="beginner" allLabel="Any level" options={[["true", "Beginner-friendly"]]} />
      <Chips base="/hackathons" params={p} name="free" allLabel="Free or paid" options={[["true", "Free to enter"]]} />
      </MoreFilters>
      <Endless
        key={path}
        kind="events"
        initial={data.items}
        page={data.page}
        pages={pages(data)}
        more={path}
        empty={
          <p className="s-empty">
            No events here yet. Organisers can <Link href="/hackathons/submit">list one</Link>; every listing is checked
            against its official page.
          </p>
        }
      />
      <noscript>
        <Pager base="/hackathons" params={p} page={data.page} pages={pages(data)} />
      </noscript>
      <p className="s-muted">
        <a href="/feeds/hackathons.ics" className="s-link">
          Calendar of upcoming events (.ics)
        </a>{" "}
        · add it to your calendar app to get every start date and deadline.
      </p>
    </div>
  );
}
