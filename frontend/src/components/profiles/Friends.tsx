"use client";

import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { type ReactNode, useCallback, useEffect, useState } from "react";
import { MemberOnly } from "@/components/profiles/MyProfile";
import { CopyButton } from "@/components/site/Effects";
import { Loader } from "@/components/site/Loader";
import { ago } from "@/lib/intel";
import { usePeople } from "@/lib/people";
import { authed } from "@/lib/session";

interface Computer {
  agent_id: string;
  name: string;
  online: boolean;
  last_seen_at: string | null;
}
interface Friend {
  handle: string;
  name: string;
  chat: boolean;
  state: "friends" | "asked" | "asks";
  computers: Computer[];
}
interface All {
  items: Friend[];
  computers: Computer[];
}

const said = async (r: Response) => {
  const detail = (await r.json().catch(() => null))?.detail;
  return typeof detail === "string" ? detail : "That did not work. Try again in a moment.";
};

export const FriendsView = () => (
  <MemberOnly why="Sign in to add friends.">
    <Friends />
  </MemberOnly>
);

function Friends() {
  const wanted = (useSearchParams().get("add") || "").toLowerCase().replace(/^@/, "");
  const [all, setAll] = useState<All>();
  const [me, setMe] = useState("");
  const [msg, setMsg] = useState("");
  const [busy, setBusy] = useState(false);
  const load = useCallback(async () => {
    const r = await authed("profile", "/friends");
    if (!r.ok) throw new Error(r.status === 404 ? "Friends work on openagentnet.vercel.app, not in this preview." : await said(r));
    setAll(await r.json());
  }, []);
  useEffect(() => {
    const look = () =>
      document.visibilityState === "visible" && void load().then(() => setMsg((m) => (m === AWAY ? "" : m)), (e: Error) => setMsg(e instanceof TypeError ? AWAY : e.message));
    look();
    authed("profile", "/profiles/me").then(async (r) => r.ok && setMe((await r.json()).handle), () => undefined);
    const every = setInterval(look, 30_000);
    document.addEventListener("visibilitychange", look);
    return () => {
      clearInterval(every);
      document.removeEventListener("visibilitychange", look);
    };
  }, [load]);

  async function change(method: "POST" | "DELETE", handle: string) {
    setBusy(true);
    setMsg("");
    try {
      const r = await authed("profile", `/friends/${encodeURIComponent(handle)}`, { method });
      if (!r.ok) throw new Error(await said(r));
      await load();
    } catch (e) {
      setMsg(e instanceof TypeError ? AWAY : (e as Error).message);
    }
    setBusy(false);
  }
  const note = msg && (
    <p className="s-error" role="alert">
      {msg}
    </p>
  );
  if (!all) return note || <Loader text="Opening your friends" />;

  const button = (text: string, method: "POST" | "DELETE", f: { handle: string; name: string }, quiet = false) => (
    <button
      type="button"
      className={`s-btn s-btn-sm ${quiet ? "s-btn-ghost" : ""}`}
      disabled={busy}
      aria-label={`${text}: ${f.name}`}
      onClick={() => (text !== "Remove" || confirm(`Remove ${f.name}? Your computers can no longer reach each other.`)) && void change(method, f.handle)}
    >
      {text}
    </button>
  );
  const asks = all.items.filter((f) => f.state === "asks");
  const friends = all.items.filter((f) => f.state === "friends");
  const asked = all.items.filter((f) => f.state === "asked");
  return (
    <>
      {note}
      {asks.length > 0 && (
        <Group title="Wants to be friends">
          {asks.map((f) => (
            <Row key={f.handle} who={f} about="Say yes only to people you know. Their computers can then send yours jobs, and you are asked before each one.">
              {button("Accept", "POST", f)}
              {button("Decline", "DELETE", f, true)}
            </Row>
          ))}
        </Group>
      )}
      <Add
        start={wanted}
        me={me}
        button={(p) => {
          const now = all.items.find((f) => f.handle === p.handle)?.state;
          return now === "friends" ? <small>Friends</small> : now === "asked" ? <small>Asked</small> : button(now === "asks" ? "Accept" : "Add", "POST", p);
        }}
      />
      <Group title="Friends">
        {friends.map((f) => (
          <Row key={f.handle} who={f} computers={f.computers}>
            {f.chat && (
              <Link href={`/chat?to=${f.handle}`} className="s-btn s-btn-sm">
                Message
              </Link>
            )}
            {button("Remove", "DELETE", f, true)}
          </Row>
        ))}
        {friends.length === 0 && <li className="s-muted">None yet. Search for a name above, or send your link.</li>}
      </Group>
      {asked.length > 0 && (
        <Group title="Waiting for them">
          {asked.map((f) => (
            <Row key={f.handle} who={f} about={`${f.name} has to open Friends here and accept.`}>
              {button("Cancel", "DELETE", f, true)}
            </Row>
          ))}
        </Group>
      )}
      <Group title="Your computers">
        {all.computers.map((c) => (
          <li key={c.agent_id}>
            <Dot c={c} />
          </li>
        ))}
        {all.computers.length === 0 && (
          <li className="s-muted">
            None yet. <Link href="/connect#computers" className="s-link">Connect one</Link> with one command.
          </li>
        )}
      </Group>
      {friends.some((f) => f.computers.length > 0) && all.computers.length > 0 && <Tell name={friends.find((f) => f.computers.length > 0)!.handle} />}
    </>
  );
}
const AWAY = "Could not reach OpenAgentNet. Trying again in a moment.";

