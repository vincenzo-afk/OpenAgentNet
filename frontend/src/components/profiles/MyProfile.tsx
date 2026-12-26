"use client";

import Link from "next/link";
import { FormEvent, ReactNode, useCallback, useEffect, useState } from "react";
import { EntryRow } from "@/components/profiles/Rows";
import { topicName } from "@/lib/plain";
import { ask } from "@/lib/ask";
import { PersonOnly } from "@/components/site/Person";
import { guess, KINDS, type Entry, type Profile } from "@/lib/profiles";

const TOPICS = ["agents", "models", "mcp-servers", "tools", "skills", "workflows", "coding-agents", "frameworks", "rag", "local-inference", "voice", "datasets"];

/** Calls the profile endpoints as whoever is signed in. */
export const profileCall = <T,>(path: string, method = "GET", body?: unknown): Promise<T> => ask<T>("profile", `/profiles${path}`, method, body);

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

/** Runs one change at a time and says how it went. */
function useAct() {
  const [msg, setMsg] = useState<{ ok?: string; error?: string }>({});
  const [busy, setBusy] = useState(false);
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
  const note = msg.error ? <p className="s-error" role="alert">{msg.error}</p> : msg.ok ? <p className="s-note" role="status">{msg.ok}</p> : null;
  return { act, busy, note, say: (ok: string) => setMsg({ ok }) };
}

