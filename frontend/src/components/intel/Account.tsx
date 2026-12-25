"use client";

/**
 * Optional email account. Signing in emails a link; opening it puts the sign-in
 * in a cookie that scripts cannot read. Follows can be copied between this
 * browser and the account in either direction.
 */
import Link from "next/link";
import { FormEvent, useCallback, useEffect, useState } from "react";
import { API_BASE_URL } from "@/lib/hub";
import { authed, moveOldSignIns, signedIn, signIn, signOut } from "@/lib/session";
import { PushToggle } from "@/components/intel/PushToggle";
import { useTracking, type FollowKind } from "@/components/intel/Tracking";

type Follows = Partial<Record<FollowKind, string[]>>;
interface Acct {
  email: string;
  follows: Follows;
  frequency: "daily" | "weekly" | "off";
  notify: string[];
  notify_options: Record<string, string>;
  confirmed_at: string | null;
  last_sent_at: string | null;
  email_enabled: boolean;
  push_key?: string | null;
}
interface Digest {
  deadlines: { slug: string; name: string; kind: string; at: string }[];
  activity: { slug: string; name: string; status: string }[];
  trends: { slug: string; name: string; delta: number | null }[];
  releases: { resource: string; name: string; tag: string }[];
  resources: { slug: string; name: string }[];
  papers: { slug: string; title: string }[];
  hackathons: { slug: string; name: string }[];
}

function merge(a: Follows, b: Follows): Follows {
  const out: Follows = { ...a };
  for (const [k, v] of Object.entries(b) as [FollowKind, string[]][])
    out[k] = Array.from(new Set([...(out[k] || []), ...(v || [])]));
  return out;
}

