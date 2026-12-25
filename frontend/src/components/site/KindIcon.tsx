/** One small line drawing for each kind of thing, for entries whose maker has no logo. */
const PATHS: Record<string, string> = {
  agents: "M6 9h12v9H6zM12 9V5M9.5 13v1.5M14.5 13v1.5M3.5 12v3M20.5 12v3",
  tools: "M5 5h5v5H5zM14 5h5v5h-5zM5 14h5v5H5zM14 14h5v5h-5z",
  workflows: "M4 5h5v5H4zM15 14h5v5h-5zM9 7.5h5.5a3 3 0 0 1 3 3V14",
  plugins: "M5 9h4V7a2 2 0 1 1 4 0v2h4v4h1a2 2 0 1 1 0 4h-1v3H5z",
  "mcp-servers": "M9 4v5M15 4v5M6 9h12v2a6 6 0 0 1-12 0zM12 17v4",
  skills: "M12 4l2.3 5 5.2.6-3.9 3.6 1.1 5.3L12 15.8l-4.7 2.7 1.1-5.3-3.9-3.6 5.2-.6z",
  models: "M12 3l8 4.5v9L12 21l-8-4.5v-9zM4 7.5l8 4.5 8-4.5M12 12v9",
  voice: "M12 4a2.5 2.5 0 0 1 2.5 2.5v5a2.5 2.5 0 0 1-5 0v-5A2.5 2.5 0 0 1 12 4zM6 11.5a6 6 0 0 0 12 0M12 17.5V21",
  browsers: "M3.5 5h17v14h-17zM3.5 9h17M6.5 7h.01M9 7h.01",
  "coding-agents": "M8 7l-5 5 5 5M16 7l5 5-5 5M13.5 5l-3 14",
  "low-code": "M4 5h16v4H4zM4 13h7v6H4zM15 13h5v6h-5z",
  "local-inference": "M4 5h16v11H4zM2.5 19.5h19",
  frameworks: "M12 4l8 4-8 4-8-4zM4 12l8 4 8-4M4 16l8 4 8-4",
  sdks: "M5 4h4v16H5zM9 4h4v16H9zM14.5 5l3.8-1 3.2 14.5-3.8 1z",
  ui: "M4 5h16v14H4zM9 5v14M9 11h11",
  datasets: "M5 6.5c0-3.3 14-3.3 14 0s-14 3.3-14 0zM5 6.5v11c0 3.3 14 3.3 14 0v-11M5 12c0 3.3 14 3.3 14 0",
  providers: "M7 18a4.5 4.5 0 0 1-.4-9 5.5 5.5 0 0 1 10.6 1.2A4 4 0 0 1 17 18z",
};
const OTHER = "M12 4a8 8 0 1 1 0 16 8 8 0 0 1 0-16zM12 9v6M9 12h6";

export function KindIcon({ kind }: { kind: string }) {
  return (
    <svg viewBox="0 0 24 24" width="22" height="22" fill="none" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round" aria-hidden>
      <path d={PATHS[kind] ?? OTHER} />
    </svg>
  );
}
