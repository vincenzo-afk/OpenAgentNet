"use client";

import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { FormEvent, Suspense, useState } from "react";
import { API_BASE_URL } from "@/lib/hub";

const TYPES = [
  ["models", "AI model"],
  ["agents", "AI agent"],
  ["mcp-servers", "MCP server"],
  ["tools", "AI tool"],
  ["skills", "Agent skill"],
  ["workflows", "Workflow / template"],
  ["coding-agents", "Coding agent"],
  ["frameworks", "Agent framework"],
  ["sdks", "SDK"],
  ["local-inference", "Local inference"],
  ["vector-databases", "Vector database"],
  ["observability", "Observability"],
  ["security", "AI security"],
];

function SubmitForm() {
  const params = useSearchParams();
  const correcting = params.get("kind") === "correction" && params.get("slug");
  const [kind, setKind] = useState<"new" | "correction" | "duplicate" | "claim">(correcting ? "correction" : "new");
  const [form, setForm] = useState({ name: "", resource_type: "tools", summary: "", website_url: "", repo_url: "", license: "", note: "" });
  const [state, setState] = useState<{ busy: boolean; done?: string; error?: string }>({ busy: false });
  const set = (k: keyof typeof form) => (e: { target: { value: string } }) => setForm({ ...form, [k]: e.target.value });

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setState({ busy: true });
    const body =
      kind === "new"
        ? {
            kind,
            note: form.note || null,
            payload: {
              name: form.name,
              resource_type: form.resource_type,
              categories: [form.resource_type],
              summary: form.summary,
              website_url: form.website_url || null,
              repo_url: form.repo_url || null,
              license: form.license || null,
            },
          }
        : { kind, resource_slug: params.get("slug"), note: form.note, payload: {} };
    try {
      const resp = await fetch(`${API_BASE_URL}/catalogue/submissions`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
      });
      const data = await resp.json().catch(() => ({}));
      if (!resp.ok) throw new Error(typeof data.detail === "string" ? data.detail : `Error ${resp.status}`);
      setState({ busy: false, done: data.message });
    } catch (err) {
      setState({ busy: false, error: (err as Error).message });
    }
  };

  if (state.done)
    return (
      <div className="s-online">
        <h3>Received.</h3>
        <p>{state.done} Submissions are reviewed before anything is published, and are labelled as community information.</p>
        <Link href="/explore" className="s-btn">
          Back to Explore
        </Link>
      </div>
    );

  return (
    <form className="s-form s-submit" onSubmit={submit}>
      {correcting ? (
        <div className="s-span-2 s-chips" role="radiogroup" aria-label="What is wrong?">
          {(["correction", "duplicate", "claim"] as const).map((k) => (
            <button key={k} type="button" role="radio" aria-checked={kind === k} className={kind === k ? "is-on" : ""} onClick={() => setKind(k)}>
              {k === "correction" ? "Wrong or missing information" : k === "duplicate" ? "Duplicate listing" : "I publish this resource"}
            </button>
          ))}
        </div>
      ) : (
        <>
          <label>
            Name
            <input required value={form.name} onChange={set("name")} placeholder="e.g. Qdrant" />
          </label>
          <label>
            Type
            <select value={form.resource_type} onChange={set("resource_type")}>
              {TYPES.map(([v, t]) => (
                <option key={v} value={v}>
                  {t}
                </option>
              ))}
            </select>
          </label>
          <label className="s-span-2">
            One-line description
            <input required maxLength={300} value={form.summary} onChange={set("summary")} />
          </label>
          <label>
            Official website <small>or documentation</small>
            <input type="url" value={form.website_url} onChange={set("website_url")} placeholder="https://" />
          </label>
          <label>
            Source repository <small>optional</small>
            <input type="url" value={form.repo_url} onChange={set("repo_url")} placeholder="https://github.com/…" />
          </label>
          <label>
            License <small>as the publisher states it</small>
            <input value={form.license} onChange={set("license")} placeholder="apache-2.0, proprietary…" />
          </label>
        </>
      )}
      {kind === "claim" ? (
        <p className="s-note s-span-2">
          Publishers claim listings by proving control of the website or repository, then edit it directly.{" "}
          <Link href={`/explore/claim?slug=${params.get("slug")}`}>Claim this listing →</Link>
        </p>
      ) : (
      <label className="s-span-2">
        {correcting ? "What should change? Include a link that shows it." : "Anything else? (optional)"}
        <textarea rows={4} maxLength={2000} required={Boolean(correcting)} value={form.note} onChange={set("note")} />
      </label>
      )}
      {state.error && <p className="s-error s-span-2">{state.error}</p>}
      <div className="s-form-nav s-span-2">
        <span />
        <button className="s-btn" disabled={state.busy || kind === "claim"}>
          {state.busy ? "Sending…" : "Send for review"}
        </button>
      </div>
    </form>
  );
}

export default function SubmitPage() {
  return (
    <div className="s-page">
      <section className="s-page-head">
        <span className="s-eyebrow">Contribute</span>
        <h1>
          Suggest a
          <br />
          <span className="s-outline-text">resource.</span>
        </h1>
        <p className="s-lead">
          Add something missing, fix a listing, or claim one you publish. A moderator reviews every submission, and
          nothing appears as verified until it has been checked.
        </p>
      </section>
      <Suspense>
        <SubmitForm />
      </Suspense>
    </div>
  );
}
