import type { Metadata } from "next";
import Link from "next/link";
import { FollowButton } from "@/components/intel/Tracking";
import { notFound } from "next/navigation";
import { Unavailable } from "@/components/catalogue/Unavailable";
import { day, getPriceHistory, usd } from "@/lib/intel";

type Props = { params: Promise<{ id: string[] }> };

export async function generateMetadata({ params }: Props): Promise<Metadata> {
  const { id } = await params;
  return { title: `Price history: ${id.join("/")} — InterAgent Protocol`, alternates: { canonical: `/pricing/${id.join("/")}` } };
}

export default async function PriceHistoryPage({ params }: Props) {
  const id = (await params).id.map(decodeURIComponent).join("/");
  const data = await getPriceHistory(id);
  if (data === undefined) return <Unavailable />;
  if (!data) notFound();
  const last = data.history[data.history.length - 1];
  return (
    <div className="s-page">
      <nav className="s-crumbs">
        <Link href="/pricing">Pricing</Link> /
      </nav>
      <section className="s-page-head">
        <span className="s-eyebrow">Price history</span>
        <h1>{last.name}</h1>
        <p className="s-lead">
          <span className="s-mono">{data.model_id}</span> on OpenRouter.{" "}
          {last.available
            ? `Now ${usd(last.prompt_usd_per_mtok)} per million input tokens and ${usd(last.completion_usd_per_mtok)} per million output tokens.`
            : `No longer listed since ${day(last.at)}.`}
          {last.hf_id && (
            <>
              {" "}Weights: <a className="s-link" href={`https://huggingface.co/${last.hf_id}`} rel="noopener noreferrer" target="_blank">{last.hf_id}</a>.
            </>
          )}
        </p>
        <div className="s-toolbar">
          <FollowButton kind="price" value={data.model_id} label="Tell me when the price changes" />
        </div>
      </section>
      <div className="s-itable-wrap">
        <table className="s-itable">
          <thead>
            <tr>
              <th>Recorded</th>
              <th>Input / 1M</th>
              <th>Output / 1M</th>
              <th>Context</th>
              <th>Change</th>
            </tr>
          </thead>
          <tbody>
            {data.history.map((h, i) => (
              <tr key={i}>
                <td>{day(h.at)}</td>
                <td>{usd(h.prompt_usd_per_mtok)}</td>
                <td>{usd(h.completion_usd_per_mtok)}</td>
                <td>{h.context_length ? h.context_length.toLocaleString("en-GB") : "—"}</td>
                <td>{i === 0 ? "First seen" : !h.available ? "Withdrawn" : !data.history[i - 1].available ? "Listed again" : "Changed"}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="s-muted">History starts when InterAgent Protocol first recorded the model, not when it was released.</p>
    </div>
  );
}
