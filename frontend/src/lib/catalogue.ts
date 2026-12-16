/**
 * Universal AI catalogue client. Server-safe: pages render on the server so
 * categories and resources are crawlable, and fall back to an "unavailable"
 * state instead of failing the build when the API is down.
 */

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
}

export interface SearchResult {
  query: {
    text: string;
    category: string | null;
    filters: Record<string, (string | boolean)[]>;
    ranges: Record<string, [number | null, number | null]>;
  };
  relaxed: boolean;
  total: number;
  page: number;
  per_page: number;
  pages: number;
  items: ResourceCard[];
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
    return (await resp.json()) as T;
  } catch {
    return undefined;
  }
}

export const getCategories = () =>
  get<{ categories: CategorySummary[]; total_resources: number }>("/catalogue/categories");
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
  verified: "Verified by OpenAgentNet",
  unverified: "Unverified",
};

export const label = (v: string) => LABELS[v] || v.replace(/[-_]/g, " ");

export function formatCount(n: number): string {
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
  items: (ResourceCard & { estimate: { q4_gb: number; fp16_gb: number; fits_fp16: boolean } })[];
}

export interface CollectionSummary {
  slug: string;
  title: string;
  summary: string;
  size: number;
}

export const compareResources = (slugs: string[]) =>
  get<CompareResult>(`/catalogue/compare?slugs=${encodeURIComponent(slugs.join(","))}`, 300);
export const hardwareMatch = (qs: URLSearchParams) => get<HardwareMatch>(`/catalogue/hardware-match?${qs}`, 300);
export const getCollections = () => get<{ collections: CollectionSummary[] }>("/catalogue/collections", 3600);
export const getCollection = (slug: string) =>
  get<CollectionSummary & { items: ResourceCard[] }>(`/catalogue/collections/${encodeURIComponent(slug)}`, 600);

/** Plain-text value for a comparison cell. */
export function cell(v: unknown): string {
  if (v === null || v === undefined || v === "") return "—";
  if (typeof v === "boolean") return v ? "Yes" : "No";
  return label(String(v));
}
