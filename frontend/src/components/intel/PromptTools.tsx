"use client";

import { FormEvent, useEffect, useMemo, useState } from "react";
import { API_BASE_URL } from "@/lib/hub";

/** Fill in a prompt's {{variables}} locally, preview it and copy it. Nothing is sent anywhere. */
export function PromptFiller({ content, variables }: { content: string; variables: string[] }) {
  const [vals, setVals] = useState<Record<string, string>>({});
  const filled = useMemo(
    () => content.replace(/\{\{\s*([A-Za-z_][A-Za-z0-9_]*)\s*\}\}/g, (m, k) => (vals[k] ? vals[k] : m)),
    [content, vals],
  );
  const [copied, setCopied] = useState(false);
  return (
    <div className="s-prompt-tool">
      {variables.length > 0 && (
        <div className="s-form">
          {variables.map((v) => (
            <label key={v} className="s-ifield">
              <span>{v}</span>
              <textarea rows={2} value={vals[v] || ""} onChange={(e) => setVals({ ...vals, [v]: e.target.value })} />
            </label>
          ))}
        </div>
      )}
      <pre className="s-code s-prompt-text">{filled}</pre>
      <button
        type="button"
        className="s-btn"
        onClick={async () => {
          await navigator.clipboard.writeText(filled);
          setCopied(true);
          setTimeout(() => setCopied(false), 1400);
        }}
      >
        {copied ? "Copied ✓" : variables.length ? "Copy filled-in prompt" : "Copy prompt"}
      </button>
    </div>
  );
}

export function ReportPrompt({ slug }: { slug: string }) {
  const [open, setOpen] = useState(false);
  const [reason, setReason] = useState("");
  const [state, setState] = useState<"idle" | "busy" | "done" | "error">("idle");
  if (state === "done") return <p className="s-note">Thanks, a moderator will look at it.</p>;
  if (!open)
    return (
      <button type="button" className="s-linkbtn" onClick={() => setOpen(true)}>
        Report a problem with this prompt
      </button>
    );
  return (
    <form
      className="s-inline-form"
      onSubmit={async (e) => {
        e.preventDefault();
        setState("busy");
        const r = await fetch(`${API_BASE_URL}/intel/submit/prompt-reports/${encodeURIComponent(slug)}`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ reason }),
        }).catch(() => null);
        setState(r?.ok ? "done" : "error");
      }}
    >
      <input required minLength={3} maxLength={500} placeholder="What is wrong?" value={reason} onChange={(e) => setReason(e.target.value)} />
      <button className="s-btn s-btn-sm" disabled={state === "busy"}>
        Send
      </button>
      {state === "error" && <span className="s-error">Could not send.</span>}
    </form>
  );
}

type Field = { key: string; label: string; type?: "text" | "textarea" | "select" | "url" | "datetime-local" | "number" | "checkbox"; options?: [string, string][]; required?: boolean; hint?: string };

/** Generic moderated submission form (prompts and events). */
export function SubmitForm({
  endpoint,
  fields,
  initial = {},
  lists = [],
  done,
}: {
  endpoint: string;
  fields: Field[];
  initial?: Record<string, string>;
  lists?: string[];
  done: string;
}) {
  const [form, setForm] = useState<Record<string, string | boolean>>(initial);
  const [state, setState] = useState<{ busy?: boolean; ok?: boolean; error?: string }>({});
  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setState({ busy: true });
    const body: Record<string, unknown> = {};
    for (const f of fields) {
      const v = form[f.key];
      if (v === undefined || v === "" || v === false) continue; // unchecked box = not stated
      if (lists.includes(f.key)) body[f.key] = String(v).split(",").map((s) => s.trim()).filter(Boolean);
      else if (f.type === "number") body[f.key] = Number(v);
      else if (f.type === "datetime-local") body[f.key] = new Date(String(v)).toISOString();
      else body[f.key] = v;
    }
    try {
      const r = await fetch(`${API_BASE_URL}${endpoint}`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
      });
      const data = await r.json().catch(() => ({}));
      if (!r.ok)
        throw new Error(
          typeof data.detail === "string"
            ? data.detail
            : Array.isArray(data.detail)
              ? data.detail.map((d: { loc: string[]; msg: string }) => `${d.loc.at(-1)}: ${d.msg}`).join("; ")
              : `Error ${r.status}`,
        );
      setState({ ok: true });
    } catch (err) {
      setState({ error: (err as Error).message });
    }
  };
  if (state.ok) return <p className="s-success">{done}</p>;
  return (
    <form className="s-form" onSubmit={submit}>
      {fields.map((f) => (
        <label key={f.key} className="s-ifield">
          <span>
            {f.label}
            {f.required && " *"}
          </span>
          {f.type === "textarea" ? (
            <textarea rows={f.key === "content" ? 10 : 3} required={f.required} value={String(form[f.key] ?? "")} onChange={(e) => setForm({ ...form, [f.key]: e.target.value })} />
          ) : f.type === "select" ? (
            <select required={f.required} value={String(form[f.key] ?? "")} onChange={(e) => setForm({ ...form, [f.key]: e.target.value })}>
              {!f.required && <option value="">—</option>}
              {f.options?.map(([v, l]) => (
                <option key={v} value={v}>
                  {l}
                </option>
              ))}
            </select>
          ) : f.type === "checkbox" ? (
            <input type="checkbox" checked={Boolean(form[f.key])} onChange={(e) => setForm({ ...form, [f.key]: e.target.checked })} />
          ) : (
            <input type={f.type || "text"} required={f.required} value={String(form[f.key] ?? "")} onChange={(e) => setForm({ ...form, [f.key]: e.target.value })} />
          )}
          {f.hint && <small className="s-hint">{f.hint}</small>}
        </label>
      ))}
      {state.error && <p className="s-error">{state.error}</p>}
      <button className="s-btn" disabled={state.busy}>
        {state.busy ? "Sending…" : "Submit for review"}
      </button>
    </form>
  );
}

/** One anonymous "helpful" vote per browser (remembered locally; the API also rate-limits per IP). */
export function HelpfulVote({ slug, count }: { slug: string; count: number }) {
  const key = `oan.helpful.${slug}`;
  const [voted, setVoted] = useState(false);
  const [n, setN] = useState(count);
  useEffect(() => setVoted(localStorage.getItem(key) === "1"), [key]);
  return (
    <button
      type="button"
      className={`s-btn s-btn-sm ${voted ? "" : "s-btn-ghost"}`}
      disabled={voted}
      onClick={async () => {
        const r = await fetch(`${API_BASE_URL}/intel/submit/prompt-votes/${encodeURIComponent(slug)}`, { method: "POST" }).catch(() => null);
        if (r?.ok) {
          localStorage.setItem(key, "1");
          setVoted(true);
          const data = await r.json().catch(() => ({}));
          setN(typeof data.helpful === "number" ? data.helpful : n + 1);
        }
      }}
    >
      {voted ? "Marked helpful ✓" : "Helpful"} · {n}
    </button>
  );
}
