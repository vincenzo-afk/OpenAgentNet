import Link from "next/link";
import { KindIcon } from "@/components/site/KindIcon";
import { SaveButton } from "@/components/intel/Tracking";
import { CARD_FACTS, oneOf, plainValue } from "@/lib/plain";
import { formatCount, heading, label, type ResourceCard as Card } from "@/lib/catalogue";

const HIGHLIGHT_KEYS = ["functions", "tasks", "platform", "surfaces", "host", "hardware", "parameters_b"];

function highlight(attrs: Record<string, unknown>): string[] {
  const out: string[] = [];
  for (const key of HIGHLIGHT_KEYS) {
    const v = attrs[key];
    if (v === undefined || v === null) continue;
    if (key === "parameters_b") out.push(`Size: ${v} billion`);
    else if (key === "context_window") out.push(`Reads ${formatCount(Number(v))} tokens`);
    else if (Array.isArray(v)) out.push(...v.filter((x) => String(x) !== "other").slice(0, 2).map((x) => plainValue(key, String(x)) ?? heading(String(x))));
    if (out.length >= 3) break;
  }
  return out.slice(0, 3);
}

/** Name the popularity number by what the source actually counts. */
export function popularityText(r: Card): string | null {
  const stars = Number(r.attributes?.github_stars);
  const unit: Record<string, string> = {
    huggingface: "downloads",
    "huggingface-datasets": "downloads",
    npm: "downloads a month",
    "huggingface-spaces": "likes",
    gitlab: "GitLab stars",
    crates: "downloads in 90 days",
    "open-vsx": "downloads",
    apify: "users",
    smithery: "uses",
    "n8n-templates": "views",
    clawhub: "downloads",
    activepieces: "projects using it",
    "n8n-nodes": "downloads",
    nuget: "downloads",
    packagist: "installs",
    rubygems: "downloads",
    hex: "downloads",
    "docker-hub": "pulls",
    "artifact-hub": "stars",
    jetbrains: "downloads",
    wordpress: "active installs",
    "firefox-addons": "daily users",
    modelscope: "downloads",
    "modelscope-datasets": "downloads",
    zenodo: "downloads",
    "models-dev": "models",
    cline: "downloads",
    "home-assistant": "GitHub stars",
    "r-universe": "GitHub stars",
    terraform: "downloads",
    comfyui: "downloads",
    "agent-skills": "installs",
    "claude-plugins": "installs",
    "gemini-extensions": "GitHub stars",
    "github-mcp": "GitHub stars",
    "dify-plugins": "installs",
    zed: "downloads",
    virtuals: "jobs done",
    agentverse: "interactions",
    "8004scan": "reviews",
    "prompts-chat": "votes",
    "comfy-templates": "uses",
    "node-red": "downloads a week",
    "sd-webui": "GitHub stars",
    thunderbird: "daily users",
    "gnome-extensions": "downloads",
    homebrew: "installs a year",
    flathub: "installs last month",
    "epoch-ai": "citations",
    datacite: "citations",
    "show-hn": "points",
    "papers-with-code": "papers",
    elg: "views",
    "modelscope-agents": "downloads",
    "modelscope-skills": "downloads",
    "modelscope-studios": "likes",
    codabench: "participants",
    unraid: "pulls",
  };
  if (unit[r.source] && r.popularity > 0) return `${formatCount(r.popularity)} ${unit[r.source]}`;
  if (stars > 0) return `${formatCount(stars)} GitHub stars`;
  return null;
}

