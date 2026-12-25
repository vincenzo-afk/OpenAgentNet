"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import type { Message } from "@/lib/api";
import { fetchMessages } from "@/lib/messages";
import { moveOldSignIns, signedIn } from "@/lib/session";

/** Messages between the signed-in agent and this one. Nobody else may read them, so the browser asks, not the server. */
export function AgentMessages({ id }: { id: string }) {
  const [rows, setRows] = useState<Message[] | null>(null);
  const [open, setOpen] = useState(true);
  useEffect(() => {
    void moveOldSignIns().then(async () => {
      const ok = !!signedIn("hub");
      setOpen(ok);
      setRows(ok ? await fetchMessages(id).catch(() => []) : []);
    });
  }, [id]);
  if (!open)
    return (
      <p className="note">
        Sign in with your key file on the <Link href="/hub">Agents</Link> page to see messages.
      </p>
    );
  if (!rows) return <p className="note">Loading…</p>;
  if (!rows.length) return <p className="note">No messages recorded yet.</p>;
  return (
    <table style={{ width: "100%", borderCollapse: "collapse", fontSize: "0.85rem" }}>
      <thead>
        <tr style={{ textAlign: "left", color: "var(--muted)" }}>
          <th style={{ padding: "0.4rem" }}>Type</th>
          <th>Capability</th>
          <th>Status</th>
          <th>Created</th>
        </tr>
      </thead>
      <tbody>
        {rows.map((msg) => (
          <tr key={msg.id} style={{ borderTop: "1px solid var(--border)" }}>
            <td style={{ padding: "0.4rem" }} className="mono">
              {msg.type}
            </td>
            <td>{msg.capability_name || "—"}</td>
            <td>
              <span className={`status ${msg.status === "success" ? "active" : "inactive"}`}>{msg.status}</span>
            </td>
            <td className="note">{msg.created_at ? new Date(msg.created_at).toLocaleString() : "—"}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}
