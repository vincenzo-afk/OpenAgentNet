// The browser may only talk to this site and to the API.
const api = [process.env.NEXT_PUBLIC_API_BASE_URL, process.env.API_BASE_URL || "http://localhost:8000/v1"]
  .filter(Boolean)
  .map((u) => new URL(u).origin);
const dev = process.env.NODE_ENV === "development";
const policy = [
  "default-src 'self'",
  // Next.js starts each page with small inline scripts; the fast-refresh code of `next dev` also needs eval.
  `script-src 'self' 'unsafe-inline'${dev ? " 'unsafe-eval'" : ""}`,
  "style-src 'self' 'unsafe-inline'",
  "img-src 'self' data: https:", // publisher logos come from many hosts
  "font-src 'self' data:",
  `connect-src ${[...new Set(["'self'", ...api, ...(dev ? ["ws:"] : [])])].join(" ")}`,
  "worker-src 'self'",
  "manifest-src 'self'",
  "object-src 'none'",
  "frame-src 'none'",
  "frame-ancestors 'none'",
  "base-uri 'self'",
  "form-action 'self'",
].join("; ");
const securityHeaders = [
  { key: "Content-Security-Policy", value: policy },
  { key: "X-Frame-Options", value: "DENY" },
  { key: "X-Content-Type-Options", value: "nosniff" },
  { key: "Referrer-Policy", value: "strict-origin-when-cross-origin" },
  { key: "Permissions-Policy", value: "camera=(), microphone=(), geolocation=(), payment=(), usb=()" },
  { key: "Cross-Origin-Opener-Policy", value: "same-origin" },
  { key: "Strict-Transport-Security", value: "max-age=31536000" },
];

/** @type {import('next').NextConfig} */
const nextConfig = {
  // Standalone output copies node_modules via symlinks, which Windows only allows
  // with Developer Mode or admin rights; there, `next build` failed at that last
  // step. Keep it everywhere else (Linux, CI, containers); on Windows use `next start`.
  output: process.platform === "win32" && !process.env.NEXT_STANDALONE ? undefined : "standalone",
  poweredByHeader: false,
  redirects: async () => [{ source: "/people", destination: "/published", permanent: true }],
  headers: async () => [{ source: "/:path*", headers: securityHeaders }],
  env: {
    // Backend base URL (defaults to the local dev stack).
    API_BASE_URL: process.env.API_BASE_URL || "http://localhost:8000/v1",
  },
};

module.exports = nextConfig;
