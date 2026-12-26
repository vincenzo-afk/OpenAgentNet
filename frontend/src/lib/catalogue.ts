/**
 * Universal AI catalogue client. Server-safe: pages render on the server so
 * categories and resources are crawlable, and fall back to an "unavailable"
 * state instead of failing the build when the API is down.
 */

import { readJson } from "@/lib/clean";

export const CATALOGUE_API =
  process.env.API_BASE_URL || process.env.NEXT_PUBLIC_API_BASE_URL || "http://localhost:8000/v1";

export const SITE_URL = (process.env.NEXT_PUBLIC_SITE_URL || "http://localhost:3000").replace(/\/$/, "");

export interface Facet {
  key: string;
  label: string;
  type: "enum" | "multi" | "bool" | "range";
  options?: string[];
  unit?: string;
}

export interface CategorySummary {
  slug: string;
  name: string;
  description: string;
  group: string;
  count: number;
  subcategories: { slug: string; name: string }[];
}

export interface CategoryDetail extends CategorySummary {
  facets: Facet[];
}

export interface ResourceCard {
  slug: string;
  name: string;
  resource_type: string;
  categories: string[];
  subcategories: string[];
  summary: string;
  publisher: string | null;
  license: string | null;
  license_class: string;
  pricing: string;
  maintenance_status: string;
  information_status: string;
  source: string;
  tags: string[];
  attributes: Record<string, unknown>;
  website_url: string | null;
  repo_url: string | null;
  popularity: number;
  logo_url: string | null;
  verified_checks: number;
  network_agent_id: string | null;
  updated_at: string | null;
}

export interface VerificationCheck {
  key: string;
  label: string;
  passed: boolean;
  checked_at: string | null;
  note: string | null;
}

export interface ResourceDetail extends ResourceCard {
  id: string;
  description: string | null;
  docs_url: string | null;
  api_url: string | null;
  download_url: string | null;
  package: Record<string, string>;
  install: string | null;
  version: string | null;
  source_id: string | null;
  source_url: string | null;
  verification: { passed: number; total: number; checks: VerificationCheck[] };
  released_at: string | null;
  created_at: string | null;
  last_checked_at: string | null;
  relations: {
    relation: string;
    direction: "in" | "out";
    evidence_url: string | null;
    source: string;
    resource: { slug: string; name: string; resource_type: string };
  }[];
  sources: { source: string; source_id: string; source_url: string | null; fetched_at: string | null }[];
  alternatives: ResourceCard[];
  works_with: ResourceCard[];
  versions: { version: string; source: string; seen_at: string | null }[];
  releases: { id: string; tag: string; kind: string; flags: string[]; published_at: string | null; url: string | null }[];
}

export interface SearchResult {
  query: {
    text: string;
    category: string | null;
    filters: Record<string, (string | boolean)[]>;
    ranges: Record<string, [number | null, number | null]>;
  };
  relaxed: boolean;
  exact_total?: number;
  total: number;
  /** How many of them filters can be used on, when that is not all. */
  with_filters?: number;
  page: number;
  per_page: number;
  pages: number;
  items: ResourceCard[];
  subcategories?: Record<string, number>;
  facets?: Record<string, Record<string, number>>;
}

/**
 * `null` means the API answered 404 (the thing does not exist); `undefined`
 * means the API could not be reached, so pages show "unavailable" instead of
 * a 404 that would make search engines drop them during an outage.
 */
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

/** When the sources were last read, and how much was new within a day. */
export type News = { updated_at: string | null; today: number };

export const getCategories = () =>
  get<{ categories: CategorySummary[]; total_resources: number; news?: News | null }>("/catalogue/categories");
export const getCategory = (slug: string) => get<CategoryDetail>(`/catalogue/categories/${encodeURIComponent(slug)}`);
export const getResource = (slug: string) => get<ResourceDetail>(`/catalogue/resources/${encodeURIComponent(slug)}`);
export const getSitemap = () =>
  get<{ resources: { slug: string; updated_at: string | null }[]; categories: string[] }>("/catalogue/sitemap", 3600);

