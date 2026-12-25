"""Fill the filters: facts that a listing states in words, or that follow from its size, registry or licence.

Most sources give a name, a description and tags, but no fields such as "runs on" or "supports MCP". Without
those fields a filter hides nearly everything. ``derive`` reads them from the listing's own text. It only ever
adds what is missing, never says "no", and names what it added in ``attributes["derived"]`` so that the site can
show it as worked out here and not as stated by the source.
"""

from __future__ import annotations

import re
from functools import lru_cache
from typing import Any

from app.catalogue.identity import slugify
from app.catalogue.taxonomy import BY_SLUG, Facet

VERSION = 5  # raise it when the rules change: saved listings are then read again

# ---------------------------------------------------------- what belongs --
# In package registries an "agent" is just as often a monitoring daemon, a build runner or a browser's user agent.
AGENT_SHELVES = {"agents", "coding-agents", "harness"}
PACKAGE_SOURCES = {"docker-hub", "packagist", "hex", "rubygems", "nuget", "conda-forge", "helm", "artifact-hub", "crates"}
_AI = re.compile(
    r"\b(ai|a\.i|llms?|gpt|chatgpt|claude|copilot|agentic|mcp|openai|anthropic|gemini|ollama|codex|deepseek|langchain|"
    r"langgraph|a2a|genai|chatbots?|multi agents?|(coding|autonomous|llm) agents?|language models?|agents\.md|"
    r"agent (skills?|harness|framework|sandbox|orchestrat\w+))\b", re.I)


def shelves(rec: dict[str, Any]) -> list[str]:
    """The categories a listing belongs in: a package that never mentions AI is not an AI agent."""
    have = list(rec.get("categories") or [])
    if rec.get("source") not in PACKAGE_SOURCES or not AGENT_SHELVES & set(have):
        return have
    text = re.sub(r"[_\-/]+", " ", f"{rec.get('name') or ''} {rec.get('summary') or ''} {' '.join(rec.get('tags') or [])}")
    return have if _AI.search(text) else [c for c in have if c not in AGENT_SHELVES]


# Every source counts something else. One star says more than one download, and one download more than one image
# pull, which build servers repeat all day. Lists that mix sources are ordered by the count divided by this.
COUNTS_PER_STAR = {"docker-hub": 5000, "agentverse": 100, "virtuals": 20, "homebrew": 100, "flathub": 20, "gnome-extensions": 20,
                   "unraid": 5000, "modelscope-skills": 500, "modelscope-agents": 50, "modelscope": 50, "modelscope-datasets": 50, "langchain-packages": 500, "qgis": 100, "elg": 20,
                   "claude-templates": 50, "bioimage": 50, "drupal": 20, "pinokio": 20, **dict.fromkeys(
    ("npm", "pypi", "packagist", "hex", "rubygems", "nuget", "conda-forge", "crates"), 500)}


def standing(source: str | None, popularity: int | None) -> float:
    return (popularity or 0) / COUNTS_PER_STAR.get(source or "", 1)


def joint_popularity(source: str | None, had: int | None, other: str | None, new: int | None) -> int:
    """The popularity of a listing after a source was read again or a second one joined it, counted the way its own source counts.

    A million downloads from a package registry are not a million GitHub stars.
    """
    if source == other:
        return int(new or 0) or int(had or 0)
    return max(int(had or 0), round(standing(other, new) * COUNTS_PER_STAR.get(source or "", 1)))


# ----------------------------------------------------------------- models --
Q4_GB_PER_B = 0.6  # 4-bit weights plus quantisation overhead
Q8_GB_PER_B = 1.1
FP16_GB_PER_B = 2.0
RUNTIME_OVERHEAD_GB = 1.0

_PARAMS = re.compile(r"(?<![a-z0-9.])(?:(\d{1,2})x)?(\d+(?:\.\d+)?) ?([tbm])(?![a-z0-9])", re.I)


def size_in_name(name: str) -> float | None:
    """Billions of parameters as written in a model's name: 70B, 8x7B, 350M, 2.4T."""
    for times, number, unit in _PARAMS.findall(name.split("/")[-1].replace("_", "-")):
        value, unit = float(number) * int(times or 1), unit.lower()
        if unit == "m" and value < 10:
            continue  # "1M" is a context length
        value *= {"t": 1000, "b": 1, "m": 0.001}[unit]
        if 0 < value <= 5000:
            return round(value, 3)
    return None


def memory_estimate(parameters_b: float) -> dict[str, float]:
    """Rough memory needed to load the weights; context length adds more. Always shown as an estimate."""
    return {f"{k}_gb": round(parameters_b * per + RUNTIME_OVERHEAD_GB, 1)
            for k, per in (("q4", Q4_GB_PER_B), ("q8", Q8_GB_PER_B), ("fp16", FP16_GB_PER_B))}


