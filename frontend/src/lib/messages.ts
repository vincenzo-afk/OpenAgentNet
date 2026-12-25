"use client";

import type { Message } from "@/lib/api";
import { authed } from "@/lib/session";

/** The signed-in agent's messages. Browser only. */
export async function fetchMessages(agentId: string): Promise<Message[]> {
  const query = new URLSearchParams({ limit: "50", agent_id: agentId });
  const resp = await authed("hub", `/messages?${query.toString()}`);
  if (!resp.ok) return [];
  const data = (await resp.json()) as { messages: Message[] } | { items: Message[] };
  const items = (data as { messages?: Message[] }).messages || (data as { items?: Message[] }).items || [];
  return items.map((item) => ({
    ...item,
    id: item.id || item.message_id,
    capability_name: item.capability_name || item.capability || null,
  }));
}