const SOURCES: Record<string, string> = {
  huggingface: "Hugging Face",
  "huggingface-trending": "Hugging Face",
  "huggingface-datasets": "Hugging Face",
  "huggingface-datasets-trending": "Hugging Face",
  "huggingface-spaces": "Hugging Face Spaces",
  github: "GitHub",
  "github-new": "GitHub",
  gitlab: "GitLab",
  "mcp-registry": "MCP Registry",
  "mcp-registry-recent": "MCP Registry",
  "n8n-templates": "n8n",
  "n8n-nodes": "n8n",
  apify: "Apify",
  clawhub: "ClawHub",
  activepieces: "Activepieces",
  nuget: "NuGet",
  packagist: "Packagist",
  rubygems: "RubyGems",
  hex: "Hex",
  "docker-hub": "Docker Hub",
  "artifact-hub": "Artifact Hub",
  jetbrains: "JetBrains Marketplace",
  wordpress: "WordPress",
  "firefox-addons": "Firefox Add-ons",
  modelscope: "ModelScope",
  "modelscope-datasets": "ModelScope",
  openrouter: "OpenRouter",
  zenodo: "Zenodo",
  "models-dev": "models.dev",
  cline: "Cline Marketplace",
  "home-assistant": "Home Assistant (HACS)",
  obsidian: "Obsidian",
  "conda-forge": "conda-forge",
  "r-universe": "R-universe",
  terraform: "Terraform Registry",
  comfyui: "ComfyUI Registry",
  "a2a-registry": "A2A Registry",
  virtuals: "Virtuals",
  agentverse: "Agentverse",
  "8004scan": "8004scan",
  lobehub: "LobeHub",
  "acp-registry": "ACP Registry",
  "agent-skills": "claude-plugins.dev",
  "claude-plugins": "claude-plugins.dev",
  "claude-official": "Claude plugins (Anthropic)",
  "gemini-extensions": "Gemini CLI extensions",
  "awesome-copilot": "Awesome Copilot",
  "github-mcp": "GitHub MCP Registry",
  zed: "Zed",
  "dify-plugins": "Dify Marketplace",
  "apis-guru": "APIs.guru",
  openml: "OpenML",
  "aws-open-data": "AWS Open Data",
  "lfai-landscape": "LF AI & Data Landscape",
  "cncf-landscape": "CNCF Landscape",
  "open-vsx": "Open VSX",
  crates: "crates.io",
  "prompts-chat": "prompts.chat",
  fabric: "Fabric",
  "awesome-lists": "Curated lists",
  "awesome-mcp": "Awesome MCP Servers",
  goose: "Goose",
  "comfy-templates": "ComfyUI templates",
  "activepieces-templates": "Activepieces",
  kestra: "Kestra",
  "azd-templates": "Azure app templates",
  composio: "Composio",
  "node-red": "Node-RED",
  "cursor-plugins": "Cursor",
  "sd-webui": "Stable Diffusion web UI",
  thunderbird: "Thunderbird Add-ons",
  melpa: "MELPA (Emacs)",
  joplin: "Joplin",
  logseq: "Logseq",
  "gnome-extensions": "GNOME Extensions",
  napari: "napari hub",
  "bio-tools": "bio.tools",
  homebrew: "Homebrew",
  appimage: "AppImage",
  truenas: "TrueNAS Apps",
  coolify: "Coolify",
  flathub: "Flathub",
  "f-droid": "F-Droid",
  "epoch-ai": "Epoch AI",
  "epoch-hardware": "Epoch AI",
  physionet: "PhysioNet",
  datacite: "DataCite",
  "show-hn": "Hacker News",
  "papers-with-code": "Papers with Code",
  elg: "European Language Grid",
  "modelscope-agents": "ModelScope",
  "modelscope-skills": "ModelScope",
  "modelscope-studios": "ModelScope",
  litellm: "LiteLLM",
  "models-dev-models": "models.dev",
  localai: "LocalAI",
  openmodeldb: "OpenModelDB",
  "piper-voices": "Piper",
  vosk: "Vosk",
  codabench: "Codabench",
  unraid: "Unraid Community Apps",
  joss: "Journal of Open Source Software",
  "research-software": "Research Software Directory",
  skypilot: "SkyPilot",
  editorial: "Our editors",
  community: "Community",
};

export function ResourceCard({ r }: { r: Card }) {
  const pop = popularityText(r);
  const facts = [
    ...(r.pricing !== "unknown" ? [CARD_FACTS[r.pricing] ?? heading(r.pricing)] : []),
    ...(r.license_class && r.license_class !== "unknown" ? [CARD_FACTS[r.license_class] ?? heading(r.license_class)] : []),
    ...highlight(r.attributes),
  ].slice(0, 4);
  return (
    <div className="s-res-wrap">
    <Link href={`/r/${r.slug}`} prefetch={false} className="s-res" data-hover>
      <div className="s-res-title">
        {/* The drawing of its kind shows until the logo arrives, and stays if it never does. */}
        <span className="s-res-logo" aria-hidden>
          <KindIcon kind={r.resource_type} />
          {r.logo_url && (
            // eslint-disable-next-line @next/next/no-img-element -- served by GitHub, never mirrored
            <img src={r.logo_url} alt="" width={40} height={40} loading="lazy" />
          )}
        </span>
        <div>
          <h3>{r.name}</h3>
          <p className="s-res-pub">
            {oneOf(r.resource_type)}
            {r.publisher && ` · ${r.publisher}`}
          </p>
        </div>
      </div>
      <p className="s-res-sum">{r.summary}</p>
      {(facts.length > 0 || r.maintenance_status === "archived" || r.network_agent_id) && (
        <div className="s-res-meta">
          {r.maintenance_status === "archived" && <span className="is-flag">No longer updated</span>}
          {r.network_agent_id && <span className="is-flag">Try it here</span>}
          {facts.map((c) => (
            <span key={c}>{c}</span>
          ))}
        </div>
      )}
      <div className="s-res-foot">
        <span>From {SOURCES[r.source] ?? label(r.source)}</span>
        {pop && <span>{pop}</span>}
      </div>
    </Link>
      <SaveButton mark kind="resource" slug={r.slug} title={r.name} category={r.resource_type} />
    </div>
  );
}

export function ResourceGrid({ items }: { items: Card[] }) {
  return (
    <div className="s-res-grid">
      {items.map((r) => (
        <ResourceCard key={r.slug} r={r} />
      ))}
    </div>
  );
}
