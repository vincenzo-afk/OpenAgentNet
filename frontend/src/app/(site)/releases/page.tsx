import type { Metadata } from "next";
import { Unavailable } from "@/components/catalogue/Unavailable";
import { Browse, Chips, Pager, ResultsBar } from "@/components/intel/Pager";
import { Endless } from "@/components/site/Endless";
import { first, getReleases, pages, qs, type Search } from "@/lib/intel";

export const metadata: Metadata = {
  title: "AI release tracker — OpenAgentNet",
  description: "Published releases of AI frameworks, inference engines, agents, MCP servers and SDKs, with notes and flags.",
  alternates: { canonical: "/releases" },
};

type Props = { searchParams: Promise<Search> };

export default async function ReleasesPage({ searchParams }: Props) {
  const params = await searchParams;
  const days = first(params.days) || "30";
  const extra = { days, latest: first(params.every) === "true" ? undefined : "true" };
  const keep = ["category", "flag", "prereleases", "publisher"];
  const data = await getReleases(qs(params, [...keep, "page"], extra));
  const path = `/intel/releases${qs(params, keep, extra)}`;
  if (!data) return <Unavailable />;
  const p = { ...params, days };
  return (
    <div className="s-page">
      <section className="s-page-head">
        <span className="s-eyebrow">Releases</span>
        <h1>What just shipped.</h1>
        <p className="s-lead">
          {data.total.toLocaleString()} {first(params.every) === "true" ? "releases" : "projects with a release"} in the last {data.days} days, read from GitHub Releases, changelog files and package
          registries of listings in the catalogue. Only published releases count: commits and bare tags are never reported as releases. Flags such as
          &quot;breaking changes&quot; come from the wording of the release notes, not from our own analysis.
        </p>
      </section>
      <Browse
        base="/releases"
        params={p}
        names={["category", "flag", "every", "prereleases"]}
        keep={["days", "publisher"]}
        filters={
          <>
            <Chips base="/releases" params={p} name="days" label="Period" allLabel={null} options={[["7", "7 days"], ["30", "30 days"], ["90", "90 days"]]} />
            <Chips
              base="/releases"
              params={p}
              name="category"
              label="Category"
              allLabel="Every category"
              options={[
                ["frameworks", "Frameworks"],
                ["local-inference", "Inference engines"],
                ["coding-agents", "Coding agents"],
                ["agents", "Agents"],
                ["mcp-servers", "MCP servers"],
                ["sdks", "SDKs"],
                ["tools", "Tools"],
                ["browsers", "Browsers"],
              ]}
            />
            <Chips
              base="/releases"
              params={p}
              name="flag"
              label="Notes mention"
              allLabel="Anything"
              options={[["breaking", "Breaking changes"], ["security", "Security"], ["deprecation", "Deprecations"], ["migration", "Migration"]]}
            />
            <Chips base="/releases" params={p} name="every" label="Per project" allLabel="Latest release only" options={[["true", "Every release"]]} />
            <Chips base="/releases" params={p} name="prereleases" label="Stability" allLabel="Stable only" options={[["true", "Include pre-releases"]]} />
          </>
        }
      >
      <ResultsBar total={data.total} noun={first(params.every) === "true" ? "releases, newest first" : "projects, newest release first"} />
      <Endless
        key={path}
        kind="releases"
        initial={data.items}
        page={data.page}
        pages={pages(data)}
        more={path}
        empty={<p className="s-empty">No releases in this window. Try a longer one.</p>}
      />
      <noscript>
        <Pager base="/releases" params={p} page={data.page} pages={pages(data)} />
      </noscript>
      </Browse>
      <p className="s-muted">
        Follow resources from their pages to see their releases on <a href="/following" className="s-link">Following</a>, or
        subscribe to the <a href="/feeds/releases.xml" className="s-link">releases Atom feed</a>.
      </p>
    </div>
  );
}
