"use client";

import Link from "next/link";
import { FormEvent, useEffect, useState } from "react";
import { usePerson, PersonOnly } from "@/components/site/Person";
import { Loader } from "@/components/site/Loader";
import { authed } from "@/lib/session";

interface Asking {
  port: number;
  state: string;
  key: string;
  name: string;
}
const KEPT = "oan.pair";

/** What the program on this computer wrote behind the # of the address. Signing in uses that place too, so it is kept for this tab. */
function asking(): Asking | null {
  const said = new URLSearchParams(window.location.hash.slice(1));
  if (said.has("port")) {
    sessionStorage.setItem(KEPT, said.toString());
    window.history.replaceState(null, "", window.location.pathname);
  }
  const kept = new URLSearchParams(sessionStorage.getItem(KEPT) || "");
  const a = { port: Number(kept.get("port")), state: kept.get("state") || "", key: kept.get("key") || "", name: (kept.get("name") || "").slice(0, 40) };
  const fine = Number.isInteger(a.port) && a.port > 1023 && a.port < 65536 && /^[\w-]{16,64}$/.test(a.state) && /^ed25519:[A-Za-z0-9+/]{43}=$/.test(a.key) && a.name;
  return fine ? a : null;
}

export function Pair() {
  const [who, setWho] = useState<Asking | null | undefined>(undefined);
  useEffect(() => setWho(asking()), []);
  if (who === undefined) return <Loader text="Opening" />;
  if (!who)
    return (
      <div className="s-empty">
        <h3>No computer is asking</h3>
        <p>
          Run the command from <Link href="/connect#computers" className="s-link">Connect</Link> on the computer. It opens this page by itself.
        </p>
      </div>
    );
  return (
    <PersonOnly why={`Sign in to connect ${who.name}.`}>
      <Yes who={who} />
    </PersonOnly>
  );
}

const problem = async (r: Response) => {
  const said = (await r.json().catch(() => null))?.detail;
  return typeof said === "string" ? said : Array.isArray(said) && said[0]?.msg ? String(said[0].msg).replace(/^Value error, /, "") : "That did not work. Try again in a moment.";
};

function Yes({ who }: { who: Asking }) {
  const { user } = usePerson();
  const [page, setPage] = useState<boolean>();
  const [handle, setHandle] = useState("");
  const [state, setState] = useState<"" | "busy" | "done">("");
  const [error, setError] = useState("");
  const [code, setCode] = useState("");
  useEffect(() => {
    // The same six signs as in the window of the command (code_of in mcp-server/iap_mcp/computers.py).
    void crypto.subtle.digest("SHA-256", new TextEncoder().encode(who.key)).then((d) => {
      const all = Array.from(new Uint8Array(d).slice(0, 3), (b) => b.toString(16).padStart(2, "0")).join("").toUpperCase();
      setCode(`${all.slice(0, 3)} ${all.slice(3)}`);
    });
  }, [who.key]);
  useEffect(() => {
    authed("profile", "/profiles/me").then(
      async (r) => (r.ok || r.status === 404 ? setPage(r.ok) : setError(await problem(r))),
      () => setError("Could not reach InterAgent Protocol. Try again in a moment."),
    );
  }, []);
  const first = user?.fullName?.split(" ")[0] || "";
  useEffect(() => {
    const plain = first.toLowerCase().replace(/[^a-z0-9]/g, "").slice(0, 20);
    setHandle(`${plain || "maker"}-${crypto.getRandomValues(new Uint16Array(1))[0].toString(16).padStart(4, "0")}`);
  }, [first]);

  async function yes(e: FormEvent) {
    e.preventDefault();
    setState("busy");
    setError("");
    try {
      if (!page) {
        const made = await authed("profile", "/profiles", { method: "POST", body: JSON.stringify({ handle, name: first.length > 1 ? first : handle }) });
        if (!made.ok) throw new Error(await problem(made));
        setPage(true);
      }
      const r = await authed("profile", "/computers/pass", { method: "POST", body: JSON.stringify({ key: who.key }) });
      if (!r.ok) throw new Error(await problem(r));
      const { pass } = await r.json();
      sessionStorage.removeItem(KEPT);
      setState("done");
      // To the program on this very computer; nobody else can be behind this address.
      window.location.href = `http://127.0.0.1:${who.port}/?${new URLSearchParams({ state: who.state, pass })}`;
    } catch (err) {
      setState("");
      setError(err instanceof Error ? err.message : "That did not work. Try again in a moment.");
    }
  }

  if (page === undefined && !error) return <Loader text="Opening" />;
  return (
    <form className="s-empty" onSubmit={yes}>
      <h3>Connect {who.name}?</h3>
      <p>
        The window of the command shows this code: <b className="s-mono">{code}</b>
      </p>
      <p>Only you, friends you accept and people in your mesh can give it jobs. It asks in that window first. Say yes only if the codes are the same.</p>
      {page === false && (
        <label className="s-ifield">
          Your page
          <input value={handle} onChange={(e) => setHandle(e.target.value)} minLength={3} maxLength={30} required autoComplete="off" />
          <small>Your public address here. It cannot be changed later.</small>
        </label>
      )}
      <button type="submit" className="s-btn" disabled={state !== "" || page === undefined}>
        {state === "done" ? "Finishing" : state === "busy" ? "Connecting" : "Connect"}
      </button>
      {error && <p className="s-error" role="alert">{error}</p>}
    </form>
  );
}
