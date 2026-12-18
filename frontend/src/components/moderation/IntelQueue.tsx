"use client";

import { useCallback, useEffect, useState } from "react";
import { call } from "@/lib/moderation";

interface QPrompt {
  slug: string;
  title: string;
  description: string;
  content: string;
  category_name: string;
  author: string;
  status: string;
  reports: number;
  source_url: string | null;
  stated_models: string[];
}
interface QEvent {
  slug: string;
  name: string;
  organizer: string;
  url: string;
  registration_url: string | null;
  format: string;
  city: string | null;
  country: string | null;
  starts_at: string | null;
  ends_at: string | null;
  registration_deadline: string | null;
  submission_deadline: string | null;
  prize: string | null;
  eligibility: string | null;
  details: { submitter_note?: string };
}

const d = (s: string | null) => (s ? new Date(s).toUTCString().slice(0, 16) : "not stated");

/** Pending prompts (and reported ones) and community-submitted events. */
export function IntelQueue({ token }: { token: string }) {
  const [q, setQ] = useState<{ prompts: QPrompt[]; hackathons: QEvent[] } | null>(null);
  const [msg, setMsg] = useState<{ ok?: string; error?: string }>({});
  const load = useCallback(async () => {
    try {
      setQ(await call("/intel/moderation/queue", {}, token));
    } catch (err) {
      setMsg({ error: (err as Error).message });
    }
  }, [token]);
  useEffect(() => {
    void load();
  }, [load]);

  const decide = async (kind: "prompts" | "hackathons", slug: string, decision: string) => {
    setMsg({});
    try {
      await call(`/intel/moderation/${kind}/${slug}`, { method: "POST", body: JSON.stringify({ decision }) }, token);
      setMsg({ ok: `${slug}: ${decision} done.` });
      await load();
    } catch (err) {
      setMsg({ error: (err as Error).message });
    }
  };

  if (!q) return <p className="s-muted">{msg.error || "Loading…"}</p>;
  return (
    <>
      {msg.ok && <p className="s-success">{msg.ok}</p>}
      {msg.error && <p className="s-error">{msg.error}</p>}
      <h2>Prompts ({q.prompts.length})</h2>
      <p className="s-muted">Read the whole prompt. It is shown to the public as text and never run, but it must not be spam, abuse or someone else&apos;s work.</p>
      {q.prompts.length === 0 && <p className="s-empty">Nothing waiting.</p>}
      <ul className="s-mod-list">
        {q.prompts.map((p) => (
          <li key={p.slug} className="s-mod-item">
            <h3>{p.title}</h3>
            <p className="s-muted">
              {p.category_name} · by {p.author} · {p.status}
              {p.reports > 0 && ` · ${p.reports} report(s)`}
              {p.stated_models.length > 0 && ` · written for ${p.stated_models.join(", ")}`}
            </p>
            <p>{p.description}</p>
            <pre className="s-code s-prompt-text">{p.content}</pre>
            {p.source_url && <p className="s-muted">Source: {p.source_url}</p>}
            <div className="s-mod-actions">
              {p.status !== "published" && (
                <button className="s-btn s-btn-sm" onClick={() => decide("prompts", p.slug, "publish")}>
                  Publish
                </button>
              )}
              <button className="s-btn s-btn-sm s-btn-ghost" onClick={() => decide("prompts", p.slug, "reject")}>
                {p.status === "published" ? "Take down" : "Reject"}
              </button>
              {p.reports > 0 && (
                <button className="s-btn s-btn-sm s-btn-ghost" onClick={() => decide("prompts", p.slug, "clear-reports")}>
                  Dismiss reports
                </button>
              )}
            </div>
          </li>
        ))}
      </ul>
      <h2>Events ({q.hackathons.length})</h2>
      <p className="s-muted">Open the official page and check the dates, prize and eligibility before publishing.</p>
      {q.hackathons.length === 0 && <p className="s-empty">Nothing waiting.</p>}
      <ul className="s-mod-list">
        {q.hackathons.map((e) => (
          <li key={e.slug} className="s-mod-item">
            <h3>{e.name}</h3>
            <p className="s-muted">
              {e.organizer} · {e.format} {[e.city, e.country].filter(Boolean).join(", ")}
            </p>
            <p>
              <a href={e.url} target="_blank" rel="noreferrer nofollow" className="s-link">
                {e.url}
              </a>
            </p>
            <p className="s-muted">
              Registration {d(e.registration_deadline)} · starts {d(e.starts_at)} · submissions {d(e.submission_deadline)} · ends {d(e.ends_at)}
              {e.prize && ` · prize: ${e.prize}`}
            </p>
            {e.details?.submitter_note && <p>Note: {e.details.submitter_note}</p>}
            <div className="s-mod-actions">
              <button className="s-btn s-btn-sm" onClick={() => decide("hackathons", e.slug, "publish")}>
                Publish
              </button>
              <button className="s-btn s-btn-sm s-btn-ghost" onClick={() => decide("hackathons", e.slug, "reject")}>
                Reject
              </button>
            </div>
          </li>
        ))}
      </ul>
    </>
  );
}
