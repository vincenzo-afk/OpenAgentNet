import type { Metadata } from "next";
import { Unavailable } from "@/components/catalogue/Unavailable";
import { Browse, Chips, Pager, ResultsBar } from "@/components/intel/Pager";
import { FollowButton } from "@/components/intel/Tracking";
import { Endless } from "@/components/site/Endless";
import { first, getAnnouncements, pages, qs, type Search } from "@/lib/intel";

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
        {publisher && <FollowButton kind="publisher" value={publisher} label={`Follow ${publisher}`} />}
      </section>
      <Browse
        base="/announcements"
        params={params}
        names={["publisher"]}
        keep={["q"]}
        filters={<Chips base="/announcements" params={params} name="publisher" label="Publisher" allLabel="Every publisher" options={data.publishers.map((p) => [p, p])} />}
      >
      <ResultsBar total={data.total} noun="posts, newest first" />
      <Endless
        key={publisher}
        kind="news"
        initial={data.items}
        page={data.page}
        pages={pages(data)}
        more={`/intel/announcements${qs(params, ["publisher", "q"], { kind: "official" })}`}
        empty={<p className="s-empty">Nothing recorded yet.</p>}
      />
      <noscript>
        <Pager base="/announcements" params={params} page={data.page} pages={pages(data)} />
      </noscript>
      </Browse>
    </div>
  );
}
