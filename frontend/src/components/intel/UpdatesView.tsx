"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { useTracking } from "@/components/intel/Tracking";
import { Loader } from "@/components/site/Loader";
import { NOTIFY } from "@/components/site/Live";
import { ago } from "@/lib/intel";
import { check, clearUpdates, followCount, markRead, readTracking, useUpdates } from "@/lib/watch";

function BrowserNotes() {
  const [state, setState] = useState<"off" | "on" | "blocked" | "none">("none");
  useEffect(() => {
    if (!("Notification" in window)) return;
    setState(Notification.permission === "denied" ? "blocked" : Notification.permission === "granted" && localStorage.getItem(NOTIFY) === "on" ? "on" : "off");
  }, []);
  if (state === "none") return null;
  if (state === "blocked") return <p className="s-note">Your browser blocks notifications for this site. You can change that in its settings.</p>;
  return (
    <button
      type="button"
      className="s-btn s-btn-sm s-btn-ghost"
      onClick={async () => {
        if (state === "on") {
          localStorage.setItem(NOTIFY, "off");
          return setState("off");
        }
        const answer = await Notification.requestPermission();
        if (answer === "granted") localStorage.setItem(NOTIFY, "on");
        setState(answer === "granted" ? "on" : answer === "denied" ? "blocked" : "off");
      }}
    >
      {state === "on" ? "Stop notifications" : "Notify me on this device"}
    </button>
  );
}

export function UpdatesView() {
  const { inbox, checked } = useUpdates();
  const [t] = useTracking();
  const [mounted, setMounted] = useState(false);
  const [busy, setBusy] = useState(false);
  useEffect(() => setMounted(true), []);
  if (!mounted) return <Loader text="Opening your updates" />;
  const following = followCount(t);
  return (
    <>
      <div className="s-toolbar">
        <button
          type="button"
          className={`s-btn s-btn-sm ${busy ? "is-busy" : ""}`}
          disabled={busy || !following}
          onClick={async () => {
            setBusy(true);
            await check(readTracking()).catch(() => undefined);
            setBusy(false);
          }}
        >
          {busy ? "Checking…" : "Check now"}
        </button>
        <BrowserNotes />
        {inbox.some((u) => !u.read) && (
          <button type="button" className="s-btn s-btn-sm s-btn-ghost" onClick={() => markRead()}>
            Mark all as read
          </button>
        )}
        {inbox.length > 0 && (
          <button type="button" className="s-btn s-btn-sm s-btn-ghost" onClick={() => confirm("Remove all updates from this list?") && clearUpdates()}>
            Clear the list
          </button>
        )}
      </div>
      <p className="s-note" role="status">
        {following
          ? `You follow ${following} ${following === 1 ? "thing" : "things"}. ${checked ? `Last checked ${ago(new Date(checked).toISOString())}.` : "The first check has not run yet."}`
          : ""}
      </p>
      {inbox.length > 0 ? (
        <ul className="s-updates">
          {inbox.map((u) => (
            <li key={u.id} className={u.read ? "" : "is-new"}>
              {u.href.startsWith("/") ? (
                <Link href={u.href} prefetch={false} onClick={() => markRead(u.id)}>
                  {u.title}
                </Link>
              ) : (
                <a href={u.href} target="_blank" rel="noopener noreferrer" onClick={() => markRead(u.id)}>
                  {u.title}
                </a>
              )}
              <p>
                {!u.read && <span className="sr-only">New. </span>}
                {u.why} · {ago(u.at)}
              </p>
            </li>
          ))}
        </ul>
      ) : (
        <div className="s-empty">
          <h3>{following ? "Nothing new yet" : "You do not follow anything yet"}</h3>
          <p>
            {following
              ? "When something you follow changes, it shows here."
              : "Open a topic, a person, an app or a search and press Follow. You will find what is new here."}
          </p>
          <Link href={following ? "/following" : "/start"} className="s-btn">
            {following ? "See what you follow" : "Choose some topics"}
          </Link>
        </div>
      )}
      <p className="s-note">
        We check about every ten minutes while a page of ours is open in this browser. For updates when it is closed,{" "}
        <Link href="/account" className="s-link">
          get them by email
        </Link>
        ; that covers topics, people, makers and apps, but not searches, free offers and prices.
      </p>
    </>
  );
}
