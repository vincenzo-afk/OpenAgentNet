/**
 * The words people see for the words the catalogue uses. The API keeps its own
 * names; everything here is display only, and a page that shows a plain name
 * keeps the technical one next to it or under "Technical details".
 */

export interface Topic {
  name: string;
  body: string;
  /** What people in the field call it, shown small beside the plain name when it differs. */
  tech?: string;
  /** Mostly of use to people who write software. */
  builders?: true;
}

export const TOPICS: Record<string, Topic> = {
  agents: { name: "AI agents", body: "Helpers that carry out a task for you, step by step." },
  tools: { name: "AI apps", tech: "AI tools", body: "Ready-to-use services for images, video, sound, documents and search." },
  workflows: { name: "Ready-made automations", tech: "Workflows", body: "Recipes that do repetitive work, such as sorting email or filling in a sheet." },
  plugins: { name: "Add-ons", tech: "Plugins & extensions", body: "Add AI to the browser, editor or app you already use." },
  "mcp-servers": { name: "App connectors", tech: "MCP servers", body: "Let an AI assistant use your other apps, files and services." },
  skills: { name: "Skills for assistants", tech: "Agent skills", body: "Extra know-how you can give to an AI assistant." },
  models: { name: "AI models", body: "The engines behind AI apps: for writing, pictures, sound and more." },
  voice: { name: "Speech and voice", tech: "Speech & voice", body: "Turn speech into text, read text aloud or talk to an AI." },
  browsers: { name: "AI for web browsing", tech: "AI browsers", body: "Browsers and helpers that search, click and fill in pages for you." },
  "coding-agents": { name: "Coding assistants", tech: "Coding agents", body: "AI that writes, explains and fixes code." },
  "low-code": { name: "Build without code", tech: "Low-code platforms", body: "Make your own chatbot or AI app by dragging and clicking." },
  "local-inference": { name: "Run AI on your computer", tech: "Local inference", body: "Apps that run AI on your own machine, so your data stays with you." },

  frameworks: { name: "Agent building kits", tech: "Agent frameworks", body: "Code kits for making your own AI agents.", builders: true },
  sdks: { name: "Agent code libraries", tech: "Agent SDKs", body: "Libraries for adding agents to software you write.", builders: true },
  orchestration: { name: "Teamwork for agents", tech: "Orchestration", body: "Make several agents and tools work together reliably.", builders: true },
  integrations: { name: "Business system links", tech: "Integration platforms", body: "Connect AI to databases, company software and online services.", builders: true },
  ui: { name: "Chat screens and parts", tech: "UI components", body: "Ready-made screens and pieces for AI apps.", builders: true },
  rag: { name: "Answers from documents", tech: "RAG", body: "Let an AI look things up in your own files before it answers.", builders: true },
  memory: { name: "Memory for AI", tech: "Memory systems", body: "Help an AI remember earlier conversations and facts.", builders: true },
  "vector-databases": { name: "Search by meaning", tech: "Vector databases", body: "Databases that find similar things, not only the same words.", builders: true },
  datasets: { name: "Data collections", tech: "Datasets", body: "Text, pictures, sound and code for teaching and testing AI.", builders: true },
  research: { name: "Research projects", tech: "Research", body: "Papers and the code that goes with them.", builders: true },
  evaluation: { name: "Tests and scores", tech: "Evaluation & benchmarks", body: "Measure how well a model or agent does its job.", builders: true },
  observability: { name: "Watching AI at work", tech: "Observability", body: "See what an AI app did, what it cost and where it failed.", builders: true },
  security: { name: "Safety and protection", tech: "Security & guardrails", body: "Test AI apps for weak spots and keep them within limits.", builders: true },
  providers: { name: "Hosted AI services", tech: "Model providers", body: "Companies that run AI models for you online.", builders: true },
  compute: { name: "Rented computing power", tech: "GPU & compute", body: "Powerful machines for training or running AI, by the hour.", builders: true },
  tooling: { name: "Model training tools", tech: "Tooling", body: "Train, adjust, shrink and publish AI models.", builders: true },
  "skill-packaging": { name: "Sharing skills", tech: "Skill packaging", body: "Formats, stores and safety checks for assistant skills.", builders: true },
  harness: { name: "Safe places to run agents", tech: "Agent harnesses", body: "Closed-off spaces and permission systems for agents.", builders: true },
};

const sentence = (v: string) => v.replace(/[-_]/g, " ").replace(/^\p{Ll}/u, (c) => c.toUpperCase());

export const topicName = (slug: string) => TOPICS[slug]?.name ?? sentence(slug);

