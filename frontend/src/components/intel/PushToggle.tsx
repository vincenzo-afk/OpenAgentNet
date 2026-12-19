"use client";

/** Turn browser notifications for this account on or off in this browser. */
import { useEffect, useState } from "react";
import { API_BASE_URL } from "@/lib/hub";

function keyBytes(b64: string): Uint8Array {
  const pad = "=".repeat((4 - (b64.length % 4)) % 4);
  const raw = atob((b64 + pad).replace(/-/g, "+").replace(/_/g, "/"));
  return Uint8Array.from(raw, (c) => c.charCodeAt(0));
}

export function PushToggle({ token, publicKey }: { token: string; publicKey: string | null }) {
  const [state, setState] = useState<"unsupported" | "off" | "on" | "blocked" | "busy">("off");
  const [msg, setMsg] = useState("");

  useEffect(() => {
    if (!("serviceWorker" in navigator) || !("PushManager" in window) || !("Notification" in window)) {
      setState("unsupported");
      return;
    }
    if (Notification.permission === "denied") {
      setState("blocked");
      return;
    }
    navigator.serviceWorker.getRegistration("/sw.js").then(async (reg) => {
      const sub = reg ? await reg.pushManager.getSubscription() : null;
      setState(sub ? "on" : "off");
    });
  }, []);

  if (!publicKey) return <p className="s-note">Browser notifications are not set up on this server.</p>;
  if (state === "unsupported") return <p className="s-note">This browser does not support push notifications.</p>;
  if (state === "blocked")
    return <p className="s-note">Notifications are blocked for this site in your browser settings.</p>;

  const post = (path: string, body: unknown) =>
    fetch(`${API_BASE_URL}/intel${path}`, {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-Account-Token": token },
      body: JSON.stringify(body),
    });

  async function enable() {
    setState("busy");
    setMsg("");
    try {
      if ((await Notification.requestPermission()) !== "granted") {
        setState(Notification.permission === "denied" ? "blocked" : "off");
        return;
      }
      const reg = await navigator.serviceWorker.register("/sw.js");
      await navigator.serviceWorker.ready;
      const sub = await reg.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: keyBytes(publicKey!) as BufferSource });
      const r = await post("/account/push", { subscription: sub.toJSON() });
      if (!r.ok) {
        await sub.unsubscribe();
        throw new Error(String(r.status));
      }
      setState("on");
      setMsg("This browser will get a notification whenever a digest goes out.");
    } catch {
      setState("off");
      setMsg("Could not turn on notifications. Try again.");
    }
  }

  async function disable() {
    setState("busy");
    const reg = await navigator.serviceWorker.getRegistration("/sw.js");
    const sub = reg ? await reg.pushManager.getSubscription() : null;
    if (sub) {
      await post("/account/push/remove", { endpoint: sub.endpoint }).catch(() => undefined);
      await sub.unsubscribe();
    }
    setState("off");
    setMsg("Notifications are off in this browser.");
  }

  return (
    <div>
      <button
        type="button"
        className={`s-btn s-btn-sm ${state === "on" ? "s-btn-ghost" : ""}`}
        disabled={state === "busy"}
        onClick={state === "on" ? disable : enable}
      >
        {state === "on" ? "Turn off browser notifications" : "Get browser notifications"}
      </button>
      {msg && <p className="s-note" role="status">{msg}</p>}
    </div>
  );
}
