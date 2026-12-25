"use client";

import Link from "next/link";
import { FormEvent, useCallback, useEffect, useState } from "react";
import { saveFile } from "@/components/intel/SavedView";
import { EntryRow } from "@/components/profiles/Rows";
import { heading } from "@/lib/catalogue";
import { topicName } from "@/lib/plain";
import { readJson } from "@/lib/clean";
import { API_BASE_URL } from "@/lib/hub";
import { KINDS, type Entry, type Profile } from "@/lib/profiles";

const STORE = "oan.profile.v1";
const TOPICS = ["agents", "models", "mcp-servers", "tools", "skills", "workflows", "coding-agents", "frameworks", "rag", "local-inference", "voice", "datasets"];

export function profileKey(): string | null {
  try {
    return localStorage.getItem(STORE);
  } catch {
    return null;
  }
}

/** Calls the profile endpoints with this browser's key and turns a refusal into words. */
export async function profileCall<T>(path: string, method = "GET", body?: unknown, key = profileKey(), extra: Record<string, string> = {}): Promise<T> {
  let r: Response;
  try {
    r = await fetch(`${API_BASE_URL}/profiles${path}`, {
      method,
      headers: { ...(body ? { "Content-Type": "application/json" } : {}), ...(key ? { "X-Profile-Key": key } : {}), ...extra },
      body: body ? JSON.stringify(body) : undefined,
    });
  } catch {
    throw new Error("Could not reach OpenAgentNet. Try again in a moment.");
  }
  if (r.status === 204) return undefined as T;
  if (r.ok) return readJson<T>(r);
  if (r.status === 429) throw new Error("Too many changes in a short time. Try again in an hour.");
  const d = (await r.json().catch(() => ({}))).detail as string | { loc: string[]; msg: string }[] | undefined;
  const words = typeof d === "string" ? d : d?.[0] ? `${heading(String(d[0].loc.filter((x) => typeof x === "string" && x !== "body").pop() || ""))}: ${d[0].msg.replace(/^Value error, /, "")}` : `Error ${r.status}`;
  throw Object.assign(new Error(words), { status: r.status });
}

const text = (f: FormData, k: string) => String(f.get(k) || "").trim();
const list = (s: string, by: RegExp) => s.split(by).map((x) => x.trim()).filter(Boolean);

function Fields({ p }: { p?: Profile }) {
  return (
    <>
      <label>
        Name
        <input name="name" required minLength={2} maxLength={60} defaultValue={p?.name} autoComplete="name" />
      </label>
      <label>
        About you <small>Optional, up to 300 characters</small>
        <textarea name="bio" maxLength={300} rows={3} defaultValue={p?.bio} />
      </label>
      <label>
        Links <small>Optional, one https:// address per line, up to four</small>
        <textarea name="links" rows={2} defaultValue={p?.links.join("\n")} placeholder="https://github.com/you" />
      </label>
      <fieldset>
        <legend>What you work on</legend>
        <div className="s-checks">
          {TOPICS.map((c) => (
            <label key={c}>
              <input type="checkbox" name="interests" value={c} defaultChecked={p?.interests.includes(c)} />
              {topicName(c)}
            </label>
          ))}
        </div>
      </fieldset>
    </>
  );
}
const read = (f: FormData, old?: Profile) => ({
  name: text(f, "name"),
  bio: text(f, "bio"),
  links: list(text(f, "links"), /\s+/),
  interests: [...f.getAll("interests").map(String), ...(old?.interests || []).filter((x) => !TOPICS.includes(x))],
});

function EntryForm({ e, done, cancel }: { e?: Entry; done: () => void; cancel?: () => void }) {
  const [msg, setMsg] = useState("");
  const [busy, setBusy] = useState(false);
  async function send(ev: FormEvent<HTMLFormElement>) {
    ev.preventDefault();
    const form = ev.currentTarget;
    const f = new FormData(form);
    setBusy(true);
    setMsg("");
    try {
      const body = {
        kind: text(f, "kind"), name: text(f, "name"), summary: text(f, "summary"), url: text(f, "url"),
        repo: text(f, "repo") || null, tags: list(text(f, "tags"), /,/),
      };
      await profileCall(e ? `/me/entries/${e.id}` : "/me/entries", e ? "PUT" : "POST", body);
      if (!e) form.reset();
      done();
    } catch (err) {
      setMsg((err as Error).message);
    }
    setBusy(false);
  }
  return (
    <form className="s-form s-pform" onSubmit={send}>
      <div className="s-pform-row">
        <label>
          What it is
          <select name="kind" defaultValue={e?.kind || "agents"}>
            {Object.entries(KINDS).map(([k, v]) => (
              <option key={k} value={k}>
                {v}
              </option>
            ))}
          </select>
        </label>
        <label>
          Name
          <input name="name" required minLength={2} maxLength={60} defaultValue={e?.name} />
        </label>
      </div>
      <label>
        What it does <small>10 to 300 characters</small>
        <textarea name="summary" required minLength={10} maxLength={300} rows={2} defaultValue={e?.summary} />
      </label>
      <div className="s-pform-row">
        <label>
          Where people can use it
          <input name="url" type="url" required maxLength={300} pattern="https://.+" placeholder="https://" defaultValue={e?.url || ""} />
        </label>
        <label>
          <span>
            Source code <small>Optional</small>
          </span>
          <input name="repo" type="url" maxLength={300} pattern="https://.+" placeholder="https://" defaultValue={e?.repo || ""} />
        </label>
      </div>
      <label>
        Tags <small>Optional, separated by commas, up to eight</small>
        <input name="tags" maxLength={270} defaultValue={e?.tags.join(", ")} />
      </label>
      <div className="s-toolbar">
        <button className="s-btn s-btn-sm" disabled={busy}>
          {busy ? "Saving…" : e ? "Save changes" : "Publish"}
        </button>
        {cancel && (
          <button type="button" className="s-btn s-btn-sm s-btn-ghost" onClick={cancel}>
            Cancel
          </button>
        )}
      </div>
      {msg && (
        <p className="s-error" role="alert">
          {msg}
        </p>
      )}
    </form>
  );
}

