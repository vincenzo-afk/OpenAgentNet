"use client";

import Link from "next/link";
import { FormEvent, useCallback, useEffect, useState } from "react";
import { call, parseAttributes } from "@/lib/moderation";
import { moveOldSignIns, signedIn, signIn, signOut } from "@/lib/session";
import { IntelQueue } from "@/components/moderation/IntelQueue";
import { ProfileQueue } from "@/components/moderation/ProfileQueue";

interface Submission {
  id: string;
  kind: "new" | "correction" | "duplicate" | "claim" | "collection";
  resource_slug: string | null;
  payload: Record<string, unknown>;
  note: string | null;
  status: string;
  created_at: string;
}

const CHECKS = [
  ["source_checked", "Source checked"],
  ["publisher_checked", "Publisher identity checked"],
  ["metadata_checked", "Metadata checked"],
  ["docs_checked", "Documentation checked"],
  ["license_identified", "License identified"],
  ["integrity_checked", "Package integrity checked"],
  ["security_scanned", "Security scan completed"],
  ["install_tested", "Installation tested"],
  ["execution_tested", "Execution tested"],
  ["compatibility_tested", "Compatibility tested"],
];
const TABS = ["Queue", "Edit listing", "Verification", "Relations", "Prompts & events", "Profiles"] as const;
type Tab = (typeof TABS)[number];

function Flash({ msg }: { msg: { ok?: string; error?: string } }) {
  if (msg.error) return <p className="s-error" role="alert">{msg.error}</p>;
  if (msg.ok) return <p className="s-note" role="status">{msg.ok}</p>;
  return null;
}

function SignIn({ onToken }: { onToken: (t: string) => void }) {
  const [value, setValue] = useState("");
  return (
    <form
      className="s-form s-mod-signin"
      onSubmit={(e) => {
        e.preventDefault();
        if (value.trim()) onToken(value.trim());
      }}
    >
      <label>
        Moderator token
        <small>
          An operator creates one on the server with <code>python -m app.catalogue moderator-token your-name</code>. It is
          kept only for this browser tab.
        </small>
        <input type="password" autoComplete="off" value={value} onChange={(e) => setValue(e.target.value)} required />
      </label>
      <button className="s-btn">Sign in</button>
    </form>
  );
}

