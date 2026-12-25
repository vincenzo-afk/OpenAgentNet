/** Client for the Model Arena: published benchmark results. null means "not found", undefined "API unreachable". */
import { CATALOGUE_API } from "@/lib/catalogue";
import { readJson } from "@/lib/clean";
import { qs, type Paged, type Search } from "@/lib/intel";

/** Per filter, how many models each option would leave. */
export type OptionCounts = Record<string, Record<string, number>>;

export type TierId = "independent" | "collected" | "community" | "official" | "estimated";
export interface ModelCard {
  slug: string;
  name: string;
  maker: string | null;
  open: boolean | null;
  released: string | null;
  params_b: number | null;
  price: { input: number; output: number; source: string; url: string; at: string | null } | null;
  tracks: number;
  results: number;
  license: string | null;
  context: number | null;
  vram_gb: number | null;
}
/** What the catalogue knows a model can do. Null means that nobody stated it, not that it cannot. */
export interface Abilities {
  modalities: string[] | null;
  tools: true | null;
  hardware: string[] | null;
  formats: string[] | null;
}
export interface Track {
  id: string;
  benchmark: string;
  source: string;
  metric: string;
  unit: string;
  tier: TierId;
  tier_name: string;
  better: "high" | "low";
  note: string;
  ranked: boolean;
  name: string;
  source_name: string;
  source_url: string;
  license: string | null;
  models: number;
  results: number;
  read_at: string | null;
}
export interface Row {
  rank: number | null;
  name: string;
  score: number;
  lo?: number;
  hi?: number;
  date?: string;
  url?: string;
  origin?: string;
  setup?: Record<string, string | number>;
  cost?: number;
  latency?: number;
  notes?: string;
  votes?: number;
  trained_on_test?: boolean;
  tier: TierId;
  percentile?: number | null;
}
export type FullRow = Row & { model: ModelCard };
export interface Speed {
  hardware: string;
  unit: string;
  rate: number;
  first_ms: number | null;
  memory_gb: number | null;
  setup: Record<string, string>;
  url: string;
}
export interface Overview {
  counts: { models: number; results: number; benchmarks: number; speeds: number; sources: number; categories: number; tiers: Record<TierId, number> };
  categories: {
    slug: string;
    name: string;
    family: string;
    about: string;
    benchmarks: number;
    models: number;
    status: Status;
    top: { slug: string; name: string; maker: string | null; score: number; unit: string }[];
  }[];
  tiers: { slug: TierId; name: string; about: string }[];
  sources: { slug: string; name: string; url: string; license: string | null; about: string; results: number; read_at: string | null; error: boolean }[];
}
export type Status = "ranked" | "results" | "not-evaluated";
export interface Ranking extends Paged<{ rank: number; score: number; unit: string; model: ModelCard; results: Record<string, Row> }> {
  category: { slug: string; name: string; family: string; about: string };
  status: Status;
  method: string;
  core: Track[];
  makers: string[];
  counts?: OptionCounts;
  tracks: (Track & { top: FullRow[] })[];
}
export interface BenchmarkCard {
  slug: string;
  name: string;
  categories: string[];
  about: string;
  size: number | null;
  released: string | null;
  license: string | null;
  models: number;
  results: number;
  tiers: TierId[];
  metric: string | null;
  status: "evaluated" | "not-evaluated";
}
export interface BenchmarkPage extends Paged<FullRow> {
  benchmark: BenchmarkCard & {
    site: string | null;
    paper: string | null;
    paper_title: string | null;
    repo: string | null;
    dataset: string | null;
    limits: string | null;
    checked_at: string;
  };
  tracks: Track[];
  track: string | null;
  makers: string[];
  counts?: OptionCounts;
  has_costs: boolean;
  wheel?: WheelData | null;
  climb?: Climb | null;
}
/** Scores from 0 to 100 around a wheel. A series without a slug is the middle of all models. */
export interface WheelData {
  id: string;
  name: string;
  note: string;
  spokes: { name: string; href?: string }[];
  series: { slug: string | null; name: string; values: (number | null)[] }[];
}
/** The results that were the best so far in one benchmark. */
export interface Climb {
  benchmark: string;
  track: string;
  name: string;
  source: string;
  models: number;
  until: string;
  family: string;
  human: { score: number; url: string } | null;
  points: { date: string; score: number; slug: string; name: string }[];
}
export interface Place {
  track: Track;
  categories: string[];
  best: Row;
  of: number;
  others: Row[];
  percentile: number | null;
}
export interface ModelPage extends ModelCard, Abilities {
  hf: string | null;
  catalogue: string | null;
  access: string | null;
  paper: { title: string | null; url: string | null } | null;
  categories: string[];
  standing: Place[];
  strengths: string[];
  weaknesses: string[];
  missing: string[];
  wheels?: WheelData[];
  speeds: Speed[];
  history: (Row & { benchmark: string; unit: string; gone_at: string })[];
}
export interface Comparison {
  models: (ModelCard & Abilities & { leads: number; hf: string | null })[];
  rows: { track: Track; categories: string[]; shared: number; leader: string | null; close: boolean; results: Record<string, Row> }[];
  shared: number;
  profile: { category: string; tests: number; places: Record<string, number> }[];
  wheels?: WheelData[];
  speeds: { setup: string; results: Record<string, Speed> }[];
}
export interface Costs {
  track: Track;
  points: { slug: string; name: string; maker: string | null; score: number; cost: number; frontier: boolean }[];
  measured: boolean;
  left_out: number;
  axis: string;
}

