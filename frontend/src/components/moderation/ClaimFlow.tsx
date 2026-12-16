"use client";

import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { FormEvent, useEffect, useState } from "react";
import { call, parseAttributes, PUB_TOKEN, readToken, saveToken } from "@/lib/moderation";

interface Started {
  claim_id: string;
  code: string;
  put_code_in_one_of: string[];
}

function tokenSlug(token: string | null): string | null {
  if (!token) return null;
  try {
    return JSON.parse(atob(token.split(".")[1].replace(/-/g, "+").replace(/_/g, "/"))).resource_slug ?? null;
  } catch {
    return null;
  }
}

function PublisherEditor({ slug, token, onSignOut }: { slug: string; token: string; onSignOut: () => void }) {
  const [form, setForm] = useState<Record<string, string> | null>(null);
  const [original, setOriginal] = useState<Record<string, unknown>>({});
  const [msg, setMsg] = useState<{ ok?: string; error?: string }>({});
  const set = (k: string) => (e: { target: { value: string } }) => setForm({ ...form!, [k]: e.target.value });

  useEffect(() => {
    call<Record<string, unknown>>(`/resources/${encodeURIComponent(slug)}`)
      .then((r) => {
        setOriginal((r.attributes as Record<string, unknown>) || {});
        setForm({
          summary: String(r.summary ?? ""),
          description: String(r.description ?? ""),
          docs_url: String(r.docs_url ?? ""),
          install: String(r.install ?? ""),
          tags: ((r.tags as string[]) || []).join(", "),
          attributes: Object.entries((r.attributes as Record<string, unknown>) || {})
            .map(([k, v]) => `${k}=${Array.isArray(v) ? v.join(", ") : v}`)
            .join("\n"),
        });
      })
      .catch((err) => setMsg({ error: (err as Error).message }));
  }, [slug]);

  const save = async (e: FormEvent) => {
    e.preventDefault();
    if (!form) return;
    setMsg({});
    try {
      await call(`/publisher/resources/${encodeURIComponent(slug)}`, {
        method: "PATCH",
        body: JSON.stringify({
          summary: form.summary,
          description: form.description || null,
          docs_url: form.docs_url || null,
          install: form.install || null,
          tags: form.tags.split(",").map((t) => t.trim()).filter(Boolean),
          attributes: parseAttributes(form.attributes, original),
        }),
      }, token);
      setMsg({ ok: "Saved. The listing now shows this as official information." });
    } catch (err) {
      setMsg({ error: (err as Error).message });
    }
  };

  return (
    <div>
      <p className="s-count">
        Signed in as the publisher of <Link href={`/r/${slug}`}>{slug}</Link> ·{" "}
        <button type="button" className="s-linkbtn" onClick={onSignOut}>
          sign out
        </button>
      </p>
      {msg.error && <p className="s-error" role="alert">{msg.error}</p>}
      {form && (
        <form className="s-form s-submit" onSubmit={save}>
          <label className="s-span-2">
            One-line description
            <input maxLength={500} value={form.summary} onChange={set("summary")} required />
          </label>
          <label className="s-span-2">
            Description
            <textarea rows={6} value={form.description} onChange={set("description")} />
          </label>
          <label>
            Documentation URL
            <input type="url" value={form.docs_url} onChange={set("docs_url")} />
          </label>
          <label>
            Install command
            <input value={form.install} onChange={set("install")} placeholder="pip install …" />
          </label>
          <label className="s-span-2">
            Tags <small>comma separated</small>
            <input value={form.tags} onChange={set("tags")} />
          </label>
          <label className="s-span-2">
            Details <small>one key=value per line, checked against the category&apos;s filters</small>
            <textarea rows={6} value={form.attributes} onChange={set("attributes")} />
          </label>
          {msg.ok && <p className="s-note s-span-2" role="status">{msg.ok}</p>}
          <div className="s-form-nav s-span-2">
            <span />
            <button className="s-btn">Save</button>
          </div>
        </form>
      )}
    </div>
  );
}

export function ClaimFlow() {
  const params = useSearchParams();
  const [slug, setSlug] = useState(params.get("slug") || "");
  const [contact, setContact] = useState("");
  const [started, setStarted] = useState<Started | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [token, setToken] = useState<string | null>(null);
  useEffect(() => setToken(readToken(PUB_TOKEN)), []);

  const signedSlug = tokenSlug(token);
  if (token && signedSlug)
    return (
      <PublisherEditor
        slug={signedSlug}
        token={token}
        onSignOut={() => {
          saveToken(PUB_TOKEN, null);
          setToken(null);
        }}
      />
    );

  const start = async (e: FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError("");
    try {
      setStarted(await call<Started>("/claims", { method: "POST", body: JSON.stringify({ resource_slug: slug.trim(), contact: contact || null }) }));
    } catch (err) {
      setError((err as Error).message);
    }
    setBusy(false);
  };

  const verify = async () => {
    if (!started) return;
    setBusy(true);
    setError("");
    try {
      const r = await call<{ publisher_token: string }>(`/claims/${started.claim_id}/verify`, {
        method: "POST",
        body: JSON.stringify({ code: started.code }),
      });
      saveToken(PUB_TOKEN, r.publisher_token);
      setToken(r.publisher_token);
    } catch (err) {
      setError((err as Error).message);
    }
    setBusy(false);
  };

  if (started)
    return (
      <div className="s-claim">
        <ol className="s-claim-steps">
          <li>
            Create a file containing exactly this code:
            <pre className="s-code">{started.code}</pre>
            <small className="s-muted">Shown only once. Keep this tab open until you have verified.</small>
          </li>
          <li>
            Publish it at one of these addresses:
            <ul>
              {started.put_code_in_one_of.map((u) => (
                <li key={u}>
                  <code>{u}</code>
                </li>
              ))}
            </ul>
            <small className="s-muted">For a GitHub repository, commit <code>.well-known/openagentnet.txt</code> to the default branch.</small>
          </li>
          <li>
            <button className="s-btn" onClick={verify} disabled={busy}>
              {busy ? "Checking…" : "Verify"}
            </button>
          </li>
        </ol>
        {error && <p className="s-error" role="alert">{error}</p>}
      </div>
    );

  return (
    <form className="s-form s-submit" onSubmit={start}>
      <label>
        Listing slug <small>the last part of its address, e.g. /r/<b>ollama</b></small>
        <input value={slug} onChange={(e) => setSlug(e.target.value)} required />
      </label>
      <label>
        Contact <small>optional, for moderators only</small>
        <input value={contact} onChange={(e) => setContact(e.target.value)} maxLength={200} />
      </label>
      {error && <p className="s-error s-span-2" role="alert">{error}</p>}
      <div className="s-form-nav s-span-2">
        <span />
        <button className="s-btn" disabled={busy}>
          Get a code
        </button>
      </div>
    </form>
  );
}