export type Params = Record<string, string | string[] | undefined>;

/** Forward only the search parameters the API understands. */
export function searchQuery(params: Params, extra: Record<string, string> = {}): string {
  const qs = new URLSearchParams();
  for (const [key, value] of Object.entries(params)) {
    if (!(["q", "sort", "page", "subcategory", "understand"].includes(key) || /^(f|min|max)\./.test(key))) continue;
    for (const v of Array.isArray(value) ? value : value ? [value] : []) qs.append(key, v);
  }
  for (const [k, v] of Object.entries(extra)) qs.set(k, v);
  return qs.toString();
}

export const searchResources = (params: Params, extra: Record<string, string> = {}) =>
  get<SearchResult>(`/catalogue/resources?${searchQuery(params, extra)}`, 60);

/** API paths for an endless list: the saved results, and the batches gathered after them. */
export function endlessPaths(params: Params, extra: Record<string, string> = {}): { more: string; live: string; key: string } {
  const saved = new URLSearchParams(searchQuery(params, extra));
  saved.delete("page");
  const live = new URLSearchParams(saved);
  for (const k of ["sort", "understand", "facets"]) live.delete(k);
  saved.delete("facets");
  return { more: `/catalogue/resources?${saved}`, live: `/catalogue/live?${live}`, key: saved.toString() };
}

/** URL with one facet value toggled; filters stay shareable plain links. */
export function toggleHref(base: string, params: Params, key: string, value: string): string {
  const qs = new URLSearchParams(searchQuery(params));
  const values = qs.getAll(key);
  qs.delete(key);
  qs.delete("page");
  const next = values.includes(value) ? values.filter((v) => v !== value) : [...values, value];
  next.forEach((v) => qs.append(key, v));
  const s = qs.toString();
  return s ? `${base}?${s}` : base;
}

export function pageHref(base: string, params: Params, page: number): string {
  const qs = new URLSearchParams(searchQuery(params));
  if (page > 1) qs.set("page", String(page));
  else qs.delete("page");
  const s = qs.toString();
  return s ? `${base}?${s}` : base;
}

export const LABELS: Record<string, string> = {
  "open-source": "Open source",
  "open-weight": "Open weights",
  "source-available": "Source available",
  proprietary: "Proprietary",
  unknown: "Unknown",
  official: "Official information",
  extracted: "Extracted automatically",
  community: "Community submitted",
  verified: "Verified by InterAgent Protocol",
  unverified: "Unverified",
  typescript: "TypeScript",
  javascript: "JavaScript",
  nodejs: "Node.js",
  csharp: "C#",
  cpp: "C++",
  php: "PHP",
  macos: "macOS",
  ios: "iOS",
  n8n: "n8n",
  npm: "npm",
  pypi: "PyPI",
  crewai: "CrewAI",
  langchain: "LangChain",
};

const ACRONYMS = /\b(ai|api|cli|cpu|gpu|http|ide|json|llm|mcp|npu|ocr|rag|sdk|sql|sse|ui|url)(s?)\b/gi;

export const label = (v: string) =>
  LABELS[v] || v.replace(/[-_]/g, " ").replace(ACRONYMS, (_, word: string, s: string) => word.toUpperCase() + s.toLowerCase());

/** A label that stands on its own, such as a filter option: starts with a capital. */
export const heading = (v: string) => LABELS[v] || label(v).replace(/^\p{Ll}/u, (c) => c.toUpperCase());

export function formatCount(n: number): string {
  if (n >= 1_000_000_000) return `${(n / 1_000_000_000).toFixed(1).replace(/\.0$/, "")}B`;
  if (n >= 1_000_000) return `${(n / 1_000_000).toFixed(1).replace(/\.0$/, "")}M`;
  if (n >= 1_000) return `${(n / 1_000).toFixed(1).replace(/\.0$/, "")}k`;
  return String(n);
}

