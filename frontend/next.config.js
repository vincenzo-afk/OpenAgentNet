// The browser may only talk to this site and to the API.
const api = [process.env.NEXT_PUBLIC_API_BASE_URL, process.env.API_BASE_URL || "http://localhost:8000/v1"]
  .filter(Boolean)
  .map((u) => new URL(u).origin);
const dev = process.env.NODE_ENV === "development";
// Signing in runs Clerk's code from the address written inside the public key, plus its checks against robots.
// Without a key none of this is allowed.
const clerkHost = Buffer.from((process.env.NEXT_PUBLIC_CLERK_PUBLISHABLE_KEY || "").split("_")[2] || "", "base64").toString().replace(/\$$/, "");
const clerk = /^[a-z0-9.-]+\.[a-z]+$/i.test(clerkHost);
const robots = "https://challenges.cloudflare.com https://*.protect.clerk.com";
const policy = [
  "default-src 'self'",
  // Next.js starts each page with small inline scripts; the fast-refresh code of `next dev` also needs eval.
  `script-src 'self' 'unsafe-inline'${dev ? " 'unsafe-eval'" : ""}${clerk ? ` https://${clerkHost} ${robots}` : ""}`,
  "style-src 'self' 'unsafe-inline'",
  "img-src 'self' data: https:", // publisher logos come from many hosts
  "font-src 'self' data:",
  `connect-src ${[...new Set(["'self'", ...api, ...(dev ? ["ws:"] : []), ...(clerk ? [`https://${clerkHost}`, "https://*.protect.clerk.com:*"] : [])])].join(" ")}`,
  `worker-src 'self'${clerk ? " blob:" : ""}`,
  "manifest-src 'self'",
  "object-src 'none'",
  `frame-src ${clerk ? robots : "'none'"}`,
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
  redirects: async () => [
    // The address from before the project was renamed. What a browser kept there (saved lists, messages) stays reachable.
    {
      source: "/:path((?!api/|_next/|saved|chat|sw\\.js).*)",
      has: [{ type: "host", value: "openagentnet.vercel.app" }],
      destination: "https://interagentprotocol.vercel.app/:path",
      permanent: false,
    },
    { source: "/people", destination: "/published", permanent: true },
  ],
  headers: async () => [{ source: "/:path*", headers: securityHeaders }],
  env: {
    // Backend base URL (defaults to the local dev stack).
    API_BASE_URL: process.env.API_BASE_URL || "http://localhost:8000/v1",
  },
};

module.exports = nextConfig;
