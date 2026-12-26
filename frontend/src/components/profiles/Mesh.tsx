"use client";

import Link from "next/link";
import { FormEvent, useCallback, useEffect, useState } from "react";
import { type Computer, Dot } from "@/components/profiles/Friends";
import { MemberOnly } from "@/components/profiles/MyProfile";
import { CopyButton } from "@/components/site/Effects";
import { Loader } from "@/components/site/Loader";
import { ago } from "@/lib/intel";
import { authed } from "@/lib/session";

interface Reachable extends Computer {
  owner: string;
  owner_name: string;
}
interface Group {
  id: string;
  name: string;
  owner: string;
  code: string | null;
  members: { handle: string; name: string }[];
}
interface All {
  me: string;
  computers: Reachable[];
  meshes: Group[];
}
interface Job {
  id: string;
  task: string;
  status: string;
  at: string;
  from: string;
  to: string;
  to_computer: string;
  answer: unknown;
  error: string | null;
}
const KEPT = "oan.mesh";
const AWAY = "Could not reach InterAgent Protocol. Trying again in a moment.";
const STATE: Record<string, string> = {
  pending: "Sent",
  acked: "Sent",
  running: "Waiting for a yes there, or at work",
  success: "Done",
  partial: "Partly done",
  failed: "Did not work",
  declined: "Declined",
  cancelled: "Stopped",
  timeout: "Nobody took it",
};

async function ask<T>(path: string, method = "GET", body?: unknown): Promise<T> {
  let r: Response;
  try {
    r = await authed("profile", path, { method, body: body === undefined ? undefined : JSON.stringify(body) });
  } catch {
    throw new Error(AWAY);
  }
  if (r.ok) return r.status === 204 ? (undefined as T) : r.json();
  const detail = (await r.json().catch(() => null))?.detail;
  throw new Error(typeof detail === "string" ? detail : "That did not work. Try again in a moment.");
}

/** The invitation stands behind the # so that no server sees it. Signing in uses that place too, so it is kept for this tab. */
function invitation(): string {
  const code = new URLSearchParams(window.location.hash.slice(1)).get("join");
  if (code) {
    sessionStorage.setItem(KEPT, code);
    window.history.replaceState(null, "", window.location.pathname);
  }
  return sessionStorage.getItem(KEPT) || "";
}

export function MeshView() {
  const [code, setCode] = useState<string>();
  useEffect(() => setCode(invitation()), []);
  if (code === undefined) return <Loader text="Opening your mesh" />;
  return (
    <MemberOnly why={code ? "Sign in to join." : "Sign in to see your computers."}>
      <Mesh code={code} />
    </MemberOnly>
  );
}