function Queue({ onEdit }: { onEdit: (slug: string) => void }) {
  const [status, setStatus] = useState("pending");
  const [items, setItems] = useState<Submission[] | null>(null);
  const [msg, setMsg] = useState<{ ok?: string; error?: string }>({});
  const load = useCallback(async () => {
    try {
      const data = await call<{ submissions: Submission[] }>(`/moderation/submissions?status=${status}`, {}, "moderator");
      setItems(data.submissions);
    } catch (err) {
      setMsg({ error: (err as Error).message });
    }
  }, [status]);
  useEffect(() => {
    void load();
  }, [load]);

  const decide = async (id: string, decision: "accept" | "reject") => {
    setMsg({});
    try {
      const r = await call<{ status: string; resource_slug?: string; action?: string; collection_slug?: string }>(
        `/moderation/submissions/${id}`,
        { method: "POST", body: JSON.stringify({ decision }) },
        "moderator",
      );
      setMsg({
        ok: r.resource_slug
          ? `Published as ${r.resource_slug} (${r.action}).`
          : r.collection_slug
            ? `Collection published at /collections/${r.collection_slug}.`
            : `Marked ${r.status}.`,
      });
      await load();
    } catch (err) {
      setMsg({ error: (err as Error).message });
    }
  };

  return (
    <section aria-label="Submission queue">
      <div className="s-chips" role="radiogroup" aria-label="Status">
        {["pending", "accepted", "rejected"].map((s) => (
          <button key={s} type="button" role="radio" aria-checked={status === s} className={status === s ? "is-on" : ""} onClick={() => setStatus(s)}>
            {s}
          </button>
        ))}
      </div>
      <Flash msg={msg} />
      {items === null ? (
        <p className="s-count">Loading…</p>
      ) : items.length === 0 ? (
        <p className="s-empty">Nothing {status}.</p>
      ) : (
        <ul className="s-mod-list">
          {items.map((s) => (
            <li key={s.id} className="s-mod-item">
              <div className="s-mod-meta">
                <span className="s-tag">{s.kind}</span>
                <span className="s-muted">{new Date(s.created_at).toLocaleString()}</span>
              </div>
              {s.kind === "new" ? (
                <>
                  <h3>{String(s.payload.name ?? "Untitled")}</h3>
                  <p>{String(s.payload.summary ?? "")}</p>
                  <dl className="s-mod-dl">
                    {["resource_type", "website_url", "repo_url", "license"].map((k) =>
                      s.payload[k] ? (
                        <div key={k}>
                          <dt>{k.replace("_", " ")}</dt>
                          <dd>{String(s.payload[k])}</dd>
                        </div>
                      ) : null,
                    )}
                  </dl>
                </>
              ) : s.kind === "collection" ? (
                <>
                  <h3>{String(s.payload.title ?? "Untitled collection")}</h3>
                  <p>{String(s.payload.summary ?? "")}</p>
                  <p className="s-muted">
                    {((s.payload.slugs as string[]) || []).map((slug, i) => (
                      <span key={slug}>
                        {i > 0 && ", "}
                        <Link href={`/r/${slug}`} className="s-link">
                          {slug}
                        </Link>
                      </span>
                    ))}
                  </p>
                </>
              ) : (
                <h3>
                  <Link href={s.resource_slug?.startsWith("free:") ? `/free/${s.resource_slug.slice(5)}` : `/r/${s.resource_slug}`} className="s-link">
                    {s.resource_slug}
                  </Link>
                </h3>
              )}
              {s.note && <p className="s-mod-note">{s.note}</p>}
              {s.kind === "claim" && (
                <p className="s-muted">Publisher claims verify themselves automatically; reject stale ones here.</p>
              )}
              {s.status === "pending" && (
                <div className="s-mod-actions">
                  {s.kind !== "claim" && (
                    <button className="s-btn s-btn-sm" onClick={() => decide(s.id, "accept")}>
                      {s.kind === "new" || s.kind === "collection" ? "Publish" : "Mark done"}
                    </button>
                  )}
                  {s.kind !== "new" && s.kind !== "collection" && s.resource_slug && !s.resource_slug.startsWith("free:") && (
                    <button className="s-btn s-btn-sm s-btn-ghost" onClick={() => onEdit(s.resource_slug!)}>
                      Edit listing
                    </button>
                  )}
                  <button className="s-btn s-btn-sm s-btn-ghost" onClick={() => decide(s.id, "reject")}>
                    Reject
                  </button>
                </div>
              )}
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

const EDIT_FIELDS = ["summary", "publisher", "license", "website_url", "docs_url"] as const;
const SELECTS: Record<string, string[]> = {
  license_class: ["", "open-source", "open-weight", "source-available", "proprietary", "unknown"],
  pricing: ["", "free", "freemium", "paid", "usage-based", "unknown"],
  maintenance_status: ["", "active", "maintained", "unmaintained", "archived", "unknown"],
  information_status: ["", "official", "extracted", "community", "verified", "unverified"],
};

function EditListing({ slug: initial }: { slug: string }) {
  const [slug, setSlug] = useState(initial);
  const [form, setForm] = useState<Record<string, string>>({});
  const [original, setOriginal] = useState<Record<string, unknown>>({});
  const [msg, setMsg] = useState<{ ok?: string; error?: string }>({});
  const set = (k: string) => (e: { target: { value: string } }) => setForm({ ...form, [k]: e.target.value });

  const load = async (s: string) => {
    setMsg({});
    try {
      const r = await call<Record<string, unknown>>(`/resources/${encodeURIComponent(s)}`);
      const next: Record<string, string> = {};
      for (const k of [...EDIT_FIELDS, ...Object.keys(SELECTS), "description"]) next[k] = r[k] == null ? "" : String(r[k]);
      next.tags = ((r.tags as string[]) || []).join(", ");
      next.attributes = Object.entries((r.attributes as Record<string, unknown>) || {})
        .map(([k, v]) => `${k}=${Array.isArray(v) ? v.join(", ") : v}`)
        .join("\n");
      setOriginal((r.attributes as Record<string, unknown>) || {});
      setForm(next);
    } catch (err) {
      setMsg({ error: (err as Error).message });
    }
  };
  useEffect(() => {
    if (initial) void load(initial);
  }, [initial]);

  const save = async (e: FormEvent, extra: Record<string, unknown> = {}) => {
    e.preventDefault();
    setMsg({});
    const body: Record<string, unknown> = { ...extra };
    for (const k of [...EDIT_FIELDS, "description"]) if (form[k] !== undefined) body[k] = form[k] || null;
    for (const k of Object.keys(SELECTS)) if (form[k]) body[k] = form[k];
    if (form.tags !== undefined) body.tags = form.tags.split(",").map((t) => t.trim()).filter(Boolean);
    if (form.attributes !== undefined) body.attributes = parseAttributes(form.attributes, original);
    try {
      const r = await call<{ changed: string[] }>(`/moderation/resources/${encodeURIComponent(slug)}`, { method: "PATCH", body: JSON.stringify(body) }, "moderator");
      setMsg({ ok: `Saved: ${r.changed.join(", ") || "nothing changed"}.` });
    } catch (err) {
      setMsg({ error: (err as Error).message });
    }
  };

  return (
    <section aria-label="Edit listing">
      <form
        className="s-inline-form"
        onSubmit={(e) => {
          e.preventDefault();
          void load(slug);
        }}
      >
        <label htmlFor="mod-slug" className="sr-only">Listing slug</label>
        <input id="mod-slug" value={slug} onChange={(e) => setSlug(e.target.value)} placeholder="listing slug, e.g. ollama" required />
        <button className="s-btn">Load</button>
      </form>
      <Flash msg={msg} />
      {Object.keys(form).length > 0 && (
        <form className="s-form s-submit" onSubmit={(e) => save(e)}>
          {EDIT_FIELDS.map((k) => (
            <label key={k} className={k === "summary" ? "s-span-2" : undefined}>
              {k.replace("_", " ")}
              <input value={form[k] ?? ""} onChange={set(k)} />
            </label>
          ))}
          {Object.entries(SELECTS).map(([k, opts]) => (
            <label key={k}>
              {k.replace("_", " ")}
              <select value={form[k] ?? ""} onChange={set(k)}>
                {opts.map((o) => (
                  <option key={o} value={o}>
                    {o || "—"}
                  </option>
                ))}
              </select>
            </label>
          ))}
          <label className="s-span-2">
            Description
            <textarea rows={5} value={form.description ?? ""} onChange={set("description")} />
          </label>
          <label className="s-span-2">
            Tags <small>comma separated</small>
            <input value={form.tags ?? ""} onChange={set("tags")} />
          </label>
          <label className="s-span-2">
            Attributes <small>one key=value per line; lists use commas. Checked against the category&apos;s filters.</small>
            <textarea rows={6} value={form.attributes ?? ""} onChange={set("attributes")} />
          </label>
          <div className="s-form-nav s-span-2">
            <button type="button" className="s-btn s-btn-ghost" onClick={(e) => save(e as unknown as FormEvent, { hidden: true })}>
              Hide listing
            </button>
            <button className="s-btn">Save changes</button>
          </div>
        </form>
      )}
    </section>
  );
}

function Verification() {
  const [form, setForm] = useState({ slug: "", check: CHECKS[0][0], passed: "true", note: "" });
  const [msg, setMsg] = useState<{ ok?: string; error?: string }>({});
  const set = (k: keyof typeof form) => (e: { target: { value: string } }) => setForm({ ...form, [k]: e.target.value });
  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setMsg({});
    try {
      await call(`/moderation/resources/${encodeURIComponent(form.slug)}/verification`, {
        method: "POST",
        body: JSON.stringify({ check: form.check, passed: form.passed === "true", note: form.note }),
      }, "moderator");
      setMsg({ ok: "Recorded. It now shows on the listing." });
      setForm({ ...form, note: "" });
    } catch (err) {
      setMsg({ error: (err as Error).message });
    }
  };
  return (
    <form className="s-form s-submit" onSubmit={submit} aria-label="Record a verification check">
      <label>
        Listing slug
        <input value={form.slug} onChange={set("slug")} required />
      </label>
      <label>
        Check
        <select value={form.check} onChange={set("check")}>
          {CHECKS.map(([k, l]) => (
            <option key={k} value={k}>
              {l}
            </option>
          ))}
        </select>
      </label>
      <label>
        Result
        <select value={form.passed} onChange={set("passed")}>
          <option value="true">Passed</option>
          <option value="false">Failed</option>
        </select>
      </label>
      <label className="s-span-2">
        What exactly did you check? <small>shown publicly with the result</small>
        <textarea rows={3} minLength={3} maxLength={500} value={form.note} onChange={set("note")} required />
      </label>
      <Flash msg={msg} />
      <div className="s-form-nav s-span-2">
        <span />
        <button className="s-btn">Record check</button>
      </div>
    </form>
  );
}

function Relations() {
  const [form, setForm] = useState({ from: "", relation: "integrates_with", to: "", evidence: "" });
  const [msg, setMsg] = useState<{ ok?: string; error?: string }>({});
  const set = (k: keyof typeof form) => (e: { target: { value: string } }) => setForm({ ...form, [k]: e.target.value });
  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setMsg({});
    try {
      await call(`/moderation/resources/${encodeURIComponent(form.from)}/relations`, {
        method: "POST",
        body: JSON.stringify({ relation: form.relation, to_slug: form.to, evidence_url: form.evidence || null }),
      }, "moderator");
      setMsg({ ok: `Linked ${form.from} → ${form.to}.` });
    } catch (err) {
      setMsg({ error: (err as Error).message });
    }
  };
  return (
    <form className="s-form s-submit" onSubmit={submit} aria-label="Add a relation">
      <label>
        From (slug)
        <input value={form.from} onChange={set("from")} required />
      </label>
      <label>
        Relation
        <select value={form.relation} onChange={set("relation")}>
          {["integrates_with", "built_on", "runs_model", "uses_model", "fine_tunes", "alternative_to", "fork_of", "supersedes"].map((r) => (
            <option key={r} value={r}>
              {r.replace(/_/g, " ")}
            </option>
          ))}
        </select>
      </label>
      <label>
        To (slug)
        <input value={form.to} onChange={set("to")} required />
      </label>
      <label>
        Evidence <small>a page that states the connection</small>
        <input type="url" value={form.evidence} onChange={set("evidence")} placeholder="https://" />
      </label>
      <Flash msg={msg} />
      <div className="s-form-nav s-span-2">
        <span />
        <button className="s-btn">Add relation</button>
      </div>
    </form>
  );
}

export function ModerationConsole() {
  const [open, setOpen] = useState(false);
  const [error, setError] = useState("");
  const [tab, setTab] = useState<Tab>("Queue");
  const [editSlug, setEditSlug] = useState("");
  useEffect(() => void moveOldSignIns().then(() => setOpen(!!signedIn("moderator"))), []);

  if (!open)
    return (
      <>
        <SignIn onToken={(t) => void signIn("moderator", t).then(() => setOpen(true), (e: Error) => setError(e.message))} />
        {error && <p className="s-error" role="alert">{error}</p>}
      </>
    );

  return (
    <div className="s-mod">
      <div className="s-mod-bar">
        <div className="s-chips" role="tablist" aria-label="Moderation sections">
          {TABS.map((t) => (
            <button key={t} type="button" role="tab" aria-selected={tab === t} className={tab === t ? "is-on" : ""} onClick={() => setTab(t)}>
              {t}
            </button>
          ))}
        </div>
        <button
          type="button"
          className="s-btn s-btn-sm s-btn-ghost"
          onClick={() => void signOut("moderator").then(() => setOpen(false), () => undefined)}
        >
          Sign out
        </button>
      </div>
      <div role="tabpanel" aria-label={tab}>
        {tab === "Queue" && (
          <Queue
           
            onEdit={(slug) => {
              setEditSlug(slug);
              setTab("Edit listing");
            }}
          />
        )}
        {tab === "Edit listing" && <EditListing slug={editSlug} />}
        {tab === "Verification" && <Verification />}
        {tab === "Relations" && <Relations />}
        {tab === "Prompts & events" && <IntelQueue />}
        {tab === "Profiles" && <ProfileQueue />}
      </div>
    </div>
  );
}
