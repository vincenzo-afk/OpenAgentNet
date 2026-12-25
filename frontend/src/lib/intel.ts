/**
 * Client for the ecosystem-intelligence API: papers, new-this-week, releases,
 * trends, prompts, hackathons and model history. Same contract as catalogue.ts:
 * null means "not found", undefined means "API unreachable".
 */
import { CATALOGUE_API, type ResourceCard } from "@/lib/catalogue";
import { readJson } from "@/lib/clean";

export type Search = Record<string, string | string[] | undefined>;

async function get<T>(path: string, revalidate = 300): Promise<T | null | undefined> {
  try {
    const resp = await fetch(`${CATALOGUE_API}${path}`, { next: { revalidate } });
    if (resp.status === 404) return null;
    if (!resp.ok) return undefined;
    return await readJson<T>(resp);
  } catch {
    return undefined;
  }
}

/** Forward only the listed query parameters (first value each) to the API. */
export function qs(params: Search, keys: string[], extra: Record<string, string | number | undefined> = {}) {
  const out = new URLSearchParams();
  for (const k of keys) {
    const v = params[k];
    const one = Array.isArray(v) ? v[0] : v;
    if (one) out.set(k, one);
  }
  for (const [k, v] of Object.entries(extra)) if (v !== undefined && v !== "") out.set(k, String(v));
  const s = out.toString();
  return s ? `?${s}` : "";
}

export const first = (v: string | string[] | undefined) => (Array.isArray(v) ? v[0] : v) || "";

export interface Paged<T> {
  items: T[];
  total: number;
  page: number;
  per_page: number;
}

export const pages = (p: Paged<unknown>) => Math.max(1, Math.ceil(p.total / p.per_page));

// ---------------------------------------------------------------- papers --
export interface PaperCard {
  slug: string;
  title: string;
  authors: string[];
  author_count: number;
  topics: string[];
  published_at: string | null;
  discovered_at: string | null;
  has_code: boolean;
  citation_count: number | null;
  venue: string | null;
  url: string;
  abstract: string;
}
export interface PaperDetail extends PaperCard {
  affiliations: string[];
  source_categories: string[];
  topic_names: Record<string, string>;
  paper_type: string;
  doi: string | null;
  arxiv_id: string | null;
  pdf_url: string | null;
  code_urls: string[];
  project_url: string | null;
  citation_source: string | null;
  source_updated_at: string | null;
  last_checked_at: string | null;
  source: string;
  resources: { slug: string; name: string; resource_type: string; evidence: string }[];
  by_same_authors: PaperCard[];
  later_on_same_topics: PaperCard[];
  scholar?: { url?: string; citations?: number; influential_citations?: number; reference_count?: number; checked_at?: string; not_found?: boolean } | null;
  references?: { title: string; year: number | null; arxiv_id: string | null; doi: string | null; slug: string | null }[];
  cited_by_tracked?: PaperCard[];
}
export type PaperList = Paged<PaperCard> & { topics: { slug: string; name: string }[] };

export const getPapers = (q: string) => get<PaperList>(`/intel/papers${q}`, 600);
export const getPaper = (slug: string) => get<PaperDetail>(`/intel/papers/${encodeURIComponent(slug)}`, 3600);

// ------------------------------------------------------------------ feed --
export type FeedItem = ResourceCard & {
  feed_kind: string;
  released_at: string | null;
  discovered_at: string | null;
  version_seen_at?: string;
  version?: string | null;
};
export type Feed = Paged<FeedItem | PaperCard | ReleaseRow> & {
  view: string;
  window: string;
  since: string;
  counts: { released: number; listed: number };
};
export const getFeed = (q: string) => get<Feed>(`/intel/new${q}`, 300);

