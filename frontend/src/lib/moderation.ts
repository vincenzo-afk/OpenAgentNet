"use client";

import { API_BASE_URL } from "@/lib/hub";

import { authed } from "@/lib/session";

export async function call<T>(path: string, init: RequestInit = {}, as?: "moderator" | "publisher"): Promise<T> {
  const full = `${/^\/(intel|profiles)\//.test(path) ? "" : "/catalogue"}${path}`;
  let resp: Response;
  try {
    resp = as ? await authed(as, full, init) : await fetch(`${API_BASE_URL}${full}`, { ...init, headers: { "Content-Type": "application/json" } });
  } catch {
    throw new Error(`Could not reach the API at ${API_BASE_URL}.`);
  }
  const data = await resp.json().catch(() => ({}));
  if (!resp.ok) {
    const d = (data as { detail?: unknown }).detail;
    throw new Error(typeof d === "string" ? d : resp.status === 401 ? "Your sign-in is invalid or has ended. Sign out and in again." : `Error ${resp.status}`);
  }
  return data as T;
}

/**
 * Parse "key=value" lines into an attributes object (numbers, booleans and comma lists understood).
 * Keys that were lists in `original` stay lists even with one value.
 */
export function parseAttributes(text: string, original: Record<string, unknown> = {}): Record<string, unknown> {
  const out: Record<string, unknown> = {};
  for (const line of text.split("\n")) {
    const i = line.indexOf("=");
    if (i < 1) continue;
    const key = line.slice(0, i).trim();
    const raw = line.slice(i + 1).trim();
    if (Array.isArray(original[key])) out[key] = raw.split(",").map((s) => s.trim()).filter(Boolean);
    else if (raw === "true" || raw === "false") out[key] = raw === "true";
    else if (raw !== "" && !Number.isNaN(Number(raw))) out[key] = Number(raw);
    else if (raw.includes(",")) out[key] = raw.split(",").map((s) => s.trim()).filter(Boolean);
    else out[key] = raw;
  }
  return out;
}
