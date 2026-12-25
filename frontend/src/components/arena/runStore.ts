import type { Run } from "@/lib/evaluate";

const KEY = "oan.arena.runs.v1", MOST = 50;

/** Kept in this browser only. */
export function loadRuns(): Run[] {
  try {
    const all = JSON.parse(localStorage.getItem(KEY) || "[]");
    return Array.isArray(all) ? all.filter((r) => r && typeof r.id === "string" && Array.isArray(r.models) && Array.isArray(r.cells) && Array.isArray(r.totals) && Array.isArray(r.questions) && r.settings) : [];
  } catch {
    return [];
  }
}
export function saveRuns(runs: Run[]) {
  try {
    localStorage.setItem(KEY, JSON.stringify(runs.slice(0, MOST)));
  } catch {
    throw new Error("This browser has no room left. Delete an older run, or download this one instead.");
  }
}
export function download(name: string, text: string, type: string) {
  const url = URL.createObjectURL(new Blob([text], { type })), a = document.createElement("a");
  a.href = url;
  a.download = name;
  a.click();
  URL.revokeObjectURL(url);
}