// -------------------------------------------------------------- releases --
export interface ReleaseRow {
  id: string;
  tag: string;
  title: string | null;
  kind: string;
  source: string;
  url: string | null;
  flags: string[];
  published_at: string | null;
  discovered_at: string | null;
  previous_tag?: string;
  excerpt?: string;
  notes?: string | null;
  sections?: string[];
  resource?: { slug: string; name: string; resource_type: string; publisher: string | null };
}
export const getReleases = (q: string) => get<Paged<ReleaseRow> & { days: number }>(`/intel/releases${q}`, 600);
export const getRelease = (id: string) => get<ReleaseRow>(`/intel/releases/${encodeURIComponent(id)}`, 3600);
export const compareReleases = (a: string, b: string) =>
  get<{ older: ReleaseRow; newer: ReleaseRow; between: ReleaseRow[]; flags_since: string[] }>(
    `/intel/releases/compare?a=${encodeURIComponent(a)}&b=${encodeURIComponent(b)}`,
    3600,
  );

// ---------------------------------------------------------------- trends --
export interface Mover {
  slug: string;
  name: string;
  resource_type: string;
  publisher: string | null;
  from: number;
  to: number;
  change: number;
  change_pct: number;
  measured_from: string;
  measured_to: string;
}
export interface Trends {
  window_days: number;
  generated_at: string;
  metrics: Record<string, string>;
  coverage: { metric: string; resources: number; since: string | null }[];
  rising: Record<string, Mover[]>;
  falling: Record<string, Mover[]>;
  release_activity: { slug: string; name: string; resource_type: string; releases: number; previous_window: number }[];
  research_topics: { topic: string; name: string; papers: number; previous_window: number; change_pct: number | null }[];
  platform_engagement: { slug: string; name: string; resource_type: string; clicks: number; previous_window: number }[];
  losing_activity: { slug: string; name: string; resource_type: string; status: string; checked_at: string | null }[];
  hub_trending?: {
    slug: string;
    name: string;
    resource_type: string;
    publisher: string | null;
    score: number;
    read_on: string;
    likes: number | null;
    released_at: string | null;
  }[];
  breakout_repositories?: {
    slug: string;
    name: string;
    resource_type: string;
    summary: string;
    stars: number;
    age_days: number;
    stars_per_day: number;
    created_at: string;
  }[];
  emerging_model_families: { base_model: string; new_derivatives: number }[];
}
export const getTrends = (q: string) => get<Trends>(`/intel/trends${q}`, 1800);

// --------------------------------------------------------------- prompts --
export interface PromptCard {
  slug: string;
  title: string;
  description: string;
  category: string;
  category_name: string;
  tags: string[];
  variables: string[];
  output_format: string | null;
  complexity: string;
  language: string;
  author: string;
  license: string;
  version: number;
  forked_from: string | null;
  helpful: number;
  created_at: string;
  updated_at: string;
}
export interface PromptDetail extends PromptCard {
  content: string;
  stated_models: string[];
  example_input: string | null;
  example_output: string | null;
  usage: string | null;
  limitations: string | null;
  source_url: string | null;
  versions: { version: number; content: string; note: string | null; created_at: string }[];
  forks: PromptCard[];
}
export type PromptList = Paged<PromptCard> & { categories: { slug: string; name: string; count: number }[] };
export const getPrompts = (q: string) => get<PromptList>(`/intel/prompts${q}`, 300);
export const getPromptDiff = (slug: string, a: string, b: string) =>
  get<{
    slug: string;
    title: string;
    old: { version: number; created_at: string; note: string | null };
    new: { version: number; created_at: string; note: string | null };
    lines: { op: " " | "+" | "-"; text: string }[];
  }>(`/intel/prompts/${encodeURIComponent(slug)}/compare?a=${encodeURIComponent(a)}&b=${encodeURIComponent(b)}`, 300);
export const getPrompt = (slug: string) => get<PromptDetail>(`/intel/prompts/${encodeURIComponent(slug)}`, 300);

// ------------------------------------------------------------ hackathons --
export interface EventCard {
  slug: string;
  name: string;
  organizer: string;
  organizer_type: string | null;
  format: string;
  city: string | null;
  country: string | null;
  themes: string[];
  prize: string | null;
  starts_at: string | null;
  ends_at: string | null;
  registration_deadline: string | null;
  submission_deadline: string | null;
  phase: string;
  url: string;
  source: string;
}
export interface EventDetail extends EventCard {
  description: string;
  registration_url: string | null;
  technologies: string[];
  prize_usd: number | null;
  eligibility: string | null;
  team_size: string | null;
  students: boolean | null;
  individuals: boolean | null;
  beginner_friendly: boolean | null;
  free: boolean | null;
  details: Record<string, unknown>;
  discovered_at: string | null;
  updated_at: string | null;
  last_checked_at: string | null;
  changes?: { at: string; field: string; old: unknown; new: unknown }[];
  related: EventCard[];
}
export const getEvents = (q: string) => get<Paged<EventCard> & { view: string }>(`/intel/hackathons${q}`, 600);
export const getEvent = (slug: string) => get<EventDetail>(`/intel/hackathons/${encodeURIComponent(slug)}`, 600);

