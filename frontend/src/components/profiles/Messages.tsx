"use client";

import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { FormEvent, useCallback, useEffect, useRef, useState } from "react";
import { MemberOnly } from "@/components/profiles/MyProfile";
import { CopyButton } from "@/components/site/Effects";
import { Loader } from "@/components/site/Loader";
import * as chat from "@/lib/chat";
import { API_BASE_URL } from "@/lib/hub";
import { ago } from "@/lib/intel";
import type { Profile } from "@/lib/profiles";

const STATE = { waiting: "Waiting until they are here", delivered: "Delivered", received: "", stopped: "Not delivered" } as const;

export function MessagesView() {
  const router = useRouter();
  const to = (useSearchParams().get("to") || "").toLowerCase().replace(/^@/, "");
  const [me, setMe] = useState<chat.Me | null | undefined>(undefined);
  const [people, setPeople] = useState<chat.Peer[]>([]);
  const [msg, setMsg] = useState("");
  const [busy, setBusy] = useState(false);

  const refresh = useCallback(async () => {
    const now = await chat.whoAmI();
    setMe(now);
    if (now) setPeople(await chat.peers(now.handle));
  }, []);
  const fail = (e: unknown) => setMsg((e as Error).message || "Something went wrong. Try again.");
  useEffect(() => {
    if (!window.indexedDB || !window.crypto?.subtle) {
      setMsg("This browser cannot keep private messages. Use a recent browser, not in private mode, over a secure connection.");
      return;
    }
    const again = () => void refresh().catch(fail);
    again();
    window.addEventListener("oan-session", again);
    const stop = chat.onChange(() => {
      const handle = chat.receivingAs();
      if (handle) chat.peers(handle).then(setPeople, () => undefined);
    });
    return () => {
      window.removeEventListener("oan-session", again);
      stop();
    };
  }, [refresh]);

  const handle = me?.handle;
  const on = me?.state === "on";
  useEffect(() => {
    if (!on || !handle || !to) return;
    setMsg("");
    chat.meet(handle, to).then(() => chat.deliver(handle, to), fail).catch(() => undefined);
  }, [on, handle, to]);

  async function act(fn: () => Promise<unknown>) {
    setBusy(true);
    setMsg("");
    try {
      await fn();
      await refresh();
    } catch (e) {
      fail(e);
    }
    setBusy(false);
  }

  const note = msg && (
    <p className="s-error" role="alert">
      {msg}
    </p>
  );
  if (me === undefined) return note || <Loader text="Opening your messages" />;
  if (me === null) return <MemberOnly why="Sign in to write to people here.">{<Loader text="Opening your messages" />}</MemberOnly>;
  if (!on)
    return (
      <>
        {note}
        <div className="s-empty">
          <h3>{me.state === "off" ? "Messages are off" : "Your messages go to another browser"}</h3>
          <p>
            {me.state === "off"
              ? "Turn them on to write to people here, and to let them write to you."
              : "You turned messages on somewhere else. Move them here and new ones arrive in this browser. Older ones stay where they are."}
          </p>
          <button type="button" className="s-btn" disabled={busy} onClick={() => void act(() => chat.turnOn(me.handle))}>
            {me.state === "off" ? "Turn on messages" : "Receive them here"}
          </button>
        </div>
        <How />
      </>
    );

  const open = people.find((p) => p.handle === to);
  const row = (p: chat.Peer) => (
    <li key={p.handle}>
      <Link href={`/chat?to=${p.handle}`} scroll={false} className={p.handle === to ? "is-on" : ""} aria-current={p.handle === to ? "true" : undefined}>
        <b>{p.name}</b>
        <small>@{p.handle}</small>
        {p.unread > 0 && <i aria-label={`${p.unread} new`}>{p.unread}</i>}
      </Link>
    </li>
  );
  const group = (title: string, list: chat.Peer[]) =>
    list.length > 0 && (
      <section>
        <h2>{title}</h2>
        <ul>{list.map(row)}</ul>
      </section>
    );
  return (
    <>
      {note}
      <div className={`s-chat ${to ? "is-open" : ""}`}>
        <aside aria-label="Conversations">
          <Find me={me.handle} known={people.map((p) => p.handle)} to={to} go={(who) => router.push(`/chat?to=${encodeURIComponent(who)}`, { scroll: false })} />
          {group("Wants to write to you", people.filter((p) => p.state === "request"))}
          {group("Conversations", people.filter((p) => p.state === "open"))}
          {group("Blocked", people.filter((p) => p.state === "blocked"))}
        </aside>
        {open ? (
          <Thread key={open.handle} me={me} peer={open} fail={fail} />
        ) : (
          <div className="s-chat-none">{to && !msg ? <Loader text="Opening" /> : <p>Choose a conversation, or write to someone new.</p>}</div>
        )}
      </div>
      <How />
      <details className="s-more-filters">
        <summary>Message settings</summary>
        <div className="s-toolbar">
          <button type="button" className="s-btn s-btn-sm s-btn-ghost" disabled={busy} onClick={() => void act(chat.turnOff)}>
            Turn off messages
          </button>
          <button
            type="button"
            className="s-btn s-btn-sm s-btn-ghost"
            disabled={busy}
            onClick={() => confirm("Delete all conversations from this browser? There is no other copy on your side.") && void act(() => chat.forgetAll(me.handle))}
          >
            Delete everything here
          </button>
        </div>
      </details>
    </>
  );
}

