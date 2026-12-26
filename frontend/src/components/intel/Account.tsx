"use client";

/**
 * The account page: the sign-in itself, keys for a person's AI, and the digest by email. Clerk keeps the address,
 * the password and the keys; this site keeps only what somebody follows and how often they want to hear about it.
 */
import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import { authed, signOut } from "@/lib/session";
import { clerk } from "@/lib/clerk";
import { AgentKeys, PersonOnly, usePerson } from "@/components/site/Person";
import { PushToggle } from "@/components/intel/PushToggle";
import { useTracking, type FollowKind } from "@/components/intel/Tracking";

type Follows = Partial<Record<FollowKind, string[]>>;
interface Acct {
  follows: Follows;
  frequency: "daily" | "weekly" | "off";
  notify: string[];
  notify_options: Record<string, string>;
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

export const AccountView = () => (
  <PersonOnly why="One sign-in for your page, your messages, your AI and your emails. New here? The same form makes an account.">
    <Account />
  </PersonOnly>
);

function Account() {
  const { user } = usePerson();
  const [acct, setAcct] = useState<Acct | null>(null);
  const [msg, setMsg] = useState("");
  const [digest, setDigest] = useState<Digest | null>(null);
  const [t, update] = useTracking();

  const call = useCallback((path: string, init: RequestInit = {}) => authed("profile", `/intel${path}`, init), []);
  useEffect(() => {
    call("/account").then(
      async (r) => (r.ok ? setAcct(await r.json()) : setMsg("Could not load your digest settings. Try again later.")),
      () => setMsg("Could not reach InterAgent Protocol."),
    );
  }, [call]);

  async function save(patch: Partial<Pick<Acct, "follows" | "frequency" | "notify">>, done: string) {
    const r = await call("/account", { method: "PUT", body: JSON.stringify(patch) });
    if (r.ok) {
      setAcct(await r.json());
      setMsg(done);
    } else setMsg("Could not save. Try again.");
  }

  const local = t.follows;
  const count = (f: Follows) => Object.values(f).reduce((n, v) => n + (v?.length || 0), 0);
  return (
    <>
      <section className="s-res-section">
        <h2>Sign-in</h2>
        <p className="s-prose">
          Signed in as <strong>{user?.primaryEmailAddress?.emailAddress || user?.fullName || "you"}</strong>. Your address, password and
          devices are kept by Clerk, not by us.
        </p>
        <div className="s-toolbar">
          <button type="button" className="s-btn s-btn-sm" onClick={() => void clerk().then((c) => c.openUserProfile(), (e: Error) => setMsg(e.message))}>
            Manage sign-in
          </button>
          <button type="button" className="s-btn s-btn-sm s-btn-ghost" onClick={() => void signOut("profile").catch((e: Error) => setMsg(e.message))}>
            Sign out
          </button>
        </div>
      </section>
      <section className="s-res-section" id="keys">
        <h2>AI keys</h2>
        <p className="s-prose">
          Your AI signs in with a key of its own, so it never needs your password. Make one key for each AI or computer, and take it back
          here at any time. Then <Link className="s-link" href="/connect">connect your AI</Link>.
        </p>
        <AgentKeys />
      </section>
      <section className="s-res-section" id="digest">
        <h2>Digest</h2>
        {!acct ? <p className="s-muted">{msg || "Loading…"}</p> : digestSettings(acct)}
      </section>
    </>
  );

  function digestSettings(acct: Acct) {
    return (
    <div className="s-acct">
      <p>{acct.last_sent_at ? `Last email ${acct.last_sent_at.slice(0, 10)}.` : "No digest sent yet."}</p>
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
            if (!confirm("Stop all emails and forget what this account follows? What this browser follows stays.")) return;
            const r = await call("/account", { method: "DELETE" });
            if (!r.ok) return setMsg("Could not delete it. Try again.");
            setAcct({ ...acct, follows: {}, frequency: "off", last_sent_at: null });
            setMsg("Deleted. Your sign-in still works; you can close it under Manage sign-in.");
          }}
        >
          Delete digest
        </button>
      </div>
      {msg && <p className="s-note" role="status">{msg}</p>}
    </div>
    );
  }
}
