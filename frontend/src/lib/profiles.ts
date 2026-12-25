import { CATALOGUE_API } from "@/lib/catalogue";
import { readJson } from "@/lib/clean";

export interface Entry {
  id: string;
  handle: string;
  by?: string;
  kind: string;
  name: string;
  summary: string;
  /** The full text: only on its own page and for its owner. In lists `more` says whether there is one. */
  details?: string;
  more?: boolean;
  url: string | null;
  repo: string | null;
  tags: string[];
  agent_id: string | null;
  created_at: string;
}
export interface Person {
  handle: string;
  name: string;
  bio: string;
  links: string[];
  interests: string[];
  created_at: string;
  entries?: number;
  /** Public key for messages; without one they cannot receive any. */
  chat_key?: string | null;
}
export interface Profile extends Person {
  items: Entry[];
  total?: number;
  hidden?: boolean;
}
export interface List<T> {
  items: T[];
  total: number;
  page: number;
  per_page: number;
  kinds?: Record<string, string>;
}

/** What a person can publish. The server has the same list (app/profiles/rules.py). */
export const KINDS: Record<string, string> = {
  projects: "Project",
  agents: "Agent",
  tools: "App",
  websites: "Website",
  "mcp-servers": "Connector",
  skills: "Skill",
  workflows: "Automation",
  prompts: "Prompt",
  models: "Model",
  datasets: "Dataset",
  articles: "Article",
  videos: "Video",
  other: "Other",
};
export const kindName = (k: string) => KINDS[k] || (k === "network-agent" ? "Network agent" : k);
export const hostOf = (url: string) => url.replace(/^https:\/\/(www\.)?/, "").replace(/\/$/, "");

/** Never cached: someone who just published expects to see it. `null` is "not found", `undefined` "no answer". */
async function get<T>(path: string): Promise<T | null | undefined> {
  try {
    const resp = await fetch(`${CATALOGUE_API}/profiles${path}`, { cache: "no-store" });
    if (resp.status === 404) return null;
    return resp.ok ? await readJson<T>(resp) : undefined;
  } catch {
    return undefined;
  }
}
export const getProfile = (handle: string) => get<Profile>(`/${encodeURIComponent(handle)}`);
export const getEntry = (id: string) => get<Entry>(`/entries/${encodeURIComponent(id)}`);
export const getEntries = (query = "") => get<List<Entry>>(`/entries${query}`);