/** People to write to, by name, and your own address for those who are not here yet. */
function Find({ me, known, to, go }: { me: string; known: string[]; to: string; go: (handle: string) => void }) {
  const [q, setQ] = useState("");
  const [found, setFound] = useState<Profile[]>();
  const [failed, setFailed] = useState(false);
  const [link, setLink] = useState("");
  useEffect(() => setLink(`${window.location.origin}/chat?to=${me}`), [me]);
  const plain = q.trim().toLowerCase().replace(/^@/, "");
  useEffect(() => {
    const stop = new AbortController();
    const wait = setTimeout(() => {
      fetch(`${API_BASE_URL}/profiles?q=${encodeURIComponent(plain)}`, { signal: stop.signal })
        .then(async (r) => {
          if (!r.ok) throw new Error();
          setFound((await r.json()).items);
          setFailed(false);
        })
        .catch(() => !stop.signal.aborted && setFailed(true));
    }, plain ? 250 : 0);
    return () => {
      clearTimeout(wait);
      stop.abort();
    };
  }, [plain]);
  const others = found?.filter((p) => p.handle !== me && p.chat_key && (plain || !known.includes(p.handle)));
  return (
    <>
      <form
        role="search"
        onSubmit={(e) => {
          e.preventDefault();
          const who = others?.find((p) => p.handle === plain) ?? others?.[0];
          if (who) go(who.handle);
        }}
      >
        <label>
          Write to
          <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search a name" autoCapitalize="none" autoComplete="off" spellCheck={false} maxLength={80} />
        </label>
      </form>
      {others && others.length > 0 && (
        <section>
          <h2>People</h2>
          <ul>
            {others.map((p) => (
              <li key={p.handle}>
                <Link href={`/chat?to=${p.handle}`} scroll={false} className={p.handle === to ? "is-on" : ""}>
                  <b>{p.name}</b>
                  <small>@{p.handle}</small>
                </Link>
              </li>
            ))}
          </ul>
        </section>
      )}
      {failed ? (
        <p className="s-note">The list of people did not load. Try again in a moment.</p>
      ) : (
        others?.length === 0 && (plain || !known.length) && <p className="s-note">{plain ? "Nobody with this name has messages on." : "Nobody else has messages on yet."}</p>
      )}
      <p className="s-note">
        You are @{me}. Send a friend this link and they can write to you. <CopyButton value={link} />
      </p>
    </>
  );
}

function How() {
  return (
    <details className="s-under">
      <summary>
        <span>
          <b>How private is this?</b>
          <small>Only you and the other person can read your messages.</small>
        </span>
      </summary>
      <div className="s-under-body s-prose-list">
        <ul>
          <li>Messages are locked in your browser before they leave it. We pass them on and cannot read them.</li>
          <li>We keep no copy. Your messages are only in your browser and in theirs.</li>
          <li>A message arrives when you both have this site open. Until then it waits in your browser, for up to 14 days.</li>
          <li>We can see who writes to whom and when, because we deliver it, and our server logs may show it. Never what you wrote.</li>
          <li>Messages arrive in one browser at a time. If you clear its data, they are gone.</li>
          <li>To be sure nobody is in between, compare the safety numbers in a conversation by phone or in person.</li>
        </ul>
      </div>
    </details>
  );
}