function Mesh({ code: invited }: { code: string }) {
  const [all, setAll] = useState<All>();
  const [jobs, setJobs] = useState<Job[]>([]);
  const [code, setCode] = useState(invited);
  const [msg, setMsg] = useState("");
  const [busy, setBusy] = useState(false);
  const [name, setName] = useState("");
  const [joining, setJoining] = useState("");
  useEffect(() => setJoining((new URLSearchParams(window.location.search).get("connected") || "").slice(0, 40)), []);

  const load = useCallback(async () => {
    const [a, j] = await Promise.all([ask<All>("/meshes"), ask<{ items: Job[] }>("/computers/jobs")]);
    setAll(a);
    setJobs(j.items);
    setMsg((m) => (m === AWAY ? "" : m));
  }, []);
  const arrived = !!joining && !!all?.computers.some((c) => c.owner === all.me && c.name === joining && c.online);
  const open = jobs.some((j) => ["pending", "acked", "running"].includes(j.status));
  const every = open || (joining && !arrived) ? 3000 : 15_000;
  useEffect(() => {
    const look = () => document.visibilityState === "visible" && void load().catch((e: Error) => setMsg(e.message));
    look();
    const t = setInterval(look, every);
    document.addEventListener("visibilitychange", look);
    return () => {
      clearInterval(t);
      document.removeEventListener("visibilitychange", look);
    };
  }, [load, every]);

  async function act(fn: () => Promise<unknown>) {
    setBusy(true);
    setMsg("");
    try {
      await fn();
      await load();
      return true;
    } catch (e) {
      setMsg((e as Error).message);
      return false;
    } finally {
      setBusy(false);
    }
  }
  const done = () => {
    sessionStorage.removeItem(KEPT);
    setCode("");
  };

  const note = msg && (
    <p className="s-error" role="alert">
      {msg}
    </p>
  );
  if (!all) return note || <Loader text="Opening your mesh" />;
  const make = (e: FormEvent) => {
    e.preventDefault();
    void act(() => ask("/meshes", "POST", { name })).then((ok) => ok && setName(""));
  };
  return (
    <>
      {code && <Join code={code} done={done} act={act} busy={busy} />}
      {joining && (
        <div className="s-empty" role="status">
          <h3>{arrived ? `${joining} is connected` : `Connecting ${joining}`}</h3>
          <p>{arrived ? "Leave the window of the command open. Give it a job below, or run the command on another computer." : "This takes a few seconds."}</p>
          {!arrived && <Loader text="Waiting for it" />}
        </div>
      )}
      {note}
      <section className="s-res-section">
        <h2>Computers</h2>
        <ul className="s-feed s-friends">
          {all.computers.map((c) => (
            <Pc key={c.agent_id} c={c} mine={c.owner === all.me} busy={busy} give={(task) => act(() => ask(`/computers/${c.agent_id}/jobs`, "POST", { task }))} />
          ))}
          {!all.computers.some((c) => c.owner === all.me) && (
            <li className="s-muted">
              None of yours yet. <Link href="/connect#computers" className="s-link">Connect one</Link> with one command.
            </li>
          )}
        </ul>
      </section>

      {jobs.length > 0 && (
        <section className="s-res-section">
          <h2>Jobs</h2>
          <ul className="s-feed">
            {jobs.map((j) => (
              <li key={j.id} className="s-job">
                <p>
                  <b>{j.to_computer}</b>{" "}
                  <small>
                    {j.from !== all.me ? `from @${j.from} · ` : j.to !== all.me ? `@${j.to} · ` : ""}
                    {STATE[j.status] || j.status} · {ago(j.at)}
                  </small>
                </p>
                <p className="s-muted">{j.task}</p>
                {j.answer != null && <pre tabIndex={0}>{typeof j.answer === "string" ? j.answer : JSON.stringify(j.answer, null, 2)}</pre>}
                {j.error && <p className="s-muted">{j.error}</p>}
              </li>
            ))}
          </ul>
        </section>
      )}

      <section className="s-res-section">
        <h2>Invite</h2>
        {all.meshes.map((m) => (
          <Members key={m.id} m={m} me={all.me} busy={busy} act={act} />
        ))}
        <form className="s-mesh-new" onSubmit={make}>
          <label className="s-ifield">
            New mesh
            <input value={name} onChange={(e) => setName(e.target.value)} placeholder="Its name" minLength={2} maxLength={40} required autoComplete="off" />
          </label>
          <button className="s-btn s-btn-sm" disabled={busy}>
            Make
          </button>
        </form>
        <p className="s-note">
          Nobody gets in without the link, and strangers never see your computers. Before a job from somebody else, the person at the computer is asked. The AI
          app there can do what its owner can do, so say yes only to what you understand.
        </p>
      </section>
    </>
  );
}

type Act = (fn: () => Promise<unknown>) => Promise<boolean>;

