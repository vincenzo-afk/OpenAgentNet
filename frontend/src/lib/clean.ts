/**
 * Records come from hundreds of outside registries, and a publisher can put
 * anything in a "homepage" field. A `javascript:` or `data:` address there would
 * run in this site's name when clicked, so such addresses are emptied as the
 * answer is read, before any page can turn one into a link.
 */
const LINK_KEY = /(url|uri|href|link|homepage|website|repo|evidence)s?$/i;

const scheme = (v: string) =>
  v
    .slice(0, 60)
    // Browsers ignore spaces and control characters inside a scheme.
    .replace(/[\u0000-\u0020]/g, "")
    .toLowerCase();

export function unsafeLink(v: string) {
  return /^(javascript|vbscript|data|blob|file):/.test(scheme(v));
}

function reviver(key: string, value: unknown) {
  if (typeof value !== "string" || !value) return value;
  if (LINK_KEY.test(key)) return unsafeLink(value) ? "" : value;
  // Lists of links arrive with numbers for keys. Plain text may begin with "Data:", so only scripts count here.
  if (/^\d+$/.test(key) && /^(javascript|vbscript):\S/.test(scheme(value))) return "";
  return value;
}

export async function readJson<T>(resp: Response): Promise<T> {
  return JSON.parse(await resp.text(), reviver) as T;
}