/** Says where something is published already. The thing itself is never uploaded here. */
export function EntryForm({ e, done, cancel }: { e?: Entry; done: () => void; cancel?: () => void }) {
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
  /** Fill in what the link itself gives away, without touching what was typed. */
  function fromLink(form: HTMLFormElement, link: string) {
    const g = guess(link);
    if (!g) return;
    const name = form.elements.namedItem("name") as HTMLInputElement;
    if (!name.value) name.value = g.name;
    if (g.kind && !e) (form.elements.namedItem("kind") as HTMLSelectElement).value = g.kind;
  }
  return (
    <form className="s-form s-pform" onSubmit={send}>
      <label>
        Link <small>Where it is published: GitHub, Hugging Face, npm, a store, your own site</small>
        <input
          name="url" type="url" required maxLength={300} pattern="https://.+" placeholder="https://" defaultValue={e?.url || e?.repo || ""}
          onBlur={(ev) => fromLink(ev.currentTarget.form!, ev.currentTarget.value.trim())}
        />
      </label>
      <div className="s-pform-row">
        <label>
          What it is
          <select name="kind" defaultValue={e?.kind || "projects"}>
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
        In short <small>10 to 300 characters</small>
        <textarea name="summary" required minLength={10} maxLength={300} rows={2} defaultValue={e?.summary} />
      </label>
      <label>
        Source code <small>Optional, if it lives somewhere else</small>
        <input name="repo" type="url" maxLength={300} pattern="https://.+" placeholder="https://" defaultValue={(e?.url && e.repo) || ""} />
      </label>
      <label>
        Tags <small>Optional, separated by commas, up to eight</small>
        <input name="tags" maxLength={270} defaultValue={e?.tags.join(", ")} />
      </label>
      <div className="s-toolbar">
        <button className="s-btn s-btn-sm" disabled={busy}>
          {busy ? "Saving…" : e ? "Save changes" : "Add link"}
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

/** The first form for somebody who signed in and has no page yet. */
export function CreateProfile({ done }: { done: (p: Profile) => void }) {
  const { act, busy, note } = useAct();
  return (
    <section className="s-res-section">
      <h2>Create your page</h2>
      <p className="s-prose">Others see only what you write here. Your email address and sign-in stay with Clerk and are never shown.</p>
      <form
        className="s-form s-pform"
        onSubmit={(e) => {
          e.preventDefault();
          const f = new FormData(e.currentTarget);
          void act(async () => done(await profileCall<Profile>("", "POST", { handle: text(f, "handle"), ...read(f) })));
        }}
      >
        <label>
          Profile address <small>3 to 30 letters, numbers and hyphens. It cannot be changed later</small>
          <input name="handle" required minLength={3} maxLength={30} pattern="[A-Za-z0-9]+(-[A-Za-z0-9]+)*" autoComplete="username" autoCapitalize="none" spellCheck={false} />
        </label>
        <Fields />
        <div className="s-toolbar">
          <button className="s-btn s-btn-sm" disabled={busy}>
            {busy ? "Creating…" : "Create page"}
          </button>
        </div>
      </form>
      {note}
    </section>
  );
}

/** The profile of whoever is signed in: `null` when they have none yet. */
export function useMyProfile() {
  const [me, setMe] = useState<Profile | null | undefined>(undefined);
  const [error, setError] = useState("");
  const load = useCallback(async () => {
    setError("");
    try {
      setMe(await profileCall<Profile>("/me"));
    } catch (e) {
      if ((e as { status?: number }).status === 404) setMe(null);
      else setError((e as Error).message);
    }
  }, []);
  useEffect(() => void load(), [load]);
  return { me, setMe, error, load };
}

export function Failed({ error, again }: { error: string; again: () => void }) {
  return (
    <>
      <p className="s-error" role="alert">{error}</p>
      <button type="button" className="s-btn s-btn-sm" onClick={again}>
        Try again
      </button>
    </>
  );
}

/** For pages that need a profile, not only a sign-in: asks for each when it is missing. */
export function MemberOnly({ why, children }: { why?: string; children: ReactNode }) {
  return (
    <PersonOnly why={why}>
      <WithProfile>{children}</WithProfile>
    </PersonOnly>
  );
}
function WithProfile({ children }: { children: ReactNode }) {
  const { me, setMe, error, load } = useMyProfile();
  if (error) return <Failed error={error} again={() => void load()} />;
  if (me === undefined) return <p className="s-muted">Loading…</p>;
  return me ? <>{children}</> : <CreateProfile done={(p) => {
    setMe(p);
    window.dispatchEvent(new Event("oan-session")); // pages that wait for a profile look again
  }} />;
}

export const MyProfile = () => (
  <PersonOnly why="Sign in to make a page of your own.">
    <Mine />
  </PersonOnly>
);

function Mine() {
  const { me, setMe, error, load } = useMyProfile();
  const { act, busy, note, say } = useAct();
  const [editing, setEditing] = useState<string | null>(null);
  // The form is not there yet when the browser follows the link to it.
  const ready = !!me;
  useEffect(() => {
    if (ready && window.location.hash === "#publish") document.getElementById("publish")?.scrollIntoView();
  }, [ready]);

  if (error) return <Failed error={error} again={() => void load()} />;
  if (me === undefined) return <p className="s-muted">Loading…</p>;
  if (me === null)
    return (
      <>
        {note}
        <CreateProfile done={setMe} />
      </>
    );
  return (
    <>
      {me.hidden && <p className="s-warn">A moderator has hidden this profile. Other people cannot see it.</p>}
      {note}
      <p className="s-toolbar">
        <Link href={`/u/${me.handle}`} className="s-btn s-btn-sm">
          See your page as others do
        </Link>
        <Link href="/account" className="s-btn s-btn-sm s-btn-ghost">
          Sign-in and AI keys
        </Link>
      </p>
      <section className="s-res-section" id="publish">
        <h2>Add a link</h2>
        <p className="s-prose">
          Publish your work where it belongs, then say here where that is. It appears on your page, in search and for everyone who follows
          you. Your AI can do this too: <Link href="/connect" className="s-link">connect it</Link>.
        </p>
        <EntryForm
          done={() => {
            say("Added. It is on your page now.");
            void load();
          }}
        />
      </section>
      <section className="s-res-section">
        <h2>
          What you added <span className="s-muted">{me.items.length}</span>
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
                say("Changes saved.");
                void load();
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
                        await load();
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
        <h2>Delete</h2>
        <p className="s-prose">This removes your page and every link on it. What the links point to is not touched, and you stay signed in.</p>
        <div className="s-toolbar">
          <button
            type="button"
            className="s-btn s-btn-sm s-btn-ghost"
            disabled={busy}
            onClick={() => {
              if (confirm("Delete your page and every link on it? This cannot be undone."))
                void act(async () => {
                  await profileCall("/me", "DELETE");
                  setMe(null);
                }, "Page deleted.");
            }}
          >
            Delete page
          </button>
        </div>
      </section>
    </>
  );
}