/** Create a profile, or manage the one whose key this browser holds. */
export function MyProfile() {
  const [state, setState] = useState<"loading" | "none" | "ready" | "failed">("loading");
  const [me, setMe] = useState<Profile | null>(null);
  const [key, setKey] = useState<string | null>(null);
  const [kept, setKept] = useState(true);
  const [msg, setMsg] = useState<{ ok?: string; error?: string }>({});
  const [editing, setEditing] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const open = useCallback(async (k: string | null) => {
    if (!k) return setState("none");
    try {
      setMe(await profileCall<Profile>("/me", "GET", undefined, k));
      setKey(k);
      localStorage.setItem(STORE, k);
      setState("ready");
    } catch (err) {
      const lost = (err as { status?: number }).status === 401;
      if (lost && profileKey() === k) localStorage.removeItem(STORE);
      setMsg({ error: lost ? "That key does not open a profile." : (err as Error).message });
      setState(lost ? "none" : "failed");
    }
  }, []);
  useEffect(() => void open(profileKey()), [open]);

  async function act(fn: () => Promise<void>, ok?: string) {
    setBusy(true);
    setMsg({});
    try {
      await fn();
      if (ok) setMsg({ ok });
    } catch (err) {
      setMsg({ error: (err as Error).message });
    }
    setBusy(false);
  }
  const reload = () => void open(key);
  const keep = (p: Profile, k: string) => {
    saveFile(`openagentnet-profile-${p.handle}.json`, { handle: p.handle, key: k });
    setKept(true);
  };
  const note = (
    <>
      {msg.ok && <p className="s-note" role="status">{msg.ok}</p>}
      {msg.error && <p className="s-error" role="alert">{msg.error}</p>}
    </>
  );

  if (state === "loading") return <p className="s-muted">Loading…</p>;
  if (state === "failed")
    return (
      <>
        {note}
        <button type="button" className="s-btn s-btn-sm" onClick={() => void open(profileKey())}>
          Try again
        </button>
      </>
    );
  if (state === "none" || !me || !key)
    return (
      <>
        {note}
        <section className="s-res-section">
          <h2>Create a profile</h2>
          <form
            className="s-form s-pform"
            onSubmit={(e) => {
              e.preventDefault();
              const f = new FormData(e.currentTarget);
              void act(async () => {
                const r = await profileCall<{ profile: Profile; key: string }>("", "POST", { handle: text(f, "handle"), ...read(f) }, null);
                localStorage.setItem(STORE, r.key);
                setKey(r.key);
                setMe(r.profile);
                setKept(false);
                setState("ready");
              });
            }}
          >
            <label>
              Profile address <small>3 to 30 letters, numbers and hyphens. It cannot be changed later</small>
              <input name="handle" required minLength={3} maxLength={30} pattern="[A-Za-z0-9]+(-[A-Za-z0-9]+)*" autoComplete="username" autoCapitalize="none" spellCheck={false} />
            </label>
            <Fields />
            <div className="s-toolbar">
              <button className="s-btn s-btn-sm" disabled={busy}>
                {busy ? "Creating…" : "Create profile"}
              </button>
            </div>
          </form>
        </section>
        <section className="s-res-section">
          <h2>Already have one?</h2>
          <form
            className="s-form s-pform"
            onSubmit={(e) => {
              e.preventDefault();
              const raw = text(new FormData(e.currentTarget), "key");
              void act(() => open(raw.match(/oanp_[\w-]+/)?.[0] || raw.slice(0, 200)));
            }}
          >
            <label>
              Profile key <small>Paste the key, or everything in the file you downloaded</small>
              <input name="key" type="password" required autoComplete="off" />
            </label>
            <div className="s-toolbar">
              <button className="s-btn s-btn-sm s-btn-ghost" disabled={busy}>
                Open my profile
              </button>
            </div>
          </form>
        </section>
      </>
    );

  return (
    <>
      {me.hidden && <p className="s-warn">A moderator has hidden this profile. Other people cannot see it.</p>}
      {!kept && (
        <div className="s-warning">
          <h3>Keep your profile key</h3>
          <p>There is no email or password. This key is the only way back into your profile from another browser, and it cannot be recovered.</p>
          <button type="button" className="s-btn s-btn-sm" onClick={() => keep(me, key)}>
            Download the key
          </button>
        </div>
      )}
      {note}
      <p className="s-toolbar">
        <Link href={`/u/${me.handle}`} className="s-btn s-btn-sm">
          See your page as others do
        </Link>
      </p>
      <section className="s-res-section">
        <h2>Publish something</h2>
        <p className="s-prose">
          It appears on your page at once, and in the feed of everyone who follows you. To let other agents send yours tasks,{" "}
          <Link href="/share" className="s-link">
            register it on the agent network
          </Link>
          . It then shows here by itself.
        </p>
        <EntryForm
          done={() => {
            setMsg({ ok: "Published. It is on your page now." });
            reload();
          }}
        />
      </section>
      <section className="s-res-section">
        <h2>
          What you published <span className="s-muted">{me.items.length}</span>
        </h2>
        {me.items.length === 0 && <p className="s-empty">Nothing yet.</p>}
        {me.items.map((e) =>
          editing === e.id ? (
            <EntryForm
              key={e.id}
              e={e}
              cancel={() => setEditing(null)}
              done={() => {
                setEditing(null);
                setMsg({ ok: "Changes saved." });
                reload();
              }}
            />
          ) : (
            <div key={e.id} className="s-mine">
              <ul className="s-feed">
                <EntryRow e={e} by={false} />
              </ul>
              <div className="s-toolbar">
                {!e.agent_id && (
                  <button type="button" className="s-linkbtn" onClick={() => setEditing(e.id)}>
                    Edit
                  </button>
                )}
                <button
                  type="button"
                  className="s-linkbtn"
                  onClick={() => {
                    if (confirm(`Remove ${e.name} from your page?`))
                      void act(async () => {
                        await profileCall(`/me/entries/${e.id}`, "DELETE");
                        await open(key);
                      }, "Removed.");
                  }}
                >
                  Remove
                </button>
              </div>
            </div>
          ),
        )}
      </section>
      <section className="s-res-section">
        <h2>Your details</h2>
        <form
          key={JSON.stringify([me.name, me.bio, me.links, me.interests])}
          className="s-form s-pform"
          onSubmit={(e) => {
            e.preventDefault();
            const f = new FormData(e.currentTarget);
            void act(async () => setMe(await profileCall<Profile>("/me", "PUT", read(f, me))), "Details saved.");
          }}
        >
          <Fields p={me} />
          <div className="s-toolbar">
            <button className="s-btn s-btn-sm" disabled={busy}>
              Save details
            </button>
          </div>
        </form>
      </section>
      <section className="s-res-section">
        <h2>Key and account</h2>
        <p className="s-prose">Anyone with your key can change your profile. Make a new one if somebody else may have seen it.</p>
        <div className="s-toolbar">
          <button type="button" className="s-btn s-btn-sm s-btn-ghost" onClick={() => keep(me, key)}>
            Download the key
          </button>
          <button
            type="button"
            className="s-btn s-btn-sm s-btn-ghost"
            onClick={() => {
              if (confirm("Make a new key? The old one stops working at once, on every browser."))
                void act(async () => {
                  const r = await profileCall<{ key: string }>("/me/key", "POST");
                  localStorage.setItem(STORE, r.key);
                  setKey(r.key);
                  setKept(false);
                });
            }}
          >
            Make a new key
          </button>
          <button
            type="button"
            className="s-btn s-btn-sm s-btn-ghost"
            onClick={() => {
              if (!confirm("Sign out of this browser? You need your key to come back.")) return;
              localStorage.removeItem(STORE);
              setMe(null);
              setKey(null);
              setMsg({ ok: "Signed out of this browser." });
              setState("none");
            }}
          >
            Sign out
          </button>
          <button
            type="button"
            className="s-btn s-btn-sm s-btn-ghost"
            onClick={() => {
              if (confirm("Delete your profile and everything you published on it? This cannot be undone."))
                void act(async () => {
                  await profileCall("/me", "DELETE");
                  localStorage.removeItem(STORE);
                  setMe(null);
                  setKey(null);
                  setState("none");
                }, "Profile deleted.");
            }}
          >
            Delete profile
          </button>
        </div>
      </section>
    </>
  );
}
