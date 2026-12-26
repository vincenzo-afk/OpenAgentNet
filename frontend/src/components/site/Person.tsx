"use client";

import { ReactNode, useCallback, useEffect, useRef, useState } from "react";
import { canSignIn, clerk, isPerson, type ClerkApp, type ClerkUser } from "@/lib/clerk";
import { atTheDoor, Gate, justCameIn, Welcome } from "@/components/site/Gate";
import { Loader } from "@/components/site/Loader";

/** Whoever is signed in. `undefined` while we find out, `null` for nobody. */
export function usePerson() {
  const [user, setUser] = useState<ClerkUser | null | undefined>(undefined);
  const [error, setError] = useState("");
  const look = useCallback(() => {
    setError("");
    if (!canSignIn()) return setUser(null);
    clerk().then((c) => setUser(c.user ?? null), (e: Error) => setError(e.message));
  }, []);
  useEffect(() => {
    look();
    window.addEventListener("iap-session", look);
    return () => window.removeEventListener("iap-session", look);
  }, [look]);
  return { user, error, again: look };
}

/** Puts one of Clerk's own forms on the page and takes it away again. */
function Mounted({ on, off }: { on: (c: ClerkApp, node: HTMLDivElement) => void; off: (c: ClerkApp, node: HTMLDivElement) => void }) {
  const box = useRef<HTMLDivElement>(null);
  const work = useRef({ on, off });
  const [error, setError] = useState("");
  useEffect(() => {
    const node = box.current!;
    const { on: put, off: take } = work.current;
    let gone = false;
    let undo = () => {};
    clerk()
      .then((c) => {
        if (gone) return;
        put(c, node);
        undo = () => take(c, node);
      })
      .catch((e: Error) => setError(e.message));
    return () => {
      gone = true;
      undo();
    };
  }, []);
  return (
    <>
      <div ref={box} className="s-clerk" />
      {error && <p className="s-error" role="alert">{error}</p>}
    </>
  );
}

export function SignIn() {
  return (
    <Mounted
      on={(c, n) =>
        // Back to this very page afterwards, whichever way they signed in.
        c.mountSignIn(n, { routing: "hash", withSignUp: true, oauthFlow: "redirect", forceRedirectUrl: window.location.pathname, signUpForceRedirectUrl: window.location.pathname })
      }
      off={(c, n) => c.unmountSignIn(n)}
    />
  );
}

/** Keys a person makes for their AI. Clerk makes, keeps and revokes them. */
export function AgentKeys() {
  return <Mounted on={(c, n) => c.mountAPIKeys(n, { showDescription: true })} off={(c, n) => c.unmountAPIKeys(n)} />;
}

/** Shows what is inside to whoever is signed in, and the sign-in form to everybody else. */
export function PersonOnly({ why, children }: { why?: string; children: ReactNode }) {
  const { user, error, again } = usePerson();
  const [likely, setLikely] = useState(false);
  const [greet, setGreet] = useState(false);
  useEffect(() => setLikely(isPerson()), []);
  useEffect(() => {
    if (user && justCameIn()) setGreet(true);
    else if (user === null && canSignIn()) atTheDoor();
  }, [user]);
  if (error)
    return (
      <div className="s-empty">
        <h3>We could not check your sign-in</h3>
        <p role="alert">{error}</p>
        <button type="button" className="s-btn s-btn-sm" onClick={again}>
          Try again
        </button>
      </div>
    );
  if (user === undefined) return <Loader text={likely ? "Opening" : "Getting the sign-in ready"} />;
  if (user && greet) return <Welcome name={user.fullName?.split(" ")[0] || null} done={() => setGreet(false)} />;
  if (user) return <>{children}</>;
  if (!canSignIn())
    return (
      <div className="s-empty">
        <h3>Sign-in is not set up here yet</h3>
        <p>You can search, compare, save and follow without it. What you save and follow stays in this browser.</p>
      </div>
    );
  return (
    <Gate why={why}>
      <SignIn />
    </Gate>
  );
}