function Thread({ me, peer, fail }: { me: chat.Me; peer: chat.Peer; fail: (e: unknown) => void }) {
  const [items, setItems] = useState<chat.Message[]>([]);
  const [text, setText] = useState("");
  const [code, setCode] = useState("");
  const end = useRef<HTMLDivElement>(null);
  const { handle } = peer;

  useEffect(() => {
    const load = () =>
      chat.thread(me.handle, handle).then((l) => {
        setItems(l);
        if (document.visibilityState === "visible") void chat.markSeen(me.handle, handle).catch(() => undefined);
      }, () => undefined);
    void load();
    document.addEventListener("visibilitychange", load);
    const stop = chat.onChange(load);
    return () => {
      document.removeEventListener("visibilitychange", load);
      stop();
    };
  }, [me.handle, handle]);
  useEffect(() => {
    end.current?.scrollIntoView({ block: "nearest" });
  }, [items.length]);
  useEffect(() => {
    if (me.key && peer.key) void chat.safetyCode(me.key, peer.newKey ?? peer.key).then(setCode);
  }, [me.key, peer.key, peer.newKey]);

  const send = (e?: FormEvent) => {
    e?.preventDefault();
    const t = text.trim();
    if (!t) return;
    setText("");
    chat.write(me.handle, handle, t).catch((err) => {
      setText(t);
      fail(err);
    });
  };
  return (
    <section className="s-chat-thread" aria-label={`Conversation with ${peer.name}`}>
      <header>
        <Link href="/chat" scroll={false} className="s-chat-back" aria-label="All conversations">
          ←
        </Link>
        <Link href={`/u/${handle}`}>
          <b>{peer.name}</b> <small>@{handle}</small>
        </Link>
        <details>
          <summary aria-label="More">•••</summary>
          <div>
            <p>
              Safety numbers
              <span className="s-mono">{code}</span>
              <small>{peer.name} sees the same numbers if nobody is in between.</small>
            </p>
            <button type="button" className="s-linkbtn" onClick={() => void chat.setState(me.handle, handle, peer.state === "blocked" ? "open" : "blocked").catch(fail)}>
              {peer.state === "blocked" ? "Unblock" : "Block"}
            </button>
            <button type="button" className="s-linkbtn" onClick={() => confirm("Delete this conversation from this browser?") && void chat.removeThread(me.handle, handle).catch(fail)}>
              Delete the conversation
            </button>
          </div>
        </details>
      </header>
      <div className="s-chat-log" role="log" aria-live="polite" tabIndex={0}>
        {items.length === 0 && <p className="s-note">Say hello. They see your message the next time they are here.</p>}
        {items.map((m) => (
          <div key={m.id} className={m.mine ? "is-mine" : ""}>
            <p>{m.text}</p>
            <small>
              {ago(new Date(m.at).toISOString())}
              {STATE[m.state] && ` · ${STATE[m.state]}`}
            </small>
          </div>
        ))}
        <div ref={end} />
      </div>
      {peer.newKey ? (
        <div className="s-warning" role="alert">
          <h3>{peer.name} writes from a new browser</h3>
          <p>That is usually harmless, but it can also mean someone else is in between. If it matters, ask them another way first and compare the safety numbers.</p>
          <button type="button" className="s-btn s-btn-sm" onClick={() => void chat.trustNewKey(me.handle, handle).then(() => chat.deliver(me.handle, handle)).catch(fail)}>
            Continue
          </button>
        </div>
      ) : peer.state === "request" ? (
        <div className="s-warning">
          <h3>Do you know {peer.name}?</h3>
          <p>You have not written to each other before. They see that their message arrived, but not whether you read it.</p>
          <div className="s-toolbar">
            <button type="button" className="s-btn s-btn-sm" onClick={() => void chat.setState(me.handle, handle, "open").catch(fail)}>
              Accept
            </button>
            <button type="button" className="s-btn s-btn-sm s-btn-ghost" onClick={() => void chat.setState(me.handle, handle, "blocked").catch(fail)}>
              Block
            </button>
          </div>
        </div>
      ) : peer.state === "blocked" ? (
        <p className="s-note">You blocked {peer.name}. Nothing they send reaches you.</p>
      ) : (
        <form className="s-chat-write" onSubmit={send}>
          <textarea
            aria-label={`Message to ${peer.name}`}
            placeholder="Write a message"
            rows={2}
            maxLength={chat.MAX_TEXT}
            value={text}
            onChange={(e) => setText(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) send(e);
            }}
          />
          <button className="s-btn s-btn-sm" disabled={!text.trim()}>
            Send
          </button>
        </form>
      )}
    </section>
  );
}
