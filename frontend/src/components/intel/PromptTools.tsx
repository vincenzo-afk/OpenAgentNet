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
  const [state, setState] = useState<{ busy?: boolean; ok?: boolean; error?: string; slug?: string; token?: string }>({});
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
      setState({ ok: true, slug: data.slug, token: data.edit_token });
    } catch (err) {
      setState({ error: (err as Error).message });
    }
  };
  if (state.ok)
    return (
      <div className="s-success">
        <p>{done}</p>
        {state.token && state.slug && (
          <p>
            Your edit token (shown once, so save it): <code>{state.token}</code>.{" "}
            <a href={`/prompts/edit/${encodeURIComponent(state.slug)}#token=${state.token}`}>Edit this prompt</a>
          </p>
        )}
      </div>
    );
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


export function EditPromptForm({ slug, content }: { slug: string; content: string }) {
  const [token, setToken] = useState("");
  const [text, setText] = useState(content);
  const [note, setNote] = useState("");
  const [msg, setMsg] = useState<{ ok?: boolean; text?: string }>({});
  useEffect(() => {
    const read = () => {
      const m = /token=([\w-]+)/.exec(window.location.hash);
      if (m) setToken(m[1]);
    };
    read();
    window.addEventListener("hashchange", read);
    return () => window.removeEventListener("hashchange", read);
  }, []);
  const save = async (ev: FormEvent) => {
    ev.preventDefault();
    setMsg({});
    try {
      const r = await fetch(`${API_BASE_URL}/intel/submit/prompt-edits/${encodeURIComponent(slug)}`, {
        method: "POST",
        headers: { "Content-Type": "application/json", "X-Edit-Token": token },
        body: JSON.stringify({ content: text, note: note || null }),
      });
      const data = await r.json().catch(() => ({}));
      if (!r.ok) throw new Error(typeof data.detail === "string" ? data.detail : `Error ${r.status}`);
      setMsg({ ok: true, text: `Saved as version ${data.version}. It waits for a moderator before it appears.` });
    } catch (err) {
      setMsg({ text: (err as Error).message });
    }
  };
  return (
    <form className="s-form" onSubmit={save}>
      <label className="s-ifield">
        Edit token
        <input value={token} onChange={(e) => setToken(e.target.value)} required autoComplete="off" />
      </label>
      <label className="s-ifield">
        Prompt
        <textarea value={text} onChange={(e) => setText(e.target.value)} rows={14} required minLength={10} />
      </label>
      <label className="s-ifield">
        What changed (optional)
        <input value={note} onChange={(e) => setNote(e.target.value)} maxLength={300} />
      </label>
      <button className="s-btn" type="submit">Save revision</button>
      {msg.text && <p className={msg.ok ? "s-success" : "s-error"} role="status">{msg.text}</p>}
    </form>
  );
}
