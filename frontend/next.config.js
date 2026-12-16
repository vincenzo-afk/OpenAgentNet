/** @type {import('next').NextConfig} */
const nextConfig = {
  // Standalone output copies node_modules via symlinks, which Windows only allows
  // with Developer Mode or admin rights; there, `next build` failed at that last
  // step. Keep it everywhere else (Linux, CI, containers); on Windows use `next start`.
  output: process.platform === "win32" && !process.env.NEXT_STANDALONE ? undefined : "standalone",
  poweredByHeader: false,
  env: {
    // Backend base URL (defaults to the local dev stack).
    API_BASE_URL: process.env.API_BASE_URL || "http://localhost:8000/v1",
  },
};

module.exports = nextConfig;