export interface ConferenceDeadline {
  kind: string;
  label: string;
  date: string;
  time: string;
  timezone: string;
  at: string | null;
}
export interface Conference {
  slug: string;
  name: string;
  full_name: string;
  url: string | null;
  city: string | null;
  country: string | null;
  dates: string | null;
  starts_on: string | null;
  deadlines: ConferenceDeadline[];
  next_deadline: ConferenceDeadline | null;
  topics: string[];
  note: string;
}
export const getConferences = (q: string) => get<Paged<Conference> & { view: string; sources: { name: string; url: string }[] }>(`/intel/conferences${q}`, 3600);

export const PHASE_TEXT: Record<string, string> = {
  upcoming: "Upcoming",
  "registration-open": "Registration open",
  running: "Running now",
  judging: "Submissions closed, judging",
  ended: "Ended",
  cancelled: "Cancelled",
  "dates-unknown": "Dates not published",
};

// --------------------------------------------------------- model history --
export interface FamilyEvent {
  date: string | null;
  kind: string;
  label: string;
  slug: string;
  name: string;
  publisher?: string | null;
  official: boolean;
  source: string;
}
export const getFamilies = (q: string) =>
  get<{
    items: { base_model: string; derivatives: number; first_derivative_at: string | null; latest_derivative_at: string | null }[];
  }>(`/intel/model-history${q}`, 1800);
export const getFamily = (base: string) =>
  get<{
    base_model: string;
    root: ResourceCard | null;
    events: FamilyEvent[];
    official_count: number;
    community_count: number;
    completeness: string;
  }>(`/intel/model-history/family?base=${encodeURIComponent(base)}`, 1800);

/** "3 h ago" for anything from the last two days, otherwise the date. Rendered on the server, refreshed with the page. */
export function ago(iso: string | null | undefined): string {
  if (!iso) return "date not stated";
  const min = Math.round((Date.now() - new Date(iso).getTime()) / 60000);
  if (min < 0 || min >= 48 * 60) return day(iso);
  if (min < 60) return `${Math.max(1, min)} min ago`;
  return `${Math.round(min / 60)} h ago`;
}

export function day(iso: string | null | undefined): string {
  if (!iso) return "date not stated";
  return new Date(iso).toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric", timeZone: "UTC" });
}

// ---------------------------------------------------------------- report --
export interface Report {
  period: string;
  since: string;
  until: string;
  released_by_type: { resource_type: string; count: number }[];
  papers: number;
  releases: number;
  most_popular_new: FeedItem[];
  breaking_releases: ReleaseRow[];
  security_releases: ReleaseRow[];
  papers_most_cited: PaperCard[];
  research_topics: Trends["research_topics"];
  release_activity: Trends["release_activity"];
  rising_stars: Mover[];
}
export const getReport = (period: string) => get<Report>(`/intel/report?period=${period === "month" ? "month" : "week"}`, 1800);
export const getResourceTrend = (slug: string) =>
  get<{ metrics: Record<string, string>; series: Record<string, { day: string; value: number }[]> }>(
    `/intel/trends/resource/${encodeURIComponent(slug)}`,
    3600,
  );

// ------------------------------------------------------------- pricing --
export interface PriceRow {
  model_id: string;
  name: string;
  hf_id: string | null;
  available: boolean;
  prompt_usd_per_mtok: number | null;
  completion_usd_per_mtok: number | null;
  context_length: number | null;
  at: string;
  source: string;
}
export const getPrices = (params: Search) =>
  get<{ items: PriceRow[]; total: number; source: string }>(`/intel/prices${qs(params, ["q", "sort"])}`, 3600);
