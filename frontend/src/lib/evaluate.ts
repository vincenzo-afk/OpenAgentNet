/**
 * Scoring answers that people already have. Nothing here asks a model anything, and nothing leaves the browser:
 * a table with one row per question, the right answer, and one column of answers per model.
 */
export type Cell = boolean | null; // null: there was no answer, or nobody judged it yet
export interface Table { questions: string[]; expected: string[]; models: string[]; answers: string[][] }
export type Method = "exact" | "contains" | "number" | "words" | "pattern" | "json" | "schema" | "hand";
export interface Settings { method: Method; tolerance: number; schema: string }
export interface Total { model: string; right: number; judged: number; missing: number; share: number | null; low: number | null; high: number | null; words: number | null }
export interface Run { id: string; name: string; at: string; print: string; settings: Settings; questions: string[]; models: string[]; cells: Cell[][]; totals: Total[] }

export const METHODS: Record<Method, [string, string]> = {
  exact: ["Same", "The answer is the expected one. Capitals, spaces at the ends and a final full stop do not matter."],
  contains: ["Contains", "The expected text appears somewhere in the answer."],
  number: ["Number", "The last number in the answer is the expected one, within the tolerance."],
  words: ["Words", "At least half of the words agree (F1 of 0.5 or more). The average F1 is shown too."],
  pattern: ["Pattern", "The answer fits the expected value, read as a regular expression."],
  json: ["JSON", "Both hold the same data, whatever the order of the keys."],
  schema: ["Structure", "The answer is JSON that follows the schema below. No expected answers are needed."],
  hand: ["By hand", "You decide for each answer."],
};
const MAX_ROWS = 5000;

/** CSV as spreadsheets write it: quotes, doubled quotes and line breaks inside them. */
export function readCsv(text: string): string[][] {
  const rows: string[][] = [];
  const head = text.slice(0, text.search(/[\r\n]|$/));
  const comma = [",", ";", "\t"].sort((a, b) => head.split(b).length - head.split(a).length)[0];
  let row: string[] = [], cell = "", quoted = false;
  for (let i = 0; i < text.length; i++) {
    const c = text[i];
    if (quoted) {
      if (c !== '"') cell += c;
      else if (text[i + 1] === '"') cell += text[++i];
      else quoted = false;
    } else if (c === '"' && cell === "") quoted = true;
    else if (c === comma) row.push(cell), (cell = "");
    else if (c === "\n" || c === "\r") {
      if (c === "\r" && text[i + 1] === "\n") i++;
      rows.push([...row, cell]);
      (row = []), (cell = "");
    } else cell += c;
  }
  if (quoted) throw new Error("A quotation mark is never closed.");
  if (cell || row.length) rows.push([...row, cell]);
  return rows.filter((r) => r.some((x) => x.trim()));
}

const NAMES = { question: /^(question|prompt|input|task|id)$/i, expected: /^(expected|answer|reference|correct|target|solution)$/i };
const words = (v: unknown) => (v == null ? "" : typeof v === "string" ? v : JSON.stringify(v));

/** One column of questions, one of expected answers, and every other column is a model. */
export function readTable(text: string): Table {
  const raw = text.replace(/^\uFEFF/, "").trim();
  if (!raw) throw new Error("There is nothing to read.");
  let head: string[], body: string[][];
  if (raw[0] === "[" || raw[0] === "{") {
    let list: unknown;
    try {
      list = raw[0] === "[" ? JSON.parse(raw) : raw.split(/\r?\n/).filter((l) => l.trim()).map((l) => JSON.parse(l));
    } catch {
      throw new Error("This is not valid JSON. Use a list of objects, or one object per line.");
    }
    if (!Array.isArray(list) || !list.length || list.some((x) => typeof x !== "object" || x === null || Array.isArray(x))) throw new Error("The JSON has to be a list of objects.");
    const rows = list as Record<string, unknown>[];
    head = [...new Set(rows.flatMap((r) => Object.keys(r)))];
    body = rows.map((r) => head.map((h) => words(r[h])));
  } else {
    [head, ...body] = readCsv(raw);
    head = head.map((h) => h.trim());
  }
  if (!body.length) throw new Error("There are no rows below the column names.");
  if (body.length > MAX_ROWS) throw new Error(`At most ${MAX_ROWS.toLocaleString("en")} rows at a time.`);
  const ask = ["question", "prompt", "input", "task", "id"].map((n) => head.findIndex((h) => h.toLowerCase() === n)).find((i) => i >= 0) ?? -1;
  const want = head.findIndex((h) => NAMES.expected.test(h));
  const models = head.map((h, i) => [h, i] as const).filter(([h, i]) => h && i !== want && !NAMES.question.test(h) && i !== ask);
  if (!models.length) throw new Error("No column with answers found. Add one column for each model, with its name at the top.");
  if (new Set(models.map(([h]) => h)).size !== models.length) throw new Error("Two columns have the same name.");
  return {
    questions: body.map((r, n) => (ask < 0 ? "" : r[ask]?.trim()) || `Row ${n + 1}`), expected: body.map((r) => (want < 0 ? "" : (r[want] ?? ""))),
    models: models.map(([h]) => h), answers: models.map(([, i]) => body.map((r) => r[i] ?? "")),
  };
}

