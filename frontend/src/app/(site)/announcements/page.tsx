import type { Metadata } from "next";
import { Unavailable } from "@/components/catalogue/Unavailable";
import { Chips, Pager } from "@/components/intel/Pager";
import { FollowButton } from "@/components/intel/Tracking";
import { day, first, getAnnouncements, pages, type Search } from "@/lib/intel";

export const metadata: Metadata = {
  title: "Announcements from AI publishers — OpenAgentNet",
  description: "Posts from the official blogs and news feeds of AI labs and platforms, linked to the original.",
  alternates: { canonical: "/announcements" },
};

type Props = { searchParams: Promise<Search> };

export default async function AnnouncementsPage({ searchParams }: Props) {
  const params = await searchParams;
  const data = await getAnnouncements(params, "official");
  if (!data) return <Unavailable />;
  const publisher = first(params.publisher);
  return (
    <div className="s-page">
      <section className="s-page-head">
        <span className="s-eyebrow">Announcements</span>
        <h1>Straight from the publishers.</h1>
        <p className="s-lead">
          Titles and links from the official blog or news feed of each publisher, newest first. These are announcements,
          not releases: a post is not counted as a version until the project publishes one.
        </p>
      </section>
      <Chips base="/announcements" params={params} name="publisher" allLabel="Every publisher" options={data.publishers.map((p) => [p, p])} />
      {publisher && <FollowButton kind="publisher" value={publisher} label={`Follow ${publisher}`} />}
      <ul className="s-feed">
        {data.items.map((a) => (
          <li key={a.url}>
            <a className="s-link" href={a.url} rel="noopener noreferrer" target="_blank">{a.title}</a>
            <p className="s-muted">
              {a.publisher} · {a.published_at ? day(a.published_at) : `seen ${day(a.discovered_at)}`}
            </p>
          </li>
        ))}
        {data.items.length === 0 && <li className="s-empty">Nothing recorded yet.</li>}
      </ul>
      <Pager base="/announcements" params={params} page={data.page} pages={pages(data)} />
    </div>
  );
}