async function get<T>(path: string): Promise<T | null | undefined> {
  try {
    const resp = await fetch(`${CATALOGUE_API}/arena${path}`, { next: { revalidate: 300 } });
    if (resp.status === 404) return null;
    if (!resp.ok) return undefined;
    return await readJson<T>(resp);
  } catch {
    return undefined;
  }
}

/** The filters on models that every list understands. */
export const FILTERS = ["q", "maker", "access", "max_price", "since", "max_params", "max_vram", "min_context", "takes", "terms"];
const e = encodeURIComponent;

export const getArena = () => get<Overview>("");
export const getRanking = (category: string, p: Search) => get<Ranking>(`/categories/${e(category)}${qs(p, [...FILTERS, "value", "page"])}`);
export const getBenchmarks = (p: Search) => get<Paged<BenchmarkCard>>(`/benchmarks${qs(p, ["q", "category", "tier", "sort", "page"])}`);
export const getBenchmark = (slug: string, p: Search) => get<BenchmarkPage>(`/benchmarks/${e(slug)}${qs(p, [...FILTERS, "track", "every", "page"])}`);
export const getModels = (p: Search, extra: Record<string, number> = {}) =>
  get<Paged<ModelCard & { categories: string[] }> & { makers: string[]; counts?: OptionCounts }>(`/models${qs(p, [...FILTERS, "category", "sort", "page"], extra)}`);
export const getModel = (slug: string) => get<ModelPage>(`/models/${e(slug)}`);
export const compareModels = (ids: string[]) => get<Comparison>(`/compare?ids=${e(ids.join(","))}`);
export const getCosts = (track: string) => get<Costs>(`/costs/${e(track)}`);
export const getProgress = () => get<{ items: Climb[] }>("/progress");
export const getSpeed = (p: Search) =>
  get<Paged<Speed & { model: ModelCard }> & { hardware: string | null; choices: string[]; precisions: string[] }>(`/speed${qs(p, ["unit", "hardware", "precision", "q", "page"])}`);
export const getArenaSlugs = () => get<{ models: string[]; benchmarks: string[]; categories: string[] }>("/slugs");
export const findModel = (hf: string) => get<{ slug: string | null }>(`/lookup?hf=${e(hf)}`);

/** A number as its source gives it, with its unit. */
export function score(value: number, unit: string): string {
  const n = value.toLocaleString("en-GB", { maximumFractionDigits: Math.abs(value) >= 1000 ? 0 : Math.abs(value) >= 10 ? 1 : 3 });
  if (unit === "%") return `${n}%`;
  if (unit === "US$") return `$${n}`;
  return unit === "points" || unit === "percentile" || unit === "score" || unit === "error" || unit === "distance" ? n : `${n} ${unit}`;
}
export const money = (v: number) => `$${v.toLocaleString("en-GB", { maximumSignificantDigits: 3 })}`;
export const compareHref = (ids: string[]) => `/compare/models${ids.length ? `?ids=${ids.map(e).join(",")}` : ""}`;
