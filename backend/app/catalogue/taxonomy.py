"""Category registry for the universal AI resource catalogue.

Categories live in code (not the database) so they are versioned, reviewed and
shared by the API, validation, search and the website. Adding a category or a
filter is a change to this file only.

Each category declares its own facets; there is deliberately no global filter
panel. A facet reads either a resource column (``column``) or a key in the
resource's typed ``attributes`` JSON.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Literal

FacetType = Literal["enum", "multi", "bool", "range"]

# Columns shared by every resource that a facet may filter on directly.
COLUMN_FACETS = {"license_class", "pricing", "maintenance_status", "information_status", "source"}


@dataclass(frozen=True)
class Facet:
    key: str
    label: str
    type: FacetType
    options: tuple[str, ...] = ()
    unit: str | None = None
    column: bool = False

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {"key": self.key, "label": self.label, "type": self.type}
        if self.options:
            out["options"] = list(self.options)
        if self.unit:
            out["unit"] = self.unit
        return out


@dataclass(frozen=True)
class Category:
    slug: str
    name: str
    description: str
    subcategories: tuple[str, ...]
    facets: tuple[Facet, ...] = ()
    phase: int = 4
    group: str = "Ecosystem"
    keywords: tuple[str, ...] = field(default=())

    def facet(self, key: str) -> Facet | None:
        return next((f for f in self.all_facets if f.key == key), None)

    @property
    def all_facets(self) -> tuple[Facet, ...]:
        return self.facets + COMMON_FACETS

    def to_dict(self, *, detail: bool = False) -> dict[str, Any]:
        out: dict[str, Any] = {
            "slug": self.slug,
            "name": self.name,
            "description": self.description,
            "group": self.group,
            "subcategories": [{"slug": _slug(s), "name": s} for s in self.subcategories],
        }
        if detail:
            out["facets"] = [f.to_dict() for f in self.all_facets]
        return out


def _slug(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")


LICENSE_CLASSES = ("open-source", "open-weight", "source-available", "proprietary", "unknown")
PRICING = ("free", "freemium", "paid", "usage-based", "unknown")
MAINTENANCE = ("active", "maintained", "unmaintained", "archived", "unknown")
INFO_STATUS = ("official", "extracted", "community", "verified", "unverified")
OS = ("linux", "macos", "windows", "web")
LANGS = ("python", "typescript", "javascript", "go", "rust", "java", "c++", "other")
FREE_GPU = ("always", "trial", "application")  # without an end date, for a while, or once somebody has said yes
DEPLOY = ("local", "self-hosted", "cloud", "hybrid")

COMMON_FACETS: tuple[Facet, ...] = (
    Facet("license_class", "License type", "enum", LICENSE_CLASSES, column=True),
    Facet("pricing", "Pricing", "enum", PRICING, column=True),
    Facet("maintenance_status", "Maintenance", "enum", MAINTENANCE, column=True),
    Facet("information_status", "Information source", "enum", INFO_STATUS, column=True),
    Facet("source", "Found on", "multi", column=True),  # no fixed options: whatever the listings came from
)

MCP_SUPPORT = Facet("mcp_support", "Supports MCP", "bool")
LANGUAGE = Facet("languages", "Programming language", "multi", LANGS)
DEPLOYMENT = Facet("deployment", "Runs", "multi", DEPLOY)
SOURCE = Facet("source_available", "Source code available", "bool")

CATEGORIES: tuple[Category, ...] = (
    Category(
        "models",
        "AI Models",
        "Language, vision, speech, image, video, embedding and specialised models, hosted or open-weight.",
        (
            "Large language models", "Small language models", "Vision-language models", "Image generation",
            "Video generation", "Text-to-speech", "Speech-to-text", "Audio generation", "Multimodal",
            "Embedding", "Reranking", "Coding", "Reasoning", "Mathematics", "OCR", "Document understanding",
            "Classification and extraction", "Translation", "3D generation", "Time-series and forecasting",
            "Domain-specific",
        ),
        (
            Facet("availability", "Availability", "multi", ("hosted", "open-weight", "commercial", "research")),
            Facet(
                "modalities", "Modality", "multi",
                ("text", "image", "audio", "video", "speech", "3d", "embedding", "multimodal"),
            ),
            Facet(
                "tasks", "Task", "multi",
                ("chat", "coding", "reasoning", "math", "vision", "ocr", "embedding", "reranking", "tts", "stt",
                 "image-generation", "video-generation", "translation", "classification", "forecasting"),
            ),
            Facet("parameters_b", "Parameters", "range", unit="B"),
            Facet("context_window", "Context window", "range", unit="tokens"),
            Facet("min_vram_gb", "Memory needed at 4-bit", "range", unit="GB"),
            Facet("hardware", "Runs on", "multi", ("cpu", "nvidia-gpu", "amd-gpu", "apple-silicon", "edge")),
            Facet("quantizations", "Quantization", "multi", ("gguf", "gptq", "awq", "exl2", "mlx", "int8", "fp8")),
            Facet("inference_engines", "Inference engine", "multi",
                  ("llama.cpp", "ollama", "vllm", "transformers", "tgi", "mlx", "sglang", "onnx")),
            Facet("tool_calling", "Tool calling", "bool"),
            Facet("structured_output", "Structured output", "bool"),
            Facet("fine_tunable", "Fine-tuning available", "bool"),
        ),
        phase=2,
        group="Models",
        keywords=("model", "models", "llm", "llms", "slm", "weights"),
    ),
    Category(
        "agents",
        "AI Agents",
        "Agents that carry out tasks autonomously or with a human in the loop, open-source or hosted.",
        (
            "General-purpose", "Autonomous", "Research", "Browser", "Computer-use", "Personal assistants",
            "Business automation", "Multi-agent systems", "Enterprise", "Voice", "Customer support",
            "Data analysis", "DevOps", "Security", "Specialised",
        ),
        (
            Facet("agent_type", "Agent type", "multi",
                  ("general", "research", "browser", "computer-use", "assistant", "multi-agent", "voice",
                   "support", "data", "devops", "security")),
            Facet("autonomy", "Autonomy", "enum", ("assistive", "semi-autonomous", "autonomous")),
            Facet("human_approval", "Asks before acting", "bool"),
            Facet("memory", "Memory", "bool"),
            Facet("browser_use", "Controls a browser", "bool"),
            Facet("computer_use", "Controls a computer", "bool"),
            MCP_SUPPORT, DEPLOYMENT, LANGUAGE, SOURCE,
        ),
        phase=2,
        group="Agents",
        keywords=("agent", "agents", "assistant", "assistants"),
    ),
    Category(
        "browsers",
        "AI Browsers & Browser Automation",
        "AI browsers, browser agents, automation libraries and remote browser infrastructure.",
        (
            "AI-powered browsers", "Browser assistants", "Autonomous browser agents", "Browser-use frameworks",
            "Automation libraries", "Headless environments", "Browser-control APIs", "Remote browsers",
            "Testing agents", "Scraping agents",
        ),
        (
            Facet("engines", "Browser engine", "multi", ("chromium", "firefox", "webkit")),
            Facet("headless", "Headless", "bool"),
            Facet("natural_language", "Natural-language control", "bool"),
            Facet("visual", "Screenshot / visual understanding", "bool"),
            Facet("dom_control", "DOM interaction", "bool"),
            Facet("sessions", "Session & cookie management", "bool"),
            Facet("proxy", "Proxy support", "bool"),
            MCP_SUPPORT, DEPLOYMENT, LANGUAGE,
        ),
        phase=2,
        group="Agents",
        keywords=("browser", "browsers", "headless", "scraping", "web automation"),
    ),
    Category(
        "mcp-servers",
        "MCP Servers",
        "Model Context Protocol servers that give AI clients tools, resources and prompts.",
        (
            "Official", "Community", "Databases", "File system", "Browser", "Search", "Developer tools",
            "Cloud services", "Communication", "Productivity", "AI models", "Enterprise", "Security",
            "Self-hosted",
        ),
        (
            Facet("transports", "Transport", "multi", ("stdio", "streamable-http", "sse")),
            Facet("auth", "Authentication", "enum", ("none", "api-key", "oauth", "other")),
            Facet("install", "Install with", "multi", ("npm", "pypi", "docker", "binary", "remote")),
            Facet("clients", "Tested clients", "multi",
                  ("claude-desktop", "claude-code", "cursor", "vscode", "windsurf", "other")),
            Facet("official", "Official (by the service owner)", "bool"),
            Facet("remote", "Hosted remote endpoint", "bool"),
            LANGUAGE,
        ),
        phase=2,
        group="Agents",
        keywords=("mcp", "mcp server", "mcp servers", "model context protocol", "connector", "connectors"),
    ),
    Category(
        "tools",
        "AI Tools",
        "Standalone AI tools and services: search, scraping, OCR, speech, generation, extraction and more.",
        (
            "Web search", "Web scraping", "Code execution", "OCR", "PDF processing", "Document extraction",
            "Speech-to-text", "Text-to-speech", "Image generation", "Video generation", "Audio processing",
            "Translation", "Data analysis", "Integrations", "Computer use", "AI security",
        ),
        (
            Facet("functions", "Does", "multi",
                  ("search", "scraping", "code-execution", "ocr", "pdf", "extraction", "stt", "tts", "image",
                   "video", "audio", "translation", "analysis", "security")),
            Facet("api", "Has an API", "bool"),
            Facet("sdk", "Has an SDK", "bool"),
            Facet("self_hostable", "Self-hostable", "bool"),
            MCP_SUPPORT, SOURCE,
        ),
        phase=2,
        group="Tools",
        keywords=("tool", "tools", "api", "service", "apps"),
    ),
    Category(
        "skills",
        "Agent Skills",
        "Reusable skills and capability packages that agents can install.",
        (
            "Coding", "Research", "Browser", "File processing", "Document generation", "Data analysis",
            "Security", "DevOps", "Testing", "Automation", "Productivity", "Communication", "API integration",
            "Domain-specific",
        ),
        (
            Facet("supported_agents", "Works with", "multi",
                  ("claude-code", "claude-apps", "codex", "cursor", "other")),
            Facet("skill_format", "Format", "enum", ("agent-skills", "prompt", "plugin", "other")),
            Facet("needs_network", "Needs network access", "bool"),
            Facet("needs_code_execution", "Runs code", "bool"),
            LANGUAGE,
        ),
        phase=2,
        group="Agents",
        keywords=("skill", "skills"),
    ),
    Category(
        "workflows",
        "Workflows & Automation Templates",
        "Reusable AI workflows and templates for n8n, Dify, Flowise, Langflow, Make, Zapier and others.",
        (
            "Single-agent", "Multi-agent", "Research", "RAG", "Coding", "Business automation",
            "Data processing", "Customer support", "Document processing", "Browser automation",
            "Content generation", "DevOps", "Scheduled", "Event-driven",
        ),
        (
            Facet("platform", "Platform", "multi",
                  ("n8n", "dify", "flowise", "langflow", "make", "zapier", "other")),
            Facet("trigger", "Trigger", "multi", ("manual", "schedule", "webhook", "event", "chat")),
            Facet("nodes", "Steps / nodes", "range"),
            Facet("complexity", "Complexity", "enum", ("beginner", "intermediate", "advanced")),
            Facet("import_format", "Import format", "enum", ("json", "yaml", "url", "other")),
            DEPLOYMENT,
        ),
        phase=2,
        group="Build",
        keywords=("workflow", "workflows", "automation", "automations", "template", "templates"),
    ),
    Category(
        "coding-agents",
        "Coding Agents",
        "AI software-engineering agents, AI IDEs, terminal and cloud coding agents.",
        (
            "AI IDEs", "Terminal agents", "Cloud agents", "Repository-level agents", "Code review",
            "Debugging", "Testing", "Code generation",
        ),
        (
            Facet("surfaces", "Where it runs", "multi", ("ide", "terminal", "browser", "cloud", "desktop")),
            Facet("os", "Operating system", "multi", OS),
            Facet("repo_access", "Works on whole repositories", "bool"),
            Facet("terminal_exec", "Runs terminal commands", "bool"),
            Facet("code_review", "Code review", "bool"),
            Facet("skills_support", "Supports skills", "bool"),
            Facet("free_tier", "Free tier", "bool"),
            MCP_SUPPORT, SOURCE,
        ),
        phase=2,
        group="Agents",
        keywords=("coding agent", "coding agents", "code agent", "ai ide", "ide"),
    ),
    Category(
        "frameworks",
        "Agent Frameworks",
        "Frameworks for building, configuring and operating single- and multi-agent systems.",
        ("Single-agent", "Multi-agent", "Tool-calling", "Planning", "Memory", "Browser-agent", "Conversational",
         "Enterprise"),
        (Facet("multi_agent", "Multi-agent", "bool"), Facet("memory", "Memory", "bool"),
         Facet("observability", "Built-in tracing", "bool"), MCP_SUPPORT, LANGUAGE),
        group="Build",
        keywords=("framework", "frameworks", "agent framework"),
    ),
    Category(
        "sdks",
        "Agent SDKs",
        "SDKs and libraries for creating, integrating and managing agents.",
        ("Python", "TypeScript / JavaScript", "Java", "Go", "Rust", "Other"),
        (Facet("registry", "Package registry", "multi", ("pypi", "npm", "maven", "go", "crates", "other")),
         MCP_SUPPORT, LANGUAGE),
        group="Build",
        keywords=("sdk", "sdks", "library", "libraries", "client library"),
    ),
    Category(
        "orchestration",
        "Orchestration Frameworks",
        "Coordinating agents, tools and workflows: scheduling, durable execution, human-in-the-loop.",
        ("Multi-agent orchestration", "Task scheduling", "Workflow execution", "Distributed agents",
         "Event-driven", "Human-in-the-loop", "Agent protocols"),
        (Facet("durable", "Durable execution", "bool"), Facet("human_in_loop", "Human-in-the-loop", "bool"),
         LANGUAGE, DEPLOYMENT),
        group="Build",
        keywords=("orchestration", "orchestrator", "durable execution"),
    ),
    Category(
        "low-code",
        "Low-Code & No-Code AI Platforms",
        "Visual builders for agents, workflows, RAG apps and chatbots.",
        ("Visual agent builders", "Workflow builders", "App builders", "RAG builders", "Chatbot builders",
         "Enterprise automation"),
        (DEPLOYMENT, SOURCE),
        group="Build",
        keywords=("no-code", "low-code", "visual builder", "workflow builder", "workflow builders", "agent builder"),
    ),
    Category(
        "integrations",
        "AI Integration Platforms",
        "Connect models and agents to APIs, databases, SaaS and enterprise systems.",
        ("API integration", "Automation", "Enterprise connectors", "Databases", "Cloud", "Communication",
         "Pay-per-call services"),
        (Facet("connectors", "Connector count", "range"), MCP_SUPPORT, DEPLOYMENT),
        group="Build",
        keywords=("integration", "integrations"),
    ),
    Category(
        "tooling",
        "AI Tooling Ecosystem",
        "Training, fine-tuning, conversion, quantization, experiment tracking and deployment utilities.",
        ("Model development", "Datasets processing", "Experiment tracking", "Training", "Fine-tuning",
         "Conversion", "Quantization", "Inference optimization", "Deployment", "Testing and debugging"),
        (LANGUAGE, SOURCE),
        group="Infrastructure",
        keywords=("fine-tuning", "fine tuning", "quantization", "training"),
    ),
    Category(
        "plugins",
        "Plugins & Extensions",
        "Plugins for AI apps, agents, IDEs and browsers, and the registries that distribute them.",
        ("AI app plugins", "Agent plugins", "IDE plugins", "Browser extensions", "Plugin frameworks",
         "Plugin registries"),
        (Facet("host", "Plugs into", "multi", ("vscode", "jetbrains", "chrome", "firefox", "claude", "other")),),
        group="Tools",
        keywords=("plugin", "plugins", "extension", "extensions", "add-on", "add-ons", "addon", "addons"),
    ),
    Category(
        "skill-packaging",
        "Skill Packaging & Distribution",
        "Skill formats, registries, package managers, validators and security scanners.",
        ("Formats", "Package managers", "Registries", "Installers", "Validation", "Security scanning"),
        group="Infrastructure",
    ),
    Category(
        "harness",
        "Harness Engineering",
        "Agent harnesses, sandboxes, permission systems, runtimes and evaluation harnesses.",
        ("Agent harnesses", "Sandboxing", "Permission systems", "Runtimes", "Context management",
         "Evaluation harnesses", "Computer-use infrastructure", "Human approval"),
        (Facet("sandboxed", "Sandboxed execution", "bool"), DEPLOYMENT),
        group="Infrastructure",
        keywords=("harness", "sandbox", "sandboxing"),
    ),
    Category(
        "local-inference",
        "Local Inference & Self-Hosting",
        "Runtimes, inference engines and model servers for running models on your own hardware.",
        ("Local runtimes", "Inference engines", "Model servers", "CPU inference", "GPU inference",
         "Edge inference", "Distributed inference", "Model management"),
        (
            Facet("hardware", "Runs on", "multi", ("cpu", "nvidia-gpu", "amd-gpu", "apple-silicon", "edge")),
            Facet("os", "Operating system", "multi", OS),
            Facet("formats", "Model formats", "multi", ("gguf", "safetensors", "onnx", "mlx", "other")),
            Facet("openai_compatible", "OpenAI-compatible API", "bool"),
            Facet("batching", "Batch / concurrent requests", "bool"),
        ),
        group="Infrastructure",
        keywords=("inference engine", "inference engines", "run locally", "local runtime", "model server"),
    ),
    Category("datasets", "AI Datasets", "Training, evaluation, multimodal, speech, vision and code datasets.",
             ("Training", "Evaluation", "Multimodal", "Speech", "Vision", "Code", "Domain-specific"),
             facets=(
                 Facet("modalities", "Modality", "multi",
                       ("text", "image", "audio", "video", "tabular", "timeseries", "3d", "geospatial", "document")),
                 Facet("tasks", "Task", "multi"),
                 Facet("languages", "Language", "multi"),
                 Facet("size_category", "Number of records", "enum", (
                     "n<1k", "1k<n<10k", "10k<n<100k", "100k<n<1m", "1m<n<10m", "10m<n<100m", "100m<n<1b",
                     "1b<n<10b", "10b<n<100b", "100b<n<1t", "n>1t")),
                 Facet("formats", "File format", "multi", ("parquet", "json", "csv", "arrow", "imagefolder",
                                                           "audiofolder", "text", "webdataset")),
                 Facet("access", "Access", "enum", ("open", "gated")),
             ),
             group="Data", keywords=("dataset", "datasets")),
    Category("vector-databases", "Vector Databases",
             "Vector storage and similarity search, hybrid search, filtering and distributed indexes.",
             ("Embedded", "Server", "Managed", "Postgres extensions"),
             (Facet("hybrid_search", "Hybrid search", "bool"), DEPLOYMENT, LANGUAGE),
             group="Data", keywords=("vector database", "vector db", "vector store", "embeddings store")),
    Category("rag", "RAG Ecosystem",
             "Retrieval frameworks, loaders, chunkers, embedding pipelines, rerankers and RAG evaluation.",
             ("Frameworks", "Document loaders", "Chunking", "Embedding pipelines", "Rerankers", "Evaluation"),
             (LANGUAGE,), group="Data", keywords=("rag", "retrieval")),
    Category("evaluation", "Evaluation & Benchmarks",
             "Model and agent benchmarks, coding and reasoning evals, hallucination tests and eval frameworks.",
             ("Model benchmarks", "Agent evaluations", "Coding benchmarks", "Reasoning", "Hallucination",
              "Frameworks"), group="Operate", keywords=("benchmark", "benchmarks", "eval", "evals")),
    Category("observability", "Observability & Monitoring",
             "Tracing, logging, token and cost tracking and production evaluation for AI apps.",
             ("Tracing", "Logging", "Cost tracking", "Production evaluation"), (DEPLOYMENT, SOURCE),
             group="Operate", keywords=("observability", "tracing", "monitoring")),
    Category("security", "AI Security & Guardrails",
             "Prompt-injection testing, jailbreak detection, filtering, policy enforcement and red teaming.",
             ("Prompt injection", "Guardrails", "Red teaming", "Policy enforcement", "Model security"),
             (SOURCE,), group="Operate", keywords=("guardrails", "prompt injection", "red teaming", "jailbreak")),
    Category("providers", "Model Providers & Hosted Inference",
             "Model APIs, inference platforms and managed AI infrastructure.",
             ("Model APIs", "Inference platforms", "Model hosting", "GPU inference"),
             (Facet("openai_compatible", "OpenAI-compatible API", "bool"),),
             group="Infrastructure", keywords=("provider", "providers", "hosted inference", "api provider")),
    Category("compute", "GPU & Compute", "GPU clouds, accelerators and training/inference compute.",
             ("GPU clouds", "Accelerators", "Distributed training", "Serverless GPU", "Notebooks", "Supercomputers", "Shared computers"),
             (Facet("free_gpu", "Free GPU time", "enum", FREE_GPU),),
             group="Infrastructure", keywords=("gpu", "gpus", "compute")),
    Category("research", "Research & Papers",
             "Papers, technical reports and reproducible research implementations.",
             ("Papers", "Technical reports", "Implementations"), group="Data",
             keywords=("paper", "papers", "research")),
    Category("ui", "AI UI Components",
             "Chat interfaces, generative UI, streaming components and AI app templates.",
             ("Chat UI", "Generative UI", "Streaming", "Templates"), (LANGUAGE,), group="Build",
             keywords=("ui", "chat ui", "frontend")),
    Category("memory", "AI Memory Systems",
             "Short- and long-term, vector, graph and shared memory for agents.",
             ("Short-term", "Long-term", "Vector", "Graph", "Shared"), (LANGUAGE, DEPLOYMENT), group="Data",
             keywords=("memory", "agent memory")),
    Category("voice", "Speech & Voice Infrastructure",
             "Speech recognition and synthesis, voice cloning, diarization and real-time voice agents.",
             ("Speech recognition", "Speech synthesis", "Voice cloning", "Real-time voice", "Diarization"),
             (Facet("realtime", "Real-time", "bool"), DEPLOYMENT), group="Models",
             keywords=("voice", "speech", "tts", "stt", "asr")),
)

BY_SLUG: dict[str, Category] = {c.slug: c for c in CATEGORIES}


def get_category(slug: str) -> Category | None:
    return BY_SLUG.get(slug)


class AttributeError_(ValueError):
    """Raised when a resource's attributes do not fit its categories' facets."""


def validate_attributes(categories: list[str], attributes: dict[str, Any]) -> dict[str, Any]:
    """Check typed metadata against the facets of the resource's categories.

    Keys that match a facet must have the facet's type (and allowed options);
    other keys are kept as free-form technical metadata. Returns a cleaned copy.
    """
    facets: dict[str, Facet] = {}
    for slug in categories:
        cat = BY_SLUG.get(slug)
        if cat is None:
            raise AttributeError_(f"Unknown category '{slug}'")
        for f in cat.facets:
            facets.setdefault(f.key, f)
    clean: dict[str, Any] = {}
    for key, value in (attributes or {}).items():
        f = facets.get(key)
        if f is None or value is None:
            clean[key] = value
            continue
        if f.type == "bool":
            if not isinstance(value, bool):
                raise AttributeError_(f"'{key}' must be true or false")
        elif f.type == "range":
            if isinstance(value, bool) or not isinstance(value, (int, float)) or value < 0:
                raise AttributeError_(f"'{key}' must be a non-negative number")
        elif f.type == "enum":
            if value not in f.options:
                raise AttributeError_(f"'{key}' must be one of: {', '.join(f.options)}")
        elif f.type == "multi":
            values = value if isinstance(value, list) else [value]
            # A multi facet with no fixed options is open-ended (tasks, languages): any short string.
            bad = [v for v in values if (v not in f.options if f.options else not (isinstance(v, str) and 0 < len(v) <= 60))]
            if bad:
                raise AttributeError_(f"'{key}' has unknown value(s) {bad}; allowed: {', '.join(f.options)}")
            value = sorted(set(values), key=values.index)
        clean[key] = value
    return clean
