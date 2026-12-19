"use client";

import { FormEvent, useState } from "react";
import { API_BASE_URL } from "@/lib/hub";

export function CollectionForm() {
  const [open, setOpen] = useState(false);
  const [form, setForm] = useState({ title: "", summary: "", slugs: "", curator: "" });
  const [state, setState] = useState<{ busy?: boolean; done?: boolean; error?: string }>({});
  const set = (k: keyof typeof form) => (e: { target: { value: string } }) => setForm({ ...form, [k]: e.target.value });

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setState({ busy: true });
    const slugs = form.slugs
      .split(/[\s,]+/)
      .map((s) => s.replace(/^.*\/r\//, "").trim())
      .filter(Boolean);
    try {
      const resp = await fetch(`${API_BASE_URL}/catalogue/submissions`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          kind: "collection",
          payload: { title: form.title, summary: form.summary, slugs, curator: form.curator || null },
        }),
      });
      const data = await resp.json().catch(() => ({}));
      if (!resp.ok) throw new Error(typeof data.detail === "string" ? data.detail : `Error ${resp.status}`);
      setState({ done: true });
    } catch (err) {
      setState({ error: (err as Error).message });
    }
  };

  if (state.done) return <p className="s-note">Thanks. A moderator will review your collection before it is published.</p>;
  if (!open)
    return (
      <button type="button" className="s-btn s-btn-ghost" onClick={() => setOpen(true)}>
        Suggest a collection
      </button>
    );
  return (
    <form className="s-form s-submit" onSubmit={submit} aria-label="Suggest a collection">
      <label>
        Title
        <input required minLength={3} maxLength={120} value={form.title} onChange={set("title")} placeholder="e.g. Local speech stack" />
      </label>
      <label>
        Your name <small>optional, shown as curator</small>
        <input maxLength={80} value={form.curator} onChange={set("curator")} />
      </label>
      <label className="s-span-2">
        What is it for?
        <input maxLength={500} value={form.summary} onChange={set("summary")} />
      </label>
      <label className="s-span-2">
        Listings <small>2–30 slugs or listing links, separated by commas or spaces</small>
        <textarea required rows={3} value={form.slugs} onChange={set("slugs")} placeholder="whisper-cpp, pipecat, ollama" />
      </label>
      {state.error && <p className="s-error s-span-2">{state.error}</p>}
      <div className="s-form-nav s-span-2">
        <button type="button" className="s-btn s-btn-ghost" onClick={() => setOpen(false)}>
          Cancel
        </button>
        <button className="s-btn" disabled={state.busy}>
          Send for review
        </button>
      </div>
    </form>
  );
}