const plain = (s: string) => s.normalize("NFKC").trim().replace(/\s+/g, " ").replace(/\.$/, "").toLowerCase();
const tokens = (s: string) => plain(s).match(/[\p{L}\p{N}]+/gu) ?? [];
const lastNumber = (s: string) => {
  const all = s.replace(/(\d)[,\u00a0 ](?=\d{3}(\D|$))/g, "$1").match(/[-\u2212]?\d+(\.\d+)?(e[-+]?\d+)?/gi);
  return all ? Number(all[all.length - 1].replace("\u2212", "-")) : NaN;
};
/** Answers often put JSON between ``` marks. */
const readJson = (s: string): unknown => JSON.parse(s.trim().replace(/^```\w*\s*|\s*```$/g, ""));
const sorted = (v: unknown): unknown =>
  Array.isArray(v) ? v.map(sorted) : v && typeof v === "object" ? Object.fromEntries(Object.entries(v).sort(([a], [b]) => (a < b ? -1 : 1)).map(([k, x]) => [k, sorted(x)])) : v;

export function f1(expected: string, answer: string): number {
  const a = tokens(expected), b = tokens(answer), left = [...b];
  const same = a.filter((w) => left.includes(w) && (left.splice(left.indexOf(w), 1), true)).length;
  return same ? (2 * same) / (a.length + b.length) : 0;
}

type Schema = { type?: string | string[]; required?: string[]; properties?: Record<string, Schema>; items?: Schema; enum?: unknown[]; additionalProperties?: boolean; minimum?: number; maximum?: number };
const KNOWN = ["type", "required", "properties", "items", "enum", "additionalProperties", "minimum", "maximum", "title", "description", "$schema", "$id"];
/** Reads a schema and refuses what is not understood here, so that nothing passes only because it was skipped. */
export function readSchema(text: string): Schema {
  let s: Schema;
  try {
    s = JSON.parse(text);
  } catch {
    throw new Error("The schema is not valid JSON.");
  }
  const check = (x: Schema) => {
    if (!x || typeof x !== "object" || Array.isArray(x)) throw new Error("Every part of the schema has to be an object.");
    const odd = Object.keys(x).find((k) => !KNOWN.includes(k));
    if (odd) throw new Error(`“${odd}” is not supported in a schema here.`);
    Object.values(x.properties ?? {}).forEach(check);
    if (x.items) check(x.items);
  };
  check(s);
  return s;
}
const kind = (v: unknown) => (v === null ? "null" : Array.isArray(v) ? "array" : typeof v);
export function follows(v: unknown, s: Schema): boolean {
  if (s.type && ![s.type].flat().some((t) => t === kind(v) || (t === "integer" && Number.isInteger(v)))) return false;
  if (s.enum && !s.enum.some((x) => JSON.stringify(sorted(x)) === JSON.stringify(sorted(v)))) return false;
  if (typeof v === "number" && ((s.minimum !== undefined && v < s.minimum) || (s.maximum !== undefined && v > s.maximum))) return false;
  if (Array.isArray(v)) return !s.items || v.every((x) => follows(x, s.items!));
  if (kind(v) !== "object") return true;
  const o = v as Record<string, unknown>, known = s.properties ?? {};
  return (s.required ?? []).every((k) => Object.hasOwn(o, k)) && Object.entries(o).every(([k, x]) => (Object.hasOwn(known, k) ? follows(x, known[k]) : s.additionalProperties !== false));
}