export const getPriceChanges = () => get<{ items: PriceRow[] }>(`/intel/prices/changes`, 3600);
export const getPriceHistory = (id: string) =>
  get<{ model_id: string; history: PriceRow[] }>(`/intel/prices/model/${id}`, 3600);
export const getPricesForHf = (hf: string) =>
  get<{ hf_id: string; models: { model_id: string; history: PriceRow[] }[] }>(`/intel/prices/hf/${hf}`, 3600);
export const usd = (v: number | null) =>
  v === null ? "Varies" : v === 0 ? "Free" : `$${v < 0.01 ? v.toFixed(4) : v.toFixed(2)}`;

// -------------------------------------------------------- announcements --
export interface AnnouncementRow {
  publisher: string;
  title: string;
  url: string;
  kind?: "official" | "press" | "community";
  feed_url?: string;
  published_at: string | null;
  discovered_at: string;
}
export const getAnnouncements = (params: Search, kind?: string) =>
  get<{ items: AnnouncementRow[]; total: number; page: number; per_page: number; publishers: string[] }>(
    `/intel/announcements${qs(params, ["publisher", "q", "page"], { kind })}`,
    300,
  );

/** Newest first, with at most `max` per publisher, so one busy blog cannot fill a short list. */
export function varied<T extends { publisher: string }>(rows: T[], max = 2): T[] {
  const n: Record<string, number> = {};
  return rows.filter((r) => (n[r.publisher] = (n[r.publisher] ?? 0) + 1) <= max);
}

export type SecurityReport = {
  slug: string;
  name: string;
  flagged: number;
  checked: number;
  notice: string;
  checks: { key: string; state: "passed" | "failed" | "not checked"; note: string | null; checked_at: string | null }[];
};
export const getSecurityFlagged = () => get<{ items: SecurityReport[] }>(`/catalogue/security`, 900);
export const getSecurityReport = (slug: string) => get<SecurityReport>(`/catalogue/security/${encodeURIComponent(slug)}`, 900);

// ------------------------------------------------- free APIs and compute --
export interface FreeEntry {
  slug: string;
  name: string;
  provider: string;
  hub: "api" | "compute";
  summary: string;
  official_url: string;
  docs_url: string | null;
  pricing_url: string | null;
  signup_url: string | null;
  types: string[];
  type_labels: string[];
  access: string;
  access_label: string;
  is_free: boolean;
  free: string | null;
  limits: { label: string; value: string }[];
  hardware: string[];
  gpus: string[];
  cpu: string | null;
  memory: string | null;
  storage: string | null;
  runtime: string | null;
  frameworks: string[];
  models: string[];
  modality_labels: string[];
  /** What the same service does only for money. */
  paid_labels: string[];
  regions: string | null;
  india: boolean | null;
  eligibility: string | null;
  card: boolean | null;
  signup: boolean | null;
  status: string;
  status_label: string;
  note: string | null;
  tags: string[];
  sources: string[];
  verified: boolean;
  checked_at: string;
  check_due: boolean;
  young: boolean;
  free_gpu: boolean | null;
}
export interface FreeHub extends Paged<FreeEntry> {
  facets: Record<string, { value: string; label: string; count: number }[]>;
  questions: { value: string; label: string; count: number }[];
  summary: { all: number; lasting: number; verified: number; ended: number; checked_at: string | null };
}
export const FREE_BASE = { api: "/free-apis", compute: "/free-compute" } as const;
export const getFreeHub = (hub: "api" | "compute", query: string) => get<FreeHub>(`/intel/free/${hub}${query}`);
export const getFreeEntry = (slug: string) =>
  get<FreeEntry & { similar: FreeEntry[] }>(`/intel/free/entry/${encodeURIComponent(slug)}`);
export const searchFree = (q: string) =>
  get<{ items: FreeEntry[]; hubs: { hub: "api" | "compute"; count: number }[] }>(`/intel/free/search?q=${encodeURIComponent(q.slice(0, 200))}`);
export const getFreeSlugs = () => get<{ items: { slug: string; hub: "api" | "compute"; updated_at: string }[] }>("/intel/free", 3600);