export function AccountView() {
  const [open, setOpen] = useState(false);
  const [ways, setWays] = useState<{ email: boolean; direct: boolean } | null>(null);
  const [acct, setAcct] = useState<Acct | null>(null);
  const [msg, setMsg] = useState("");
  const [email, setEmail] = useState("");
  const [busy, setBusy] = useState(false);
  const [digest, setDigest] = useState<Digest | null>(null);
  const [t, update] = useTracking();

  const call = useCallback((path: string, init: RequestInit = {}) => authed("account", `/intel${path}`, init), []);

  useEffect(() => {
    const read = async () => {
      const m = window.location.hash.match(/token=([A-Za-z0-9_-]+)/);
      if (m) {
        history.replaceState(null, "", window.location.pathname);
        await signIn("account", m[1]).catch((e: Error) => setMsg(e.message));
        setAcct(null);
        setOpen(false);
      }
      await moveOldSignIns();
      setOpen(!!signedIn("account"));
    };
    void read();
    fetch(`${API_BASE_URL}/intel/account-options`)
      .then((r) => (r.ok ? r.json() : null))
      .then(setWays, () => undefined);
    window.addEventListener("hashchange", read);
    return () => window.removeEventListener("hashchange", read);
  }, []);

  useEffect(() => {
    if (!open) return;
    call("/account")
      .then(async (r) => {
        if (r.status === 401) {
          await signOut("account").catch(() => undefined);
          setOpen(false);
          setMsg("That sign-in link is no longer valid. Ask for a new one below.");
          return;
        }
        if (r.ok) setAcct(await r.json());
        else setMsg("Could not load your account. Try again later.");
      })
      .catch(() => setMsg("Could not reach OpenAgentNet."));
  }, [open, call]);

  async function askForLink(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setMsg("");
    try {
      const r = await fetch(`${API_BASE_URL}/intel/submit/account-link`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ email, follows: t.follows }),
      });
      const body = await r.json().catch(() => ({}));
      if (r.ok && body.token) {
        // No mail server, and this is the visitor's own computer: the link is used right away.
        await signIn("account", body.token);
        setOpen(true);
        setMsg("You are signed in. This copy has no mail server, so it opened your link itself instead of emailing it.");
      } else if (r.ok) setMsg("Check your inbox for a sign-in link. It may take a minute.");
      else if (r.status === 503) setMsg("Email sign-in is not set up on this server yet.");
      else if (r.status === 429) setMsg("Too many requests. Try again in an hour.");
      else setMsg(typeof body.detail === "string" ? body.detail : "That did not work. Check the address.");
    } catch {
      setMsg("Could not reach OpenAgentNet.");
    }
    setBusy(false);
  }

  async function save(patch: Partial<Pick<Acct, "follows" | "frequency" | "notify">>, done: string) {
    const r = await call("/account", { method: "PUT", body: JSON.stringify(patch) });
    if (r.ok) {
      setAcct(await r.json());
      setMsg(done);
    } else setMsg("Could not save. Try again.");
  }

  if (!acct && ways && !ways.email && !ways.direct)
    return (
      <div className="s-acct">
        <p className="s-note">
          Email is not set up on this server, so it cannot send you a sign-in link. Following and saving work without it, and{" "}
          <Link className="s-link" href="/profile">a profile</Link> needs no email at all.
        </p>
        {msg && <p className="s-note" role="status">{msg}</p>}
      </div>
    );
  if (!open || !acct)
    return (
      <div className="s-acct">
        <form className="s-form" onSubmit={askForLink}>
          <label className="s-ifield">
            <span>Email</span>
            <input type="email" required value={email} onChange={(e) => setEmail(e.target.value)} autoComplete="email" />
          </label>
          <button className="s-btn" disabled={busy}>
            {busy ? "One moment…" : ways?.direct ? "Sign in" : "Email me a sign-in link"}
          </button>
        </form>
        <p className="s-note">
          No password. A new account starts with what this browser follows. The address is used only for the sign-in
          link and the digest you choose; you can delete the account at any time.
        </p>
        {msg && <p className="s-note" role="status">{msg}</p>}
      </div>
    );

  const local = t.follows;
  const count = (f: Follows) => Object.values(f).reduce((n, v) => n + (v?.length || 0), 0);
  return (
    <div className="s-acct">
      <p>
        Signed in as <strong>{acct.email}</strong>.{" "}
        {acct.last_sent_at ? `Last email ${acct.last_sent_at.slice(0, 10)}.` : "No digest sent yet."}
      </p>
      {!acct.email_enabled && (
        <p className="s-note">
          Email is not set up on this server{acct.push_key ? "; digests arrive as browser notifications only." : ", so no digests go out yet."}
        </p>
      )}
      <label className="s-ifield">
        <span>Digest email</span>
        <select value={acct.frequency} onChange={(e) => save({ frequency: e.target.value as Acct["frequency"] }, "Saved.")}>
          <option value="daily">Daily</option>
          <option value="weekly">Weekly</option>
          <option value="off">Off</option>
        </select>
      </label>
      <PushToggle publicKey={acct.push_key || null} />
      <fieldset className="s-acct-notify">
        <legend>What the email includes</legend>
        {Object.entries(acct.notify_options || {}).map(([key, text]) => (
          <label key={key}>
            <input
              type="checkbox"
              checked={acct.notify.includes(key)}
              onChange={(e) =>
                save(
                  {
                    notify: e.target.checked
                      ? [...acct.notify, key]
                      : acct.notify.filter((k) => k !== key),
                  },
                  "Saved.",
                )
              }
            />{" "}
            {text}
          </label>
        ))}
      </fieldset>
      <p>
        The account follows {count(acct.follows)} item(s); this browser follows {count(local)}.
      </p>
      <div className="s-acct-row">
        <button type="button" className="s-btn s-btn-sm" onClick={() => save({ follows: merge(acct.follows, local) }, "Copied this browser's follows to your account.")}>
          Add this browser&apos;s follows to the account
        </button>
        <button
          type="button"
          className="s-btn s-btn-sm s-btn-ghost"
          onClick={() => {
            update((x) => ({ ...x, follows: { ...x.follows, ...merge(x.follows, acct.follows) } as typeof x.follows }));
            setMsg("Copied your account's follows to this browser.");
          }}
        >
          Add the account&apos;s follows to this browser
        </button>
        <button type="button" className="s-btn s-btn-sm s-btn-ghost" onClick={() => save({ follows: local }, "The account now follows exactly what this browser follows.")}>
          Replace account follows with this browser&apos;s
        </button>
      </div>
      <div>
        <button
          type="button"
          className="s-linkbtn"
          onClick={async () => {
            const r = await call("/account/digest?days=7");
            if (r.ok) setDigest(await r.json());
          }}
        >
          Preview what changed in the last 7 days
        </button>
        {digest && (
          <ul className="s-acct-list">
            {(digest.deadlines || []).map((d) => (
              <li key={`d${d.slug}${d.kind}`}>
                Deadline: <a className="s-link" href={`/hackathons/${d.slug}`}>{d.name}</a> {d.kind} closes {d.at.slice(0, 10)}
              </li>
            ))}
            {(digest.activity || []).map((a) => (
              <li key={`a${a.slug}`}>
                <a className="s-link" href={`/r/${a.slug}`}>{a.name}</a> is now marked {a.status}
              </li>
            ))}
            {(digest.trends || []).map((x) => (
              <li key={`t${x.slug}`}>
                Rising: <a className="s-link" href={`/r/${x.slug}`}>{x.name}</a>
              </li>
            ))}
            {digest.releases.map((r) => (
              <li key={`r${r.resource}${r.tag}`}>
                <a className="s-link" href={`/r/${r.resource}`}>{r.name}</a> {r.tag}
              </li>
            ))}
            {digest.resources.map((r) => (
              <li key={`n${r.slug}`}>New: <a className="s-link" href={`/r/${r.slug}`}>{r.name}</a></li>
            ))}
            {digest.papers.map((p) => (
              <li key={`p${p.slug}`}>Paper: <a className="s-link" href={`/research/${p.slug}`}>{p.title}</a></li>
            ))}
            {digest.hackathons.map((h) => (
              <li key={`h${h.slug}`}>Hackathon: <a className="s-link" href={`/hackathons/${h.slug}`}>{h.name}</a></li>
            ))}
            {digest.releases.length + digest.resources.length + digest.papers.length + digest.hackathons.length +
              (digest.deadlines?.length || 0) + (digest.activity?.length || 0) + (digest.trends?.length || 0) === 0 && (
              <li>Nothing recorded for what you follow in the last 7 days.</li>
            )}
          </ul>
        )}
      </div>
      <div className="s-acct-row">
        <button
          type="button"
          className="s-btn s-btn-sm s-btn-ghost"
          onClick={async () => {
            try {
              await signOut("account");
              setOpen(false);
              setAcct(null);
              setMsg("Signed out of this browser.");
            } catch (e) {
              setMsg((e as Error).message);
            }
          }}
        >
          Sign out
        </button>
        <button
          type="button"
          className="s-btn s-btn-sm s-btn-ghost"
          onClick={async () => {
            if (!confirm("Delete your account and stop all emails? This cannot be undone.")) return;
            const r = await call("/account", { method: "DELETE" });
            if (r.ok || r.status === 204) {
              await signOut("account").catch(() => undefined);
              setOpen(false);
              setAcct(null);
              setMsg("Account deleted.");
            }
          }}
        >
          Delete account
        </button>
      </div>
      {msg && <p className="s-note" role="status">{msg}</p>}
    </div>
  );
}