export interface CompareResult {
  resources: ResourceCard[];
  missing: string[];
  rows: { key: string; label: string; values: unknown[]; differs: boolean }[];
}

export interface HardwareMatch {
  usable_memory_gb: number;
  max_parameters_b: number;
  assumptions: string;
  items: (ResourceCard & { estimate: { q4_gb: number; q8_gb: number; fp16_gb: number; best_fit: "fp16" | "q8" | "q4" | null } })[];
  shared_memory_gb?: number;
  /** Too large for the card alone; part of the model stays in system RAM. */
  with_ram?: HardwareMatch["items"];
}

export interface CollectionSummary {
  slug: string;
  title: string;
  summary: string;
  size: number;
  curator?: string;
}

export const compareResources = (slugs: string[]) =>
  get<CompareResult>(`/catalogue/compare?slugs=${encodeURIComponent(slugs.join(","))}`, 300);
export const hardwareMatch = (qs: URLSearchParams) => get<HardwareMatch>(`/catalogue/hardware-match?${qs}`, 300);
export const getCollections = () => get<{ collections: CollectionSummary[] }>("/catalogue/collections", 600);
export const getCollection = (slug: string) =>
  get<CollectionSummary & { items: ResourceCard[] }>(`/catalogue/collections/${encodeURIComponent(slug)}`, 600);

/** Plain-text value for a comparison cell. */
export function cell(v: unknown): string {
  if (v === null || v === undefined || v === "") return "—";
  if (typeof v === "boolean") return v ? "Yes" : "No";
  return label(String(v));
}

export interface Shelf {
  key: string;
  title: string;
  note?: string;
  category?: string;
  items: ResourceCard[];
}
export interface PublisherSummary {
  slug: string;
  name: string;
  count: number;
}
export interface PublisherDetail extends PublisherSummary {
  verified_listings: string[];
  categories: string[];
  last_updated: string | null;
  items: ResourceCard[];
}
export interface StackResult {
  goal: string;
  title: string;
  open_source: boolean;
  self_hosted: boolean;
  goals: Record<string, string>;
  layers: { key: string; label: string; category: string; why: string; items: ResourceCard[] }[];
}
export interface Quality {
  generated_at: string;
  resources: number;
  by_source: Record<string, number>;
  source_attribution_pct: number | null;
  license_identified_pct: number | null;
  metadata_completeness_pct: number | null;
  checked_last_30_days_pct: number | null;
  links: { checked: number; working: number; working_pct: number | null };
  duplicates: { merged_from_several_sources: number; names_listed_more_than_once: number };
  verification: { key: string; label: string; checked: number; passed: number }[];
  search_last_30_days: { searches: number; success_pct: number | null; click_through_pct: number | null };
  submissions: Record<string, number>;
  version_updates_last_30_days: number;
}

export const getHighlights = () => get<{ shelves: Shelf[] }>("/catalogue/highlights", 300);
export const getPublishers = () => get<{ publishers: PublisherSummary[] }>("/catalogue/publishers", 3600);
export const getPublisher = (slug: string) =>
  get<PublisherDetail>(`/catalogue/publishers/${encodeURIComponent(slug)}`, 600);
export const getStack = (qs: URLSearchParams) => get<StackResult>(`/catalogue/stack?${qs}`, 300);
export const getQuality = () => get<Quality>("/catalogue/quality", 600);

export const publisherSlug = (name: string) =>
  name
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "-")
    .replace(/^-+|-+$/g, "")
    .slice(0, 120);

export interface Graph {
  root: string;
  depth: number;
  truncated: boolean;
  nodes: { slug: string; name: string; resource_type: string; publisher: string | null; distance: number }[];
  edges: { from: string; to: string; relation: string; source: string; evidence_url: string | null }[];
}
export const getGraph = (slug: string, depth = 2) =>
  get<Graph>(`/catalogue/graph/${encodeURIComponent(slug)}?depth=${depth}`);
