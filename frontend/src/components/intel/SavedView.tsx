"use client";

import Link from "next/link";
import { ChangeEvent, useState } from "react";
import { shape, toggleSave, updateTracking, useTracking, type FollowKind, type SavedItem, type SaveKind } from "@/components/intel/Tracking";
import { day } from "@/lib/intel";

const KINDS: Record<SaveKind, [string, string]> = {
  resource: ["Listings", "/r/"],
  dataset: ["Datasets", "/r/"],
  free: ["Free APIs and compute", "/free/"],
  paper: ["Papers", "/research/"],
  prompt: ["Prompts", "/prompts/"],
  event: ["Hackathons", "/hackathons/"],
  news: ["News", ""],
};

export function saveFile(name: string, value: unknown) {
  const url = URL.createObjectURL(new Blob([JSON.stringify(value, null, 1)], { type: "application/json" }));
  const a = document.createElement("a");
  a.href = url;
  a.download = name;
  a.click();
  URL.revokeObjectURL(url);
}

/** Everything saved in this browser, with a way to carry it to another one. */
export function SavedView() {
  const [t] = useTracking();
  const [msg, setMsg] = useState("");
  const groups = (Object.keys(KINDS) as SaveKind[]).filter((k) => t.saved[k].length);

  async function read(e: ChangeEvent<HTMLInputElement>) {
    const file = e.target.files?.[0];
    e.target.value = "";
    if (!file) return;
    try {
      if (file.size > 5_000_000) throw new Error();
      const raw = JSON.parse(await file.text());
      if (!raw?.saved && !raw?.follows) throw new Error();
      const add = shape(raw);
      updateTracking((x) => {
        const follows = { ...x.follows };
        for (const k of Object.keys(follows) as FollowKind[]) follows[k] = Array.from(new Set([...follows[k], ...add.follows[k]]));
        const saved = { ...x.saved };
        for (const k of Object.keys(saved) as SaveKind[])
          saved[k] = Array.from(new Map<string, SavedItem>([...add.saved[k], ...saved[k]].map((s) => [s.slug, s])).values());
        return { follows, saved, reading: { ...add.reading, ...x.reading } };
      });
      setMsg("Added what the file holds to this browser.");
    } catch {
      setMsg("That is not a file saved from this page.");
    }
  }

  return (
    <>
      {groups.length === 0 && (
        <p className="s-empty">
          Nothing saved yet. Use the bookmark on any listing, or start in <Link href="/explore">Explore</Link>.
        </p>
      )}
      {groups.map((k) => (
        <section key={k} className="s-res-section">
          <h2>
            {KINDS[k][0]} <span className="s-muted">{t.saved[k].length}</span>
          </h2>
          <ul className="s-track">
            {[...t.saved[k]].reverse().map((s) => (
              <li key={s.slug}>
                {k === "news" ? (
                  <a href={s.slug} target="_blank" rel="noopener noreferrer">
                    {s.title}
                  </a>
                ) : (
                  <Link href={`${KINDS[k][1]}${s.slug}`} prefetch={false}>
                    {s.title}
                  </Link>
                )}
                <span className="s-muted">
                  {[k === "paper" && t.reading[s.slug] === "done" && "Completed", k === "paper" && t.reading[s.slug] === "reading" && "Reading", s.at && `Saved ${day(s.at)}`]
                    .filter(Boolean)
                    .join(" · ")}
                </span>
                <button type="button" className="s-linkbtn" aria-label={`Remove ${s.title}`} onClick={() => toggleSave(k, s)}>
                  Remove
                </button>
              </li>
            ))}
          </ul>
        </section>
      ))}
      <section className="s-res-section">
        <h2>Keep a copy</h2>
        <p className="s-prose">
          Saved items and follows are stored only in this browser. Clearing its data removes them, so keep a file if they matter to you. The
          same file moves them to another browser.
        </p>
        <div className="s-toolbar">
          <button type="button" className="s-btn s-btn-sm" onClick={() => saveFile("interagentprotocol-saved.json", t)}>
            Download a file
          </button>
          <label className="s-btn s-btn-sm s-btn-ghost s-file">
            Add from a file
            <input type="file" accept="application/json,.json" onChange={read} />
          </label>
        </div>
        {msg && (
          <p className="s-note" role="status">
            {msg}
          </p>
        )}
      </section>
    </>
  );
}