/** Singular, for "what is this" on a card. */
const ONE: Record<string, string> = {
  agents: "AI agent",
  tools: "AI app",
  workflows: "Automation",
  plugins: "Add-on",
  "mcp-servers": "App connector",
  skills: "Assistant skill",
  models: "AI model",
  voice: "Speech and voice",
  browsers: "Web browsing",
  "coding-agents": "Coding assistant",
  "low-code": "No-code builder",
  "local-inference": "Runs AI on your computer",
  frameworks: "Agent building kit",
  sdks: "Code library",
  ui: "App screens and parts",
  datasets: "Data collection",
  providers: "Hosted AI service",
};
export const oneOf = (slug: string) => ONE[slug] ?? topicName(slug);

/** Goals people arrive with, and the place that serves each best. */
export const GOALS: { title: string; body: string; href: string }[] = [
  { title: "Write and edit text", body: "Emails, posts, reports and translations.", href: "/explore?q=writing+assistant" },
  { title: "Create images", body: "Pictures, logos and photo edits.", href: "/explore?q=image+generator" },
  { title: "Make videos", body: "Create, cut or caption a clip.", href: "/explore?q=video+generator" },
  { title: "Turn speech into text", body: "Meetings, interviews and voice notes.", href: "/explore?q=meeting+transcription" },
  { title: "Ask my documents", body: "Get answers from PDFs and notes.", href: "/explore?q=chat+with+pdf" },
  { title: "Save time on routine work", body: "Email, spreadsheets and reminders.", href: "/explore?q=email+automation" },
  { title: "Research a topic", body: "Search the web and gather sources.", href: "/explore/agents?q=research+assistant" },
  { title: "Get help with code", body: "Write, explain and fix programs.", href: "/explore/coding-agents" },
  { title: "Build a chatbot", body: "For a website or a team, without code.", href: "/explore/low-code?q=chatbot" },
  { title: "Keep AI on my computer", body: "Private, and it works offline.", href: "/hardware" },
];

export interface Plain {
  label: string;
  help?: string;
}

/** Filter names. The ones in BASIC are shown first; the rest wait under "More filters". */
export const FILTERS: Record<string, Plain> = {
  pricing: { label: "Price" },
  license_class: { label: "Am I free to reuse it?", help: "Open source means anyone may use, change and share it. Always read the licence before you sell something built on it." },
  maintenance_status: { label: "Is it kept up to date?" },
  information_status: { label: "Who provided the details?" },
  functions: { label: "What it does" },
  tasks: { label: "What it is good at" },
  modalities: { label: "Works with" },
  agent_type: { label: "What it helps with" },
  surfaces: { label: "Where you use it" },
  platform: { label: "Made for" },
  host: { label: "Adds to" },
  os: { label: "Your computer" },
  supported_agents: { label: "Works with" },
  clients: { label: "Tested with" },
  hardware: { label: "Runs on" },
  deployment: { label: "Where it runs" },
  availability: { label: "How you can get it" },
  autonomy: { label: "How independent is it?" },
  trigger: { label: "What starts it" },
  complexity: { label: "How hard is it to set up?" },
  languages: { label: "Programming language" },
  auth: { label: "Sign-in needed" },
  install: { label: "How to install it" },
  transports: { label: "Connection type", help: "stdio runs on your computer; the others connect over the internet." },
  quantizations: { label: "Compressed versions", help: "Smaller files that need less memory, at some cost in quality." },
  inference_engines: { label: "Works with these apps", help: "The program that loads and runs the model." },
  parameters_b: { label: "Model size", help: "Bigger models are usually more capable and need more memory." },
  context_window: { label: "How much it can read at once" },
  size_category: { label: "Number of records" },
  import_format: { label: "File format" },
  formats: { label: "Model file types" },
  access: { label: "Who can download it" },
  registry: { label: "Where it is published" },
  engines: { label: "Browser type" },
  skill_format: { label: "Format" },
  nodes: { label: "Number of steps" },
  connectors: { label: "Number of apps it connects" },
  human_approval: { label: "Asks before it acts" },
  memory: { label: "Remembers earlier work" },
  browser_use: { label: "Can use a web browser" },
  computer_use: { label: "Can use a computer" },
  mcp_support: { label: "Works with app connectors (MCP)" },
  source_available: { label: "Code is public" },
  self_hostable: { label: "Can run on your own machine" },
  free_tier: { label: "Has a free plan" },
  official: { label: "Made by the service itself" },
  remote: { label: "Nothing to install" },
  api: { label: "Can be used from code (API)" },
  sdk: { label: "Has a code library (SDK)" },
  needs_network: { label: "Needs internet" },
  needs_code_execution: { label: "Runs code" },
  tool_calling: { label: "Can use tools" },
  structured_output: { label: "Can answer in a fixed format" },
  fine_tunable: { label: "Can be trained further" },
  human_in_loop: { label: "Can wait for a person" },
  realtime: { label: "Works live" },
  natural_language: { label: "Takes plain instructions" },
  repo_access: { label: "Works on whole projects" },
  code_review: { label: "Reviews code" },
};