# What a model is for, as ModelScope and Hugging Face name the task in a listing's tags.
MODEL_TOPICS = {
    "text-generation": "large-language-models", "image-text-to-text": "vision-language-models",
    "image-to-text": "vision-language-models", "visual-question-answering": "vision-language-models",
    "auto-speech-recognition": "speech-to-text", "automatic-speech-recognition": "speech-to-text",
    "text-to-speech": "text-to-speech", "text-to-image-synthesis": "image-generation", "text-to-image": "image-generation",
    "image-to-image": "image-generation", "text-to-video-synthesis": "video-generation", "text-to-video": "video-generation",
    "image-to-video": "video-generation", "sentence-embedding": "embedding", "sentence-similarity": "embedding",
    "feature-extraction": "embedding", "text-ranking": "reranking", "translation": "translation",
    "text-classification": "classification-and-extraction", "any-to-any": "multimodal",
}


# Jobs that the hubs have no label for, read from the name, the description and the tags.
MODEL_WORDS = {"mathematics": re.compile(r"(?<![a-z])math(s|ematic\w*)?(?![a-z])|theorem|(?<![a-z])prover(?![a-z])"), "ocr": re.compile(r"(?<![a-z])ocr(?![a-z])"),
               "document-understanding": re.compile(r"(?<![a-z])doc(ument)?s?[- _]?(vqa|understanding|layout|pars(er|ing)|question)|layoutlm|(?<![a-z])donut(?![a-z])")}
TOPIC_TASKS = {"large-language-models": "chat", "small-language-models": "chat", "vision-language-models": "vision", "image-generation": "image-generation",
               "video-generation": "video-generation", "text-to-speech": "tts", "speech-to-text": "stt", "embedding": "embedding", "reranking": "reranking",
               "coding": "coding", "reasoning": "reasoning", "mathematics": "math", "ocr": "ocr", "classification-and-extraction": "classification",
               "translation": "translation", "time-series-and-forecasting": "forecasting"}