export function judge(expected: string, answer: string, s: Settings, schema?: Schema): Cell {
  if (s.method === "hand" || !answer.trim()) return null;
  if (s.method !== "schema" && !expected.trim()) return null;
  switch (s.method) {
    case "exact":
      return plain(expected) === plain(answer);
    case "contains":
      return plain(answer).includes(plain(expected));
    case "number":
      return Math.abs(lastNumber(expected) - lastNumber(answer)) <= Math.abs(s.tolerance) + 1e-9;
    case "words":
      return f1(expected, answer) >= 0.5;
    case "pattern":
      return new RegExp(expected.trim(), "iu").test(answer);
    default:
      try {
        const got = readJson(answer);
        return s.method === "schema" ? follows(got, schema!) : JSON.stringify(sorted(got)) === JSON.stringify(sorted(readJson(expected)));
      } catch {
        return false;
      }
  }
}

/** The range the true share probably lies in (95%, Wilson). Few questions give a wide one. */
export function range(right: number, of: number): [number, number] | null {
  if (!of) return null;
  const z = 1.96, p = right / of, d = 1 + (z * z) / of, mid = p + (z * z) / (2 * of), half = z * Math.sqrt((p * (1 - p)) / of + (z * z) / (4 * of * of));
  return [Math.max(0, (mid - half) / d), Math.min(1, (mid + half) / d)];
}

export function cellsOf(t: Table, s: Settings): Cell[][] {
  const schema = s.method === "schema" ? readSchema(s.schema) : undefined;
  if (s.method !== "schema" && s.method !== "hand" && !t.expected.some((x) => x.trim())) throw new Error("This way of scoring needs a column named “expected” with the right answers.");
  if (s.method === "pattern")
    t.expected.forEach((x, i) => {
      try {
        new RegExp(x.trim(), "iu");
      } catch {
        throw new Error(`Row ${i + 1}: the expected value is not a valid regular expression.`);
      }
    });
  return t.answers.map((list) => list.map((a, i) => judge(t.expected[i], a, s, schema)));
}

export function totalsOf(t: Table, cells: Cell[][], s: Settings): Total[] {
  return t.models.map((model, m) => {
    const judged = cells[m].filter((c) => c !== null).length, right = cells[m].filter(Boolean).length, r = range(right, judged);
    const scored = t.answers[m].flatMap((a, i) => (a.trim() && t.expected[i].trim() ? [f1(t.expected[i], a)] : []));
    return {
      model, right, judged, missing: t.answers[m].filter((a) => !a.trim()).length, share: judged ? right / judged : null, low: r?.[0] ?? null, high: r?.[1] ?? null,
      words: s.method === "words" && scored.length ? scored.reduce((a, b) => a + b, 0) / scored.length : null,
    };
  });
}

/** The same questions and expected answers give the same print, so runs can be compared fairly. */
export function printOf(t: Pick<Table, "questions" | "expected">): string {
  let a = 0x811c9dc5, b = 0x1000193;
  for (const c of JSON.stringify([t.questions, t.expected])) {
    a = Math.imul(a ^ c.codePointAt(0)!, 0x01000193) >>> 0;
    b = Math.imul(b + c.codePointAt(0)!, 0x85ebca6b) >>> 0;
  }
  return a.toString(16).padStart(8, "0") + b.toString(16).padStart(8, "0");
}
export const comparable = (a: Run, b: Run) => a.print === b.print && JSON.stringify(a.settings) === JSON.stringify(b.settings);

/** What became worse and better between two runs with the same questions, for models that are in both. */
export function difference(before: Run, after: Run) {
  return after.models.flatMap((model, m) => {
    const old = before.models.indexOf(model);
    if (old < 0) return [];
    const pick = (was: boolean) => after.questions.filter((_, i) => before.cells[old][i] === was && after.cells[m][i] === !was);
    return [{ model, worse: pick(true), better: pick(false) }];
  });
}

const cell = (v: string | number) => {
  const s = typeof v === "string" && /^[=+\-@\t\r]/.test(v) ? `'${v}` : String(v); // a spreadsheet would run it
  return /[",\r\n]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s;
};
export function toCsv(r: Run): string {
  const say = (c: Cell) => (c === null ? "NOT EVALUATED" : c ? "right" : "wrong");
  return [["question", ...r.models], ...r.questions.map((q, i) => [q, ...r.cells.map((c) => say(c[i]))])].map((row) => row.map(cell).join(",")).join("\r\n");
}