export const BASIC = ["functions", "tasks", "agent_type", "surfaces", "platform", "host", "pricing", "license_class", "os", "maintenance_status"];

/** Option names that differ from the general label, per filter; "" applies to all of them. */
const VALUES: Record<string, Record<string, string>> = {
  pricing: { free: "Free", freemium: "Free to start", paid: "Paid", "usage-based": "Pay as you go" },
  license_class: {
    "open-source": "Yes, open source",
    "open-weight": "Partly, limits apply",
    "source-available": "Limited, code is public",
    proprietary: "No, owned by a company",
  },
  maintenance_status: { active: "Yes, actively", maintained: "Yes", unmaintained: "No longer updated", archived: "Closed by its maker" },
  information_status: {
    official: "Its maker",
    extracted: "Read automatically from the source",
    community: "The community",
    verified: "Checked by us",
    unverified: "Not checked yet",
  },
  functions: {
    stt: "Speech to text",
    tts: "Text to speech",
    ocr: "Read text in images",
    image: "Images",
    video: "Video",
    audio: "Sound and music",
    pdf: "PDFs",
    scraping: "Collect web pages",
    extraction: "Pull out information",
    "code-execution": "Run code",
  },
  tasks: {
    tts: "Text to speech",
    stt: "Speech to text",
    ocr: "Read text in images",
    "image-generation": "Create images",
    "video-generation": "Create video",
    vision: "Understand images",
    embedding: "Search by meaning",
    reranking: "Sort search results",
  },
  hardware: { cpu: "Any computer", "nvidia-gpu": "NVIDIA graphics card", "amd-gpu": "AMD graphics card", "apple-silicon": "Newer Macs (M chips)", edge: "Phones and small devices" },
  deployment: { local: "Your computer", "self-hosted": "Your own server", cloud: "Online", hybrid: "Both" },
  availability: { hosted: "Online service", "open-weight": "Download it", research: "For research" },
  autonomy: { assistive: "Helps while you work", "semi-autonomous": "Checks in with you", autonomous: "Works alone" },
  complexity: { beginner: "Easy", intermediate: "Some experience", advanced: "Advanced" },
  trigger: { manual: "You start it", schedule: "At set times", webhook: "Another app", event: "When something happens", chat: "A chat message" },
  surfaces: { ide: "Code editor", terminal: "Command line", browser: "Web browser", cloud: "Online", desktop: "Desktop app" },
  auth: { none: "None", "api-key": "A key from the service", oauth: "Your account there", other: "Other" },
  access: { open: "Anyone", gated: "Ask first" },
};

/** The plain name of a filter option, or null to use the general one. */
export const plainValue = (key: string, value: string): string | null => VALUES[key]?.[value] ?? null;

/** Short facts for a card, where the question is not there to give them meaning. */
export const CARD_FACTS: Record<string, string> = {
  "open-source": "Open source",
  "open-weight": "Open model",
  "source-available": "Code is public",
  proprietary: "Company-owned",
  free: "Free",
  freemium: "Free to start",
  paid: "Paid",
  "usage-based": "Pay as you go",
};

/** Words that turn up around AI, for people who meet them for the first time. */
export const GLOSSARY: [string, string][] = [
  ["AI model", "The engine that does the thinking. Apps such as chat assistants are built on top of one."],
  ["AI agent", "A helper that can do several steps on its own, such as looking something up and then writing a summary."],
  ["App connector (MCP server)", "A small program that lets an AI assistant use another app, such as your calendar or your files."],
  ["Prompt", "The instruction or question you type to an AI."],
  ["Open source", "The code is public, and you may use, change and share it under its licence."],
  ["Open model (open weights)", "A model you can download and run yourself. Its licence may still limit what you do with it."],
  ["API", "A way for one program to use another. You need it only when you write or connect software."],
  ["GPU", "The graphics chip in a computer. Larger AI models need one with plenty of memory."],
  ["Token", "A piece of a word. Online AI services often count and charge by tokens."],
  ["Running locally", "The AI works on your own computer, so what you type stays there."],
  ["Hackathon", "An event where people build something in a few days, often with prizes."],
];
