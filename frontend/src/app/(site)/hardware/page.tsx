import type { Metadata } from "next";
import Link from "next/link";
import { plainValue } from "@/lib/plain";
import { Unavailable } from "@/components/catalogue/Unavailable";
import { hardwareMatch, label, type HardwareMatch, type Params } from "@/lib/catalogue";

export const metadata: Metadata = {
  title: "Which AI models can my computer run? — InterAgent Protocol",
  description:
    "Enter your memory and GPU to find open models that should fit, with memory estimates at 4-bit and 16-bit.",
  alternates: { canonical: "/hardware" },
};

const DEVICES = ["cpu", "nvidia-gpu", "amd-gpu", "apple-silicon"];
const TASKS = ["chat", "coding", "reasoning", "vision", "embedding", "reranking", "stt", "tts", "image-generation"];
const one = (v: string | string[] | undefined) => (typeof v === "string" ? v : "");

const BEST = { fp16: "fits at full precision (16-bit)", q8: "fits at 8-bit", q4: "fits at 4-bit" };

function Fits({ items }: { items: HardwareMatch["items"] }) {
  return (
    <ul className="s-hw-list">
      {items.map((m) => (
        <li key={m.slug}>
          <Link href={`/r/${m.slug}`} className="s-link">
            {m.name}
          </Link>
          <span>
            {Number(m.attributes.parameters_b).toLocaleString("en-GB")}B parameters · ~{m.estimate.q4_gb} GB at 4-bit · ~{m.estimate.fp16_gb} GB at 16-bit
            {m.estimate.best_fit && <b> · {BEST[m.estimate.best_fit]}</b>}
          </span>
          <span className="s-muted">{m.license || label(m.license_class)}</span>
        </li>
      ))}
    </ul>
  );
}

export default async function HardwarePage({ searchParams }: { searchParams: Promise<Params> }) {
  const params = await searchParams;
  // With nothing entered yet, show what an ordinary 16 GB computer can run.
  const example = !params.device && !params.ram_gb;
  const device = example ? "cpu" : DEVICES.includes(one(params.device)) ? one(params.device) : "";
  const ram = example ? 16 : Number(one(params.ram_gb));
  const vram = Number(one(params.vram_gb));
  const task = TASKS.includes(one(params.task)) ? one(params.task) : "";
  let data = null;
  if (device && ram > 0) {
    const qs = new URLSearchParams({ device, ram_gb: String(ram) });
    if (vram > 0) qs.set("vram_gb", String(vram));
    if (task) qs.set("task", task);
    data = await hardwareMatch(qs);
    if (data === undefined) return <Unavailable />;
  }
  const withRam = data?.with_ram ?? [];

  return (
    <div className="s-page">
      <section className="s-page-head">
        <span className="s-eyebrow">Will it run on my computer?</span>
        <h1>AI that fits your computer.</h1>
        <p className="s-lead">Tell us how much memory you have. We show the most capable AI models that should fit, largest first. The sizes are estimates.</p>
        <form action="/hardware" className="s-hw-form">
          <label>
            What do you have?
            <select name="device" defaultValue={device || "cpu"}>
              {DEVICES.map((d) => (
                <option key={d} value={d}>
                  {plainValue("hardware", d) ?? label(d)}
                </option>
              ))}
            </select>
          </label>
          <label>
            Memory (RAM), in GB
            <input name="ram_gb" type="number" min="1" max="4096" step="1" defaultValue={ram || 16} required />
          </label>
          <label>
            Graphics card memory, in GB (if you have one)
            <input name="vram_gb" type="number" min="0" max="4096" step="1" defaultValue={vram || ""} />
          </label>
          <label>
            What for?
            <select name="task" defaultValue={task}>
              <option value="">Anything</option>
              {TASKS.map((t) => (
                <option key={t} value={t}>
                  {plainValue("tasks", t) ?? label(t)}
                </option>
              ))}
            </select>
          </label>
          <button type="submit" className="s-btn">
            Show what fits
          </button>
        </form>
      </section>

      {data && (
        <section aria-label="Models that fit">
          <p className="s-count">
            {example && "Example: a 16 GB computer with no GPU. "}
            About {data.usable_memory_gb} GB usable · models up to ~{data.max_parameters_b}B parameters at 4-bit.
          </p>
          <p className="s-note">{data.assumptions}</p>
          {data.items.length > 0 && <Fits items={data.items} />}
          {withRam.length > 0 && (
            <>
              <h2>Larger, using system RAM as well</h2>
              <p className="s-note">
                These need more than your GPU holds. Runtimes such as llama.cpp can keep part of the model in RAM (up to about{" "}
                {data.shared_memory_gb} GB together), which works but is much slower.
              </p>
              <Fits items={withRam} />
            </>
          )}
          {!data.items.length && !withRam.length && (
            <p className="s-empty">
              No listed model fits. Try <Link href="/explore/models">browsing all models</Link>.
            </p>
          )}
        </section>
      )}
    </div>
  );
}
