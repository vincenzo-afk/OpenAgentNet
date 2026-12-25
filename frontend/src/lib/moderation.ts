"use client";

import { API_BASE_URL } from "@/lib/hub";

/** Session-only storage: operator and publisher tokens disappear when the tab closes. */
export const MOD_TOKEN = "oan_moderator_token";
export const PUB_TOKEN = "oan_publisher_token";

export const readToken = (key: string) => (typeof window === "undefined" ? null : sessionStorage.getItem(key));
export function saveToken(key: string, token: string | null) {
  if (token) sessionStorage.setItem(key, token);
  else sessionStorage.removeItem(key);
}

export async function call<T>(path: string, init: RequestInit = {}, token?: string | null): Promise<T> {
  const headers: Record<string, string> = { "Content-Type": "application/json" };
  if (token) headers.Authorization = `Bearer ${token}`;
  let resp: Response;
  try {
    resp = await fetch(`${API_BASE_URL}${/^\/(intel|profiles)\//.test(path) ? "" : "/catalogue"}${path}`, { ...init, headers });
  } catch {
    throw new Error(`Could not reach the API at ${API_BASE_URL}.`);
  }
  const data = await resp.json().catch(() => ({}));
  if (!resp.ok) {
    const d = (data as { detail?: unknown }).detail;
    throw new Error(typeof d === "string" ? d : resp.status === 401 ? "Token is invalid or expired." : `Error ${resp.status}`);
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