function Join({ code, done, act, busy }: { code: string; done: () => void; act: Act; busy: boolean }) {
  const [m, setM] = useState<(Omit<Group, "code"> & { in: boolean }) | null>();
  const [why, setWhy] = useState("");
  useEffect(() => {
    ask<Omit<Group, "code"> & { in: boolean }>("/meshes/look", "POST", { code }).then(setM, (e: Error) => {
      setM(null);
      setWhy(e.message);
    });
  }, [code]);
  if (m === undefined) return <Loader text="Opening the invitation" />;
  if (!m || m.in)
    return (
      <div className="s-empty">
        <h3>{m ? `You are in ${m.name}` : "This link does not work"}</h3>
        {why && <p>{why}</p>}
        <button type="button" className="s-btn s-btn-sm" onClick={done}>
          Fine
        </button>
      </div>
    );
  return (
    <div className="s-empty">
      <h3>Join {m.name}?</h3>
      <p>
        Made by @{m.owner}. In it: {m.members.map((p) => p.name).join(", ")}. All computers in it, also of people who join later, can send yours jobs, and yours
        can send them. You are asked before each one, and you can leave at any time.
      </p>
      <div className="s-toolbar">
        <button type="button" className="s-btn" disabled={busy} onClick={() => void act(() => ask("/meshes/join", "POST", { code })).then((ok) => ok && done())}>
          Join
        </button>
        <button type="button" className="s-btn s-btn-ghost" onClick={done}>
          No
        </button>
      </div>
    </div>
  );
}

function Pc({ c, mine, busy, give }: { c: Reachable; mine: boolean; busy: boolean; give: (task: string) => Promise<boolean> }) {
  const [open, setOpen] = useState(false);
  const [task, setTask] = useState("");
  const send = (e: FormEvent) => {
    e.preventDefault();
    void give(task).then((ok) => {
      if (!ok) return;
      setTask("");
      setOpen(false);
    });
  };
  return (
    <li>
      <div>
        <Dot c={c} />
        <small>{mine ? "Yours" : `${c.owner_name} @${c.owner}`}</small>
      </div>
      {!open && (
        <button type="button" className="s-btn s-btn-sm" disabled={!c.online} aria-label={`Give ${c.name} a job`} onClick={() => setOpen(true)}>
          Job
        </button>
      )}
      {open && (
        <form className="s-job-new" onSubmit={send}>
          <label className="s-ifield">
            What should {c.name} do?
            <textarea value={task} onChange={(e) => setTask(e.target.value)} rows={3} maxLength={20_000} required autoFocus placeholder="Which version of the system do you run?" />
          </label>
          <div className="s-toolbar">
            <button className="s-btn s-btn-sm" disabled={busy || !task.trim()}>
              Send
            </button>
            <button type="button" className="s-btn s-btn-sm s-btn-ghost" onClick={() => setOpen(false)}>
              Close
            </button>
          </div>
        </form>
      )}
    </li>
  );
}

function Members({ m, me, busy, act }: { m: Group; me: string; busy: boolean; act: Act }) {
  const mine = m.owner === me;
  const out = (handle: string, question: string) => confirm(question) && void act(() => ask(`/meshes/${m.id}/members/${handle}`, "DELETE"));
  return (
    <div className="s-mesh">
      <h3>{m.name}</h3>
      {m.code && (
        <p>
          Send this link to everybody who should be in it. <CopyButton value={`${window.location.origin}/mesh#join=${m.code}`} />{" "}
          <button type="button" className="s-linkbtn" disabled={busy} onClick={() => confirm("Make a new link? The old one stops working.") && void act(() => ask(`/meshes/${m.id}/code`, "POST"))}>
            New link
          </button>
        </p>
      )}
      <ul className="s-feed s-friends">
        {m.members.map((p) => (
          <li key={p.handle}>
            <div>
              <Link href={`/u/${p.handle}`}>
                <b>{p.name}</b> <small>@{p.handle}</small>
              </Link>
            </div>
            {p.handle === me ? (
              <button type="button" className="s-btn s-btn-sm s-btn-ghost" disabled={busy} onClick={() => out(me, mine ? `End ${m.name} for everybody?` : `Leave ${m.name}?`)}>
                {mine ? "End" : "Leave"}
              </button>
            ) : (
              mine && (
                <button type="button" className="s-btn s-btn-sm s-btn-ghost" disabled={busy} aria-label={`Remove ${p.name}`} onClick={() => out(p.handle, `Take ${p.name} out? The link changes too.`)}>
                  Remove
                </button>
              )
            )}
          </li>
        ))}
      </ul>
    </div>
  );
}
