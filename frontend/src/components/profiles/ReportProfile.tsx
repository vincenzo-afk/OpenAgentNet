"use client";

import { useState } from "react";
import { profileCall } from "@/components/profiles/MyProfile";

export function ReportProfile({ handle }: { handle: string }) {
  const [msg, setMsg] = useState("");
  const [sent, setSent] = useState(false);
  if (sent) return <p className="s-note" role="status">Thank you. A moderator will look at this profile.</p>;
  return (
    <details className="s-report">
      <summary>Report this profile</summary>
      <form
        className="s-form s-pform"
        onSubmit={(e) => {
          e.preventDefault();
          const reason = String(new FormData(e.currentTarget).get("reason"));
          profileCall(`/${handle}/report`, "POST", { reason }, "nobody").then(() => setSent(true), (err) => setMsg((err as Error).message));
        }}
      >
        <label>
          What is wrong? <small>Only the moderators see this</small>
          <textarea name="reason" required minLength={5} maxLength={500} rows={2} />
        </label>
        <div className="s-toolbar">
          <button className="s-btn s-btn-sm">Send report</button>
        </div>
        {msg && <p className="s-error" role="alert">{msg}</p>}
      </form>
    </details>
  );
}
