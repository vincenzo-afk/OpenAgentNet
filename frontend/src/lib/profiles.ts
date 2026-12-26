import { CATALOGUE_API } from "@/lib/catalogue";
import { readJson } from "@/lib/clean";

export interface Entry {
  id: string;
  handle: string;
  by?: string;
  kind: string;
  name: string;
  summary: string;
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

/** What a link gives away about the thing behind it, to save typing. Nothing is fetched. */
export function guess(link: string): { name: string; kind?: string } | null {
  let u: URL;
  try {
    u = new URL(link);
  } catch {
    return null;
  }
  const host = u.hostname.replace(/^www\./, "");
  const parts = u.pathname.split("/").filter(Boolean).map((p) => {
    try {
      return decodeURIComponent(p);
    } catch {
      return p;
    }
  });
  const nice = (s = "") => s.replace(/\.git$/, "").replace(/[-_]+/g, " ").trim().replace(/^./, (c) => c.toUpperCase()).slice(0, 60);
  if (/^(github|gitlab|codeberg|bitbucket)\./.test(host) && parts.length >= 2) return { name: nice(parts[1]) };
  if (host === "huggingface.co" && parts.length >= 2) {
    const kind = { datasets: "datasets", spaces: "tools" }[parts[0]];
    return kind ? { name: nice(parts[2]), kind } : { name: nice(parts[1]), kind: "models" };
  }
  if (host === "npmjs.com" && parts[0] === "package") return { name: parts.slice(1).join("/").slice(0, 60), kind: "tools" };
  if (host === "pypi.org" && parts[0] === "project") return { name: parts[1] || "", kind: "tools" };
  if (/^(youtube\.com|youtu\.be|vimeo\.com)$/.test(host)) return { name: "", kind: "videos" };
  if (!parts.length) return { name: nice(host.split(".")[0]), kind: "websites" };
  return { name: nice(parts[parts.length - 1].replace(/\.\w{2,5}$/, "")) };
}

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
