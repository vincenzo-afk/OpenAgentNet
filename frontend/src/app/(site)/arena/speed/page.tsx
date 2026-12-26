import type { Metadata } from "next";
import { ArenaTabs, Model } from "@/components/arena/Bits";
import { Unavailable } from "@/components/catalogue/Unavailable";
import { Browse, Chips, Pager, ResultsBar, SearchForm } from "@/components/intel/Pager";
import { getSpeed } from "@/lib/arena";
import { first, pages, type Search } from "@/lib/intel";

export const metadata: Metadata = {
  title: "How fast AI models run — InterAgent Protocol",
  description: "Measured speed of open AI models on named graphics cards, one card at a time.",
  alternates: { canonical: "/arena/speed" },
};

export default async function SpeedPage({ searchParams }: { searchParams: Promise<Search> }) {
  const params = await searchParams;
  const data = await getSpeed(params);
  if (!data) return <Unavailable />;
  const text = (first(params.unit) || "tokens/s") === "tokens/s";
  const base = "/arena/speed";
  const shown = { ...params, unit: text ? "tokens/s" : "images/s", hardware: data.hardware || undefined };
  return (
    <div className="s-page">
      <section className="s-page-head">
        <span className="s-eyebrow">Speed</span>
        <h1>How fast do they run?</h1>
        <p className="s-lead">
          Open models, timed on one graphics card. Pick the card you have. Numbers from different cards are never put in one list, because they say more about the card than about the model.
        </p>
        <SearchForm base={base} params={params} placeholder="A model, e.g. llama" keep={["unit", "hardware", "precision"]} />
      </section>
      <ArenaTabs here="/arena/speed" />
      <Browse
        base={base}
        params={params}
        names={["hardware", "precision"]}
        keep={["unit", "q"]}
        filters={
          <>
            <Chips base={base} params={{ ...shown, hardware: undefined, precision: undefined }} name="unit" label="Kind" allLabel={null} options={[["tokens/s", "Text"], ["images/s", "Images"]]} />
            <Chips base={base} params={shown} name="hardware" label="Card" allLabel={null} options={data.choices.map((c) => [c, c])} />
            {data.precisions.length > 1 && <Chips base={base} params={shown} name="precision" label="Precision" options={data.precisions.map((c) => [c, c])} />}
          </>
        }
      >
        <ResultsBar total={data.total} noun={`measurements on ${data.hardware || "this card"}`} />
        {data.items.length === 0 ? (
          <p className="s-empty">Nothing was measured for this choice.</p>
        ) : (
          <div className="s-itable-wrap">
            <table className="s-itable">
              <thead>
                <tr>
                  <th>Model</th>
                  <th>{text ? "Tokens per second" : "Images per second"}</th>
                  {text && <th>First token after</th>}
                  <th>Settings</th>
                  <th>Source</th>
                </tr>
              </thead>
              <tbody>
                {data.items.map((r, i) => (
                  <tr key={i}>
                    <td>
                      <Model m={r.model} />
                    </td>
                    <td className="ar-num">{r.rate.toLocaleString("en-GB", { maximumFractionDigits: 1 })}</td>
                    {text && <td className="ar-num">{r.first_ms ? `${Math.round(r.first_ms)} ms` : "—"}</td>}
                    <td className="s-muted">
                      {Object.entries(r.setup)
                        .map(([k, v]) => `${k} ${v}`)
                        .join(" · ")}
                    </td>
                    <td className="ar-num">
                      <a className="s-link" href={r.url} target="_blank" rel="noopener noreferrer">
                        {text ? "LLM-Perf" : "timm"}
                      </a>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        <Pager base={base} params={params} page={data.page} pages={pages(data)} />
        <p className="s-muted">
          {text ? "Measured by Hugging Face in 2024: one request at a time, 256 tokens in. Newer software is usually faster." : "Measured by the author of the timm library, many pictures at once."}
        </p>
      </Browse>
    </div>
  );
}