const Group = ({ title, children }: { title: string; children: ReactNode }) => (
  <section className="s-res-section">
    <h2>{title}</h2>
    <ul className="s-feed s-friends">{children}</ul>
  </section>
);

const Dot = ({ c }: { c: Computer }) => (
  <span className="s-pc">
    <i className={c.online ? "is-on" : ""} aria-hidden />
    {c.name} <small>{c.online ? "online" : c.last_seen_at ? `away, here ${ago(c.last_seen_at)}` : "away"}</small>
  </span>
);

function Row({ who, about, computers, children }: { who: { handle: string; name: string }; about?: string; computers?: Computer[]; children: ReactNode }) {
  return (
    <li>
      <div>
        <Link href={`/u/${who.handle}`}>
          <b>{who.name}</b> <small>@{who.handle}</small>
        </Link>
        {about && <p className="s-muted">{about}</p>}
        {computers?.map((c) => <Dot key={c.agent_id} c={c} />)}
        {computers?.length === 0 && <p className="s-muted">No computer connected yet.</p>}
      </div>
      <div className="s-toolbar">{children}</div>
    </li>
  );
}

function Add({ start, me, button }: { start: string; me: string; button: (p: { handle: string; name: string }) => ReactNode }) {
  const [typed, setTyped] = useState(start);
  const { q, found, failed } = usePeople(typed);
  const [link, setLink] = useState("");
  useEffect(() => setLink(me && `${window.location.origin}/friends?add=${me}`), [me]);
  const others = found?.filter((p) => p.handle !== me);
  return (
    <section className="s-res-section">
      <h2>Add</h2>
      <label className="s-ifield">
        Name
        <input type="search" value={typed} onChange={(e) => setTyped(e.target.value)} placeholder="Start typing a name" autoCapitalize="none" autoComplete="off" spellCheck={false} maxLength={80} />
      </label>
      {q && (
        <ul className="s-feed s-friends" aria-live="polite">
          {others?.slice(0, 8).map((p) => (
            <Row key={p.handle} who={p}>
              {button(p)}
            </Row>
          ))}
          {failed ? <li className="s-muted">The search did not work. Try again in a moment.</li> : others?.length === 0 && <li className="s-muted">Nobody here has a name like this.</li>}
        </ul>
      )}
      {link && (
        <p className="s-note">
          You are @{me}. Send a friend this link and they can add you. <CopyButton value={link} />
        </p>
      )}
    </section>
  );
}

/** How to give a friend's computer a job, in the terminal of one's own. */
function Tell({ name }: { name: string }) {
  const [windows, setWindows] = useState(false);
  useEffect(() => setWindows(/Win/.test(navigator.userAgent)), []);
  const code = `${windows ? '& "$HOME\\.openagentnet\\app\\Scripts\\oan-agent.exe"' : "~/.openagentnet/app/bin/oan-agent"} tell ${name} "Write a haiku about our project"`;
  return (
    <section className="s-res-section">
      <h2>Jobs</h2>
      <p className="s-muted">Run this on your connected computer, in a second {windows ? "PowerShell" : "Terminal"} window. Your friend is asked there, and the answer comes back to you.</p>
      <div className="s-code">
        <CopyButton value={code} />
        <pre>{code}</pre>
      </div>
    </section>
  );
}
