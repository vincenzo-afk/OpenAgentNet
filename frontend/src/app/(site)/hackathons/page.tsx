import type { Metadata } from "next";
import { FollowList } from "@/components/intel/FollowList";
import Link from "next/link";
import { Unavailable } from "@/components/catalogue/Unavailable";
import { Browse, Chips, Pager, ResultsBar, SearchForm } from "@/components/intel/Pager";
import { Endless } from "@/components/site/Endless";
import { first, getEvents, pages, qs, type Search } from "@/lib/intel";

export const metadata: Metadata = {
  title: "AI hackathons and competitions — InterAgent Protocol",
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
          {data.total.toLocaleString("en-GB")} events. Dates, prizes and eligibility are copied from the organiser&apos;s own page; the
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
        <SearchForm base="/hackathons" params={p} placeholder="Technology, theme, place or organiser" keep={["view"]} />
        <FollowList />
      </section>
      <Browse
        base="/hackathons"
        params={p}
        names={["format", "organizer_type", "students", "individuals", "beginner", "free"]}
        keep={["q", "view"]}
        filters={
          <>
            <Chips base="/hackathons" params={p} name="format" label="Format" allLabel="Any format" options={[["online", "Online"], ["offline", "In person"], ["hybrid", "Hybrid"]]} />
            <Chips
              base="/hackathons"
              params={p}
              name="organizer_type"
              label="Organiser"
              allLabel="Any organiser"
              options={[["company", "Company"], ["university", "University"], ["government", "Government"], ["community", "Community"]]}
            />
            <Chips base="/hackathons" params={p} name="students" label="Who can enter" allLabel="Anyone" options={[["true", "Open to students"]]} />
            <Chips base="/hackathons" params={p} name="individuals" label="Team size" allLabel="Teams or solo" options={[["true", "Solo entries allowed"]]} />
            <Chips base="/hackathons" params={p} name="beginner" label="Level" allLabel="Any level" options={[["true", "Beginner-friendly"]]} />
            <Chips base="/hackathons" params={p} name="free" label="Entry fee" allLabel="Free or paid" options={[["true", "Free to enter"]]} />
          </>
        }
      >
      <Chips
        look="tabs"
        base="/hackathons"
        params={p}
        name="view"
        label="When"
        allLabel={null}
        options={[["upcoming", "Upcoming and running"], ["active", "Running now"], ["closing-soon", "Closing in 7 days"], ["new", "Just announced"], ["past", "Past"]]}
      />
      <ResultsBar total={data.total} noun="events" />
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
      </Browse>
      <p className="s-muted">
        <a href="/feeds/hackathons.ics" className="s-link">
          Calendar of upcoming events (.ics)
        </a>{" "}
        · add it to your calendar app to get every start date and deadline.
      </p>
    </div>
  );
}