def _model(name: str, attrs: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    if "open-weight" not in (attrs.get("availability") or []):
        return out  # hosted models run on the provider's machines
    size = attrs.get("parameters_b") or size_in_name(name) or size_in_name(str(attrs.get("base_model") or ""))
    if not size:
        return out
    need = memory_estimate(size)["q4_gb"]
    formats = {*(attrs.get("quantizations") or []), *(attrs.get("inference_engines") or [])}
    runs = ["nvidia-gpu", "amd-gpu"] if formats != {"mlx"} else []
    if formats & {"gguf", "llama.cpp", "ollama", "mlx"} or size <= 15:
        runs.append("apple-silicon")
    if formats & {"gguf", "llama.cpp", "ollama"} or size <= 4:
        runs.append("cpu")
    if size <= 4:
        runs.append("edge")
    return {"parameters_b": size, "min_vram_gb": need, "hardware": runs}


def fit_score(parameters_b: float, popularity: int | None) -> float:
    """Order for "what should I run on this machine": more capable first, popularity decides between similar sizes."""
    import math

    return 2 * math.log2(max(parameters_b, 0.1)) + math.log10(1 + (popularity or 0))


# ------------------------------------------------------------ other facts --
_MCP = r"\bmcps?\b|model context protocol"
_DEPLOY = {"self-hosted": r"self[- ]?host|on[- ]prem|docker|kubernetes", "local": r"\blocal(ly|[- ]first)?\b|offline|on[- ]device",
           "cloud": r"\bcloud\b|\bsaas\b|serverless|managed service", "hybrid": r"\bhybrid (cloud|deploy)"}
_LANGS = {"python": r"\bpython\b|\bpypi\b", "typescript": r"typescript", "javascript": r"javascript|node\.?js",
          "go": r"\bgolang\b|\bin go\b", "rust": r"\brust\b", "java": r"\bjava\b|\bkotlin\b|spring boot", "c++": r"c\+\+|\bcpp\b",
          "other": r"\bruby\b|\bphp\b|laravel|\bc#|\.net\b|dotnet|elixir|\bswift\b"}
RULES: dict[str, Any] = {  # facet -> pattern (yes/no filters) or option -> pattern
    "mcp_support": _MCP, "memory": r"\bmemor(y|ies)\b|\bremembers?\b", "browser_use": r"browser[- ](use|automation|agent|control)|control[^.]{0,20}browser|playwright|puppeteer",
    "computer_use": r"computer[- ]use|desktop (automation|control)", "human_approval": r"human[- ]in[- ]the[- ]loop|approval",
    "human_in_loop": r"human[- ]in[- ]the[- ]loop|approval", "deployment": _DEPLOY, "languages": _LANGS,
    "autonomy": {"autonomous": r"autonomous", "assistive": r"assistant|copilot"},
    "agent_type": {"research": r"\bresearch", "browser": r"\bbrowser", "computer-use": r"computer[- ]use", "assistant": r"assistant",
                   "multi-agent": r"multi[- ]?agent|swarm", "voice": r"\bvoice\b|phone call", "support": r"customer (support|service)|help ?desk",
                   "data": r"data (analy|scien)|analytics|\bsql\b", "devops": r"devops|kubernetes|\bci/cd\b|infrastructure", "security": r"security|pentest|vulnerab"},
    "engines": {"chromium": r"chrom(e|ium)|puppeteer|\bcdp\b", "firefox": r"firefox|camoufox", "webkit": r"webkit|safari"},
    "headless": r"headless", "natural_language": r"natural[- ]language|\bllm|ai[- ](powered|agent)", "visual": r"screenshot|vision|visual",
    "dom_control": r"\bdom\b|selector|playwright|puppeteer|selenium", "sessions": r"\bsessions?\b|cookies|\bprofiles?\b", "proxy": r"\bprox(y|ies)\b|anti[- ]?(bot|detect)|stealth",
    "auth": {"oauth": r"\boauth", "none": r"\bno (api[- ]?key|auth|sign[- ]?up)|without (an )?api[- ]?key|keyless", "api-key": r"api[- ]?key"},
    "clients": {"claude-desktop": r"claude desktop", "claude-code": r"claude[- ]code", "cursor": r"\bcursor\b", "vscode": r"vs ?code|copilot", "windsurf": r"windsurf"},
    "install": {"docker": r"\bdocker", "npm": r"\bnpx\b", "pypi": r"\buvx\b|\bpypi\b"},
    "functions": {"search": r"\bsearch", "scraping": r"scrap|crawl", "code-execution": r"code (execution|interpreter|runner)|sandbox", "ocr": r"\bocr\b",
                  "pdf": r"\bpdf", "extraction": r"extract", "stt": r"speech[- ]to[- ]text|transcri|whisper", "tts": r"text[- ]to[- ]speech|\btts\b",
                  "image": r"\bimages?\b", "video": r"\bvideos?\b|youtube", "audio": r"\baudio\b|music", "translation": r"translat", "analysis": r"analy[sz]|analytics", "security": r"security"},
    "api": r"\bapis?\b", "sdk": r"\bsdk\b|client library", "self_hostable": r"self[- ]?host|docker",
    "supported_agents": {"claude-code": r"claude[- ]code", "claude-apps": r"claude\.ai|claude (app|desktop)", "codex": r"\bcodex\b", "cursor": r"\bcursor\b"},
    "needs_network": r"\bapis?\b|web search|\bfetch|scrap|download|online", "needs_code_execution": r"\bscripts?\b|\bpython\b|\bbash\b|\bcli\b|execut",
    "platform": {"n8n": r"\bn8n\b", "dify": r"\bdify\b", "flowise": r"flowise", "langflow": r"langflow", "make": r"make\.com", "zapier": r"zapier", "other": r"comfyui"},
    "trigger": {"schedule": r"\bschedul|\bcron\b|\b(daily|weekly|hourly)\b", "webhook": r"webhook", "chat": r"\bchat", "event": r"\bwhen(ever)? |on new "},
    "surfaces": {"ide": r"\bide\b|vs ?code|jetbrains|neovim|editor|cursor", "terminal": r"terminal|\bcli\b|command[- ]line|\btui\b", "browser": r"\bbrowser",
                 "cloud": r"\bcloud\b", "desktop": r"desktop"},
    "os": {"linux": r"linux", "macos": r"mac ?os|\bmac\b", "windows": r"\bwindows\b", "web": r"web[- ](app|based|ui)"},
    "repo_access": r"repositor|codebase|\brepos?\b|\bgit\b", "terminal_exec": r"terminal|shell|command[- ]line|\bcli\b", "code_review": r"code[- ]review|review(s|ing)? (pull|pr|code)|pull request",
    "skills_support": r"\bskills?\b", "free_tier": r"free (tier|plan)", "multi_agent": r"multi[- ]?agent|swarm|crew", "observability": r"observab|tracing|telemetry",
    "durable": r"durable|resum|checkpoint|fault[- ]toleran", "sandboxed": r"sandbox|isolat|micro ?vm|firecracker", "hybrid_search": r"hybrid[- ]search|bm25", "realtime": r"real[- ]?time|streaming|low[- ]latency",
    "hardware": {"cpu": r"\bcpus?\b", "nvidia-gpu": r"nvidia|\bcuda\b|\bgpus?\b", "amd-gpu": r"\bamd\b|\brocm\b", "apple-silicon": r"apple silicon|\bmlx\b|\bmetal\b|\bm[1-5]\b", "edge": r"\bedge\b|raspberry|mobile|android|\bios\b"},
    "formats": {"gguf": r"gguf|llama\.?cpp|ollama", "safetensors": r"safetensors", "onnx": r"\bonnx", "mlx": r"\bmlx\b"},
    "openai_compatible": r"openai[- ](api[- ])?compatible|compatible with (the )?openai", "batching": r"batching|vllm",
    "host": {"vscode": r"vs ?code", "jetbrains": r"jetbrains|intellij", "chrome": r"\bchrome\b", "firefox": r"firefox", "claude": r"\bclaude\b", "other": r"obsidian|wordpress|neovim|figma|gemini cli|chatgpt|\bcodex\b"},
}
# In a dataset, "languages" are human ones and "formats" are file types; its sources state both.
SKIP = {"datasets": {"languages", "formats", "tasks", "modalities"}, "models": {"hardware"}}
SOURCE_LANGUAGE = {"npm": "javascript", "crates": "rust", "conda-forge": "python", "nuget": "other", "packagist": "other",
                   "rubygems": "other", "hex": "other", "r-universe": "other"}
SOURCE_REGISTRY = {"npm": "npm", "crates": "crates", "nuget": "other", "packagist": "other", "rubygems": "other", "hex": "other",
                   "conda-forge": "other", "r-universe": "other"}
SOURCE_HOST = {"open-vsx": "vscode", "jetbrains": "jetbrains", "firefox-addons": "firefox", "wordpress": "other"}

# What the topic buttons of a category look for, where the button's own words are not enough. "" matches nothing.
TOPICS: dict[str, str] = {
    "General-purpose": r"general[- ]purpose", "Autonomous": r"autonomous", "Research": r"\bresearch|paper|literature|arxiv", "Browser": r"\bbrowser|playwright|puppeteer",
    "Computer-use": r"computer[- ]use|desktop automation", "Personal assistants": r"assistant", "Business automation": r"business|sales|\bcrm\b|invoice|marketing|\bleads?\b|e-?commerce",
    "Multi-agent systems": r"multi[- ]?agent|swarm", "Multi-agent": r"multi[- ]?agent|swarm|crew", "Single-agent": "", "Enterprise": r"enterprise", "Voice": r"\bvoice|speech|phone call",
    "Customer support": r"customer (support|service)|help ?desk|\btickets?\b", "Data analysis": r"data (analy|scien|visual)|analytics|\bsql\b|spreadsheet|\bcsv\b", "DevOps": r"devops|kubernetes|docker|terraform|\bci/cd\b|deploy",
    "Security": r"security|vulnerab|pentest", "Specialised": "", "Community": "", "Official": "",
    "AI-powered browsers": r"ai[- ](powered |native )?browser", "Browser assistants": r"(browser|web|page|tab)[^.]{0,40}(assistant|copilot|summar)|(assistant|copilot|summar)[^.]{0,40}(browser|web ?page|tab)",
    "Autonomous browser agents": r"(browser|web)[- ]agent|autonomous[^.]{0,30}(browser|web)", "Browser-use frameworks": r"browser[- ]use|framework", "Automation libraries": r"automation|playwright|puppeteer|selenium",
    "Headless environments": r"headless", "Browser-control APIs": r"\bapi\b|\bcdp\b|devtools", "Remote browsers": r"remote|cloud|browser(less|base)", "Testing agents": r"\btest", "Scraping agents": r"scrap|crawl|extract",
    "Databases": r"database|postgres|mysql|sqlite|mongo|redis|supabase|snowflake|bigquery|\bsql\b", "File system": r"file ?system|\bfiles?\b|\bfolders?\b", "Search": r"\bsearch", "Developer tools": r"developer|github|gitlab|\bgit\b|\bapi\b|debug|\bcode\b",
    "Cloud services": r"\baws\b|azure|google cloud|\bgcp\b|cloudflare|kubernetes|\bcloud\b", "Cloud": r"\baws\b|azure|google cloud|cloudflare|\bcloud\b", "Communication": r"\bslack|discord|telegram|\bemails?\b|gmail|whatsapp|\bsms\b|\bteams\b|messag",
    "Productivity": r"notion|calendar|\btasks?\b|\bnotes?\b|\btodo|jira|trello|linear|productiv|document", "AI models": r"\bllms?\b|openai|gemini|hugging ?face|\bmodels?\b", "Self-hosted": r"self[- ]?host|docker|on[- ]prem",
    "Web search": r"web[- ]search|search engine|\bserp\b", "Web scraping": r"scrap|crawl", "Code execution": r"code (execution|interpreter|runner)|sandbox|execute code", "OCR": r"\bocr\b", "PDF processing": r"\bpdf",
    "Document extraction": r"(document|invoice|receipt)[^.]{0,30}(extract|pars)|(extract|pars)[^.]{0,30}(document|invoice)", "Speech-to-text": r"speech[- ]to[- ]text|speech recognition|transcri|whisper|\basr\b", "Text-to-speech": r"text[- ]to[- ]speech|\btts\b",
    "Image generation": r"(image|picture|art)[^.]{0,20}generat|generat[^.]{0,20}image|diffusion|text[- ]to[- ]image", "Video generation": r"video[^.]{0,20}generat|generat[^.]{0,20}video|text[- ]to[- ]video", "Audio processing": r"\baudio\b|music", "Integrations": r"integrat|connect",
    "AI security": r"security|guardrail|prompt injection", "Coding": r"\bcod(e|ing)\b|programming|refactor|developer|debug", "File processing": r"\bfiles?\b|\bpdf|\bdocx\b|\bxlsx\b|convert", "Document generation": r"(document|report|slide|presentation|\bpdf|docx)[^.]{0,30}(generat|creat|writ)|(generat|creat|writ)[^.]{0,30}(document|report|slide|presentation|docs)",
    "Testing": r"\btest(s|ing)?\b|\btdd\b|\bqa\b", "Automation": r"automat|workflow", "API integration": r"\bapis?\b|integrat", "Domain-specific": r"medical|health|legal|\blaw\b|financ|biolog|chemi|climate|agricult|geospatial|education",
    "RAG": r"\brag\b|retrieval[- ]augmented|vector store|knowledge base", "Data processing": r"\bdata\b|\betl\b|spreadsheet|google sheets|\bcsv\b", "Document processing": r"document|\bpdf|invoice|\bocr\b", "Browser automation": r"browser|scrap|playwright|puppeteer",
    "Content generation": r"content|blog|social media|linkedin|instagram|youtube|\bposts?\b|image|video", "Scheduled": r"\bschedul|\bcron\b|\b(daily|weekly|hourly)\b", "Event-driven": r"webhook|trigger|\bevents?\b|when(ever)? ",
    "AI IDEs": r"\bide\b|editor|vs ?code|jetbrains|neovim", "Terminal agents": r"terminal|\bcli\b|command[- ]line|\btui\b", "Cloud agents": r"\bcloud\b|remote", "Repository-level agents": r"repositor|codebase|\brepos?\b|issues?\b", "Code review": r"code[- ]review|pull request|\bprs?\b", "Debugging": r"debug|\bbugs?\b", "Code generation": r"code[- ]generat|generat[^.]{0,20}code|scaffold|vibe",
    "Tool-calling": r"tool[- ](call|use)|function[- ]call|\btools\b", "Planning": r"\bplan", "Memory": r"\bmemor", "Browser-agent": r"\bbrowser", "Conversational": r"convers|chat",
    "Python": r"\bpython\b|pypi", "TypeScript / JavaScript": r"typescript|javascript|node\.?js|\bnpm\b|react", "Java": r"\bjava\b|kotlin|spring", "Go": r"\bgolang\b|\bin go\b|\bgo (sdk|client|library)", "Rust": r"\brust\b", "Other": r"\bphp\b|laravel|\bruby\b|\.net\b|\bc#|elixir|swift|\br package",
    "Multi-agent orchestration": r"multi[- ]?agent|swarm|orchestrat", "Task scheduling": r"schedul|queue|\bcron\b", "Workflow execution": r"workflow|pipeline|\bdag\b", "Distributed agents": r"distribut|mesh|peer", "Human-in-the-loop": r"human[- ]in|approval", "Agent protocols": r"\ba2a\b|protocol|\bacp\b|\bmcp\b",
    "Visual agent builders": r"visual|drag[- ]and[- ]drop|canvas|agent builder", "Workflow builders": r"workflow", "App builders": r"\bapps?\b|website", "RAG builders": r"\brag\b|knowledge", "Chatbot builders": r"chat ?bot", "Enterprise automation": r"enterprise|business|\brpa\b", "Enterprise connectors": r"salesforce|\bsap\b|servicenow|\bcrm\b|enterprise|hubspot|dynamics",
    "Model development": r"\bmodels?\b|machine learning|deep learning|pytorch|tensorflow", "Datasets processing": r"\bdata ?sets?\b|label|annotat|\betl\b|preprocess", "Experiment tracking": r"experiment|tracking|mlflow|wandb", "Training": r"\btrain", "Fine-tuning": r"fine[- ]?tun|\blora\b|\bpeft\b|\brlhf\b|\bdpo\b", "Conversion": r"\bconver(t|sion)|export", "Quantization": r"quanti[sz]", "Inference optimization": r"inferen|optimi[sz]|accelerat", "Deployment": r"deploy|serving|\bserve", "Testing and debugging": r"\btest|debug|\beval",
    "AI app plugins": r"chatgpt|obsidian|wordpress|notion|figma|slack", "Agent plugins": r"claude|\bagents?\b|codex|gemini cli", "IDE plugins": r"vs ?code|jetbrains|intellij|neovim|visual studio|\bide\b", "Browser extensions": r"(chrome|firefox|browser)[- ](extension|add-?on)|firefox", "Plugin frameworks": r"framework|template|boilerplate|\bsdk\b", "Plugin registries": r"registry|marketplace|collection|directory",
    "Formats": r"format|\bspec(ification)?\b|standard|skill\.md|agents\.md", "Package managers": r"package manager|manag|\bsync", "Registries": r"registry|marketplace|directory|catalog|\bhub\b", "Installers": r"install|\bcli\b|\bnpx\b", "Validation": r"validat|\blint|\btest", "Security scanning": r"security|scan|audit",
    "Agent harnesses": r"harness", "Sandboxing": r"sandbox|isolat|micro ?vm", "Permission systems": r"permission|polic|access control", "Runtimes": r"runtime", "Context management": r"\bcontext", "Evaluation harnesses": r"\beval|benchmark", "Computer-use infrastructure": r"computer[- ]use|desktop", "Human approval": r"approval|human[- ]in",
    "Local runtimes": r"\blocal|ollama|desktop|offline", "Inference engines": r"inference|engine|llama\.?cpp|vllm", "Model servers": r"\bserv(er|ing)\b|\bapi\b", "CPU inference": r"\bcpus?\b", "GPU inference": r"\bgpus?\b|\bcuda\b|nvidia", "Edge inference": r"\bedge\b|mobile|android|\bios\b|raspberry|on[- ]device|browser|webgpu", "Distributed inference": r"distribut|cluster|multi[- ]gpu", "Model management": r"manag|download|\bhub\b",
    "Evaluation": r"\beval|benchmark|leaderboard", "Multimodal": r"multi[- ]?modal|vision[- ]language", "Speech": r"speech|voice|audio", "Vision": r"\bimages?\b|vision|video", "Code": r"\bcod(e|ing)\b|programming|software",
    "Embedded": r"embedded|in[- ]process|sqlite|\blocal", "Server": r"\bserver|distribut|scalab|cluster", "Managed": r"managed|cloud|serverless", "Postgres extensions": r"postgres|pgvector",
    "Frameworks": r"framework|library|toolkit", "Document loaders": r"load|pars|ingest|\bpdf|document", "Chunking": r"chunk|split", "Embedding pipelines": r"embedding", "Rerankers": r"re-?rank",
    "Model benchmarks": r"benchmark|leaderboard", "Agent evaluations": r"\bagents?\b", "Coding benchmarks": r"\bcod(e|ing)\b|swe-?bench", "Reasoning": r"reason|\bmath", "Hallucination": r"hallucinat|factual|faithful",
    "Tracing": r"\btrac(e|es|ing)\b|opentelemetry|observab", "Logging": r"\blog(s|ging)?\b", "Cost tracking": r"\bcosts?\b|token (usage|count)|spend|budget", "Production evaluation": r"\beval|monitor",
    "Prompt injection": r"prompt[- ]injection|jailbreak", "Guardrails": r"guard", "Red teaming": r"red[- ]team|adversarial|pentest", "Policy enforcement": r"polic|governance|complian|permission", "Model security": r"security|vulnerab|scan|safety",
    "Model APIs": r"\bapis?\b|gateway|proxy|router", "Inference platforms": r"inference|platform", "Model hosting": r"host|deploy|\bserv", "GPU inference ": "", "GPU clouds": r"\bcloud\b|\bgpu\b", "Accelerators": r"\bgpus?\b|\btpus?\b|\bnpus?\b|\bcuda\b|accelerat", "Distributed training": r"distribut|parallel|multi[- ]gpu|deepspeed|cluster", "Serverless GPU": r"serverless",
    "Papers": r"\bpapers?\b|arxiv|survey", "Technical reports": r"report", "Implementations": r"implement|official (code|repo)|code for|pytorch",
    "Chat UI": r"\bchat", "Generative UI": r"generative[- ]ui|artifact", "Streaming": r"stream", "Templates": r"template|starter|boilerplate|kit\b",
    "Short-term": r"short[- ]term|session|\bcontext", "Long-term": r"long[- ]term|persist|\bmemor", "Vector": r"vector|embedding|semantic", "Graph": r"\bgraph", "Shared": r"shared|\bteams?\b|multi[- ]?agent|sync",
    "Speech recognition": r"speech[- ](recognition|to[- ]text)|transcri|whisper|\bstt\b|\basr\b", "Speech synthesis": r"text[- ]to[- ]speech|\btts\b|speech synth", "Voice cloning": r"clon", "Real-time voice": r"real[- ]?time|streaming|voice (agent|assistant)|phone", "Diarization": r"diari[sz]",
}


@lru_cache(maxsize=64)
def _rules(category: str) -> tuple[list[tuple[Facet, Any]], list[tuple[str, re.Pattern[str]]]]:
    cat, facets, topics = BY_SLUG[category], [], []
    for f in cat.facets:
        rule = RULES.get(f.key)
        if rule is None or f.key in SKIP.get(category, ()):
            continue
        if isinstance(rule, str) == (f.type == "bool"):
            facets.append((f, re.compile(rule) if isinstance(rule, str) else [
                (option, re.compile(p)) for option, p in rule.items() if option in f.options]))
    if category != "models":  # Hugging Face's own task decides there
        for name in cat.subcategories:
            if pattern := TOPICS.get(name, re.escape(name.lower().removesuffix("s"))):
                topics.append((slugify(name), re.compile(pattern)))
    return facets, topics

# Sources write a human language as a two-letter code, a three-letter code or a name. One spelling of each is kept.
TONGUES = {word: words.split()[0] for words in (
    "en eng english", "es spa spanish castilian", "de deu ger german", "fr fra fre french", "zh zho chi cmn chinese mandarin mandarin-chinese",
    "ar ara arb arabic standard-arabic", "cs ces cze czech", "ja jpn japanese", "ko kor korean", "pt por portuguese", "ru rus russian", "it ita italian",
    "nl nld dut dutch flemish", "pl pol polish", "tr tur turkish", "hi hin hindi", "bn ben bengali bangla", "el ell gre greek modern-greek", "ga gle irish",
    "eu eus baq basque", "cy cym wel welsh", "fi fin finnish", "sl slv slovenian slovene", "bg bul bulgarian", "id ind indonesian", "fa fas per pes persian farsi",
    "af afr afrikaans", "am amh amharic", "as asm assamese", "ca cat catalan valencian", "da dan danish", "he heb hebrew", "hu hun hungarian",
    "sq sqi alb albanian", "et est ekk estonian", "sv swe swedish", "lv lav lvs latvian", "az aze azerbaijani", "be bel belarusian", "hr hrv croatian",
    "vi vie vietnamese", "sk slk slo slovak", "bs bos bosnian", "gu guj gujarati", "mk mkd mac macedonian", "lt lit lithuanian", "gl glg galician",
    "ro ron rum romanian moldavian", "th tha thai", "uk ukr ukrainian", "mt mlt maltese", "ta tam tamil", "te tel telugu", "mr mar marathi", "ml mal malayalam",
    "kn kan kannada", "pa pan punjabi panjabi", "ur urd urdu", "ne nep npi nepali", "si sin sinhala", "sr srp serbian", "is isl ice icelandic",
    "no nor norwegian", "nb nob norwegian-bokmål", "nn nno norwegian-nynorsk", "sw swa swh swahili", "ha hau hausa", "yo yor yoruba", "ig ibo igbo", "zu zul zulu",
    "xh xho xhosa", "so som somali", "ms msa may zsm malay", "tl tgl tagalog", "my mya bur burmese", "km khm khmer", "lo lao", "ka kat geo georgian",
    "hy hye arm armenian", "kk kaz kazakh", "uz uzb uzn uzbek", "mn mon khk mongolian", "eo epo esperanto", "la lat latin", "lb ltz luxembourgish",
    "fo fao faroese", "mi mri mao maori", "or ori ory odia oriya", "sa san sanskrit", "ps pus pashto", "ku kur kurdish", "ba bak bashkir", "tt tat tatar",
    "br bre breton", "jv jav javanese", "su sun sundanese", "ak aka akan", "bm bam bambara", "rw kin kinyarwanda", "bo bod tib tibetan",
) for word in words.split()}


def tongue(value: Any) -> str:
    """The short code of a human language, or the source's own word where we know no code."""
    word = re.sub(r"\s*\(.*?\)", "", str(value).strip().lower())
    return TONGUES.get(re.sub(r"[\s_]+", "-", word), word)


def derive(rec: dict[str, Any]) -> None:
    """Add what is missing to a listing, in place. Safe to run again: earlier additions are replaced."""
    old = rec.get("attributes") or {}
    attrs = {k: v for k, v in old.items() if k not in (*(old.get("derived") or ()), "derived")}
    text = " ".join([str(rec.get("name") or ""), str(rec.get("summary") or ""), *(rec.get("tags") or [])]).lower()
    source, added = rec.get("source"), {}
    if "datasets" in (rec.get("categories") or ()) and isinstance(attrs.get("languages"), list):
        attrs["languages"] = [w for w in dict.fromkeys(map(tongue, attrs["languages"])) if w]
    subs = [s for s in rec.get("subcategories") or []]
    for category in rec.get("categories") or []:
        if category not in BY_SLUG:
            continue
        facets, topics = _rules(category)
        keys = {f.key: f for f in BY_SLUG[category].facets}
        if category == "models":
            if "comfy" in f"{rec.get('publisher') or ''} {rec.get('name') or ''}".lower():
                # Repacked bundles hold several copies of one model: their total says nothing about its size.
                attrs.pop("parameters_b", None)
                continue
            if set(subs) <= {"domain-specific"}:
                subs = list(dict.fromkeys(MODEL_TOPICS[t] for t in rec.get("tags") or () if t in MODEL_TOPICS)) or subs
            subs += [slug for slug, words in MODEL_WORDS.items() if slug not in subs and words.search(text)]
            if not attrs.get("tasks") and (tasks := [TOPIC_TASKS[s] for s in subs if s in TOPIC_TASKS]):
                added["tasks"] = list(dict.fromkeys(tasks))
            added.update(_model(str(attrs.get("hf_id") or rec.get("name") or ""), attrs))
        for f, rule in facets:
            if attrs.get(f.key) not in (None, "", []) or f.key in added:
                continue
            if f.type == "bool":
                if rule.search(text):
                    added[f.key] = True
            elif found := [option for option, p in rule if p.search(text)]:
                added[f.key] = found[0] if f.type == "enum" else found
        for key, table in (("languages", SOURCE_LANGUAGE), ("registry", SOURCE_REGISTRY), ("host", SOURCE_HOST)):
            if key in keys and key not in SKIP.get(category, ()) and not attrs.get(key) and table.get(source):
                added[key] = [table[source]]
        if "source_available" in keys and "source_available" not in attrs and rec.get("repo_url") and rec.get("license_class") == "open-source":
            added["source_available"] = True
        subs += [slug for slug, p in topics if slug not in subs and p.search(text)][:4]
    added = {k: v for k, v in added.items() if attrs.get(k) in (None, "", [])}
    rec["attributes"] = {**attrs, **added, **({"derived": sorted(added)} if added else {})}
    rec["subcategories"] = subs


async def derive_saved(db: Any, batch: int = 500) -> dict[str, int]:
    """Work the facts out again for every listing already in the database."""
    from sqlalchemy import select

    from app.models.catalogue import CatalogueResource as Resource

    keys = ("name", "summary", "tags", "source", "publisher", "categories", "subcategories", "attributes", "repo_url", "license_class")
    checked = changed = 0
    last = None
    while True:
        query = select(Resource).order_by(Resource.id).limit(batch)
        rows = (await db.scalars(query if last is None else query.where(Resource.id > last))).all()
        if not rows:
            return {"checked": checked, "changed": changed}
        last = rows[-1].id
        for r in rows:
            rec = {k: getattr(r, k) for k in keys}
            if (kept := shelves(rec)) != list(r.categories or []):  # saved before the registries were read more strictly
                changed += 1
                if not kept:
                    r.hidden = True
                    continue
                rec["categories"] = r.categories = kept
                r.resource_type = r.resource_type if r.resource_type in kept else kept[0]
            derive(rec)
            before = (r.attributes or {}, list(r.subcategories or []))
            if (rec["attributes"], rec["subcategories"]) != before:
                r.attributes, r.subcategories = rec["attributes"], rec["subcategories"]
                changed += 1
        checked += len(rows)
        await db.commit()
        db.expunge_all()


def merge(old: dict[str, Any], new: dict[str, Any], same_source: bool) -> dict[str, Any]:
    """Join the attributes of two sources. What a source states always beats what was worked out here."""
    def split(attrs: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
        names = set(attrs.get("derived") or ())
        return ({k: v for k, v in attrs.items() if k not in names and k != "derived"}, {k: attrs[k] for k in names if k in attrs})

    (old_said, old_guess), (new_said, new_guess) = split(old or {}), split(new or {})
    said = {**old_said, **new_said} if same_source else {**new_said, **old_said}
    guess = {k: v for k, v in {**old_guess, **new_guess}.items() if k not in said}
    return {**said, **guess, **({"derived": sorted(guess)} if guess else {})}
