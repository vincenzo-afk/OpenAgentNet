"""Projects and packages for the smaller categories, from ecosyste.ms (open data, CC BY-SA 4.0).

It indexes repositories on GitHub, GitLab, Codeberg and others by topic, and packages of PyPI, npm, crates.io, Go, Maven,
NuGet, CRAN, Julia and dozens more by keyword. Both are asked for the words the live sources use already. An entry gets one
category: the first in ``ORDER`` whose words it has, narrow ones before broad ones.
"""

from __future__ import annotations

import re
from collections.abc import Iterator
from typing import Any
from urllib.parse import quote

from app.catalogue import facts, live, live_registries
from app.catalogue.live_more import _ADULT, about_ai

SOURCE = "ecosystems"
REPOSITORIES = "https://repos.ecosyste.ms/api/v1/topics/"
PACKAGES = "https://packages.ecosyste.ms/api/v1/keywords/"
PER_PAGE = 100
Row = dict[str, Any]

ORDER = ("skill-packaging", "memory", "vector-databases", "observability", "security", "browsers", "ui", "voice", "evaluation", "compute",
         "research", "low-code", "harness", "orchestration", "local-inference", "providers", "rag", "frameworks", "sdks", "tooling",
         "coding-agents")
# What these are about counts as AI by itself; anywhere else an entry has to say that it is.
OF_ITSELF = {"vector-databases", "voice"}
# Words too broad for whole pages of results that belong here, or another category's own.
BROAD = {"agent-skills", "claude-skills", "claude-code", "sandbox", "vector", "chat", "speech", "modal", "skills", "skill", "pii", "tts", "asr", "no-code", "agents",
         "llm", "openai", "chatgpt", "machine-learning", "chatbot", "streamlit", "gemini", "codex", "playwright", "llama", "anthropic", "ai-agent",
         "ai-agents", "transformers", "mcp"}
_MODELS = {"huggingface", "docker"}  # models and images, which have places of their own
# Topics that only this source is asked for.
MORE = {
    "low-code": "no-code-ai ai-workflow ai-automation visual-programming llm-app app-builder agent-builder text-to-sql comfyui",
    "sdks": "openai-sdk anthropic-sdk mistral-api chatgpt-api claude-api llm-sdk ollama-api huggingface-api openai-compatible function-calling "
        "tool-calling structured-output replicate-api mistralai cohere",
    "browsers": "ai-scraper browser-mcp chrome-devtools-mcp ai-web-scraper browser-agents web-agents computer-use-agent browserbase firecrawl "
        "crawl4ai desktop-automation",
    "harness": "agent-infrastructure ralph-loop claude-code-hooks claude-hooks microvm firecracker e2b agentic-coding agent-tools subagents",
    "orchestration": "agent-coordination agent-collaboration agent-workflow agent-protocol multiagent multi-agent-system crewai autogen "
        "swarm-intelligence llm-agents",
    "ui": "ai-ui chat-application llm-chat ai-chatbot chat-widget",
    "skill-packaging": "cursorrules",
    "memory": "ai-agent-memory context-management context-window agent-context knowledge-graphs temporal-knowledge-graph",
    "observability": "llm-ops token-tracking claude-usage prompt-engineering-tool ai-cost",
    "security": "llm-jailbreak ai-red-team red-teaming adversarial-machine-learning model-security agent-guardrails deepfake-detection ai-detection "
        "privacy-preserving-machine-learning",
    "evaluation": "llm-benchmarking agent-benchmark llm-as-a-judge llm-judge humaneval ai-testing",
    "compute": "gpu-cloud cluster-management slurm nvidia-docker tensorrt gpu-acceleration",
    "research": "paper-list emnlp acl2024 iclr2025 neurips-2024 icml-2024 aaai literature-search systematic-review",
    "providers": "free-llm free-llm-api bedrock vertex-ai amazon-bedrock groq-api together-ai litellm-proxy",
    "vector-databases": "ann-search vector-index vectordb opensearch vespa sqlite-vec",
    "frameworks": "agent-sdk openai-agents langchain4j spring-ai langchain-python langchain-js agno google-adk",
    "voice": "tts-engine asr-model voicebot voice-chat voice-recognition kokoro piper-tts vosk coqui-tts livekit audio-generation "
        "speaker-recognition speaker-verification voice-activity-detection",
    "local-inference": "llm-local local-llms offline-ai private-ai localai ollama-python llm-server openvino tflite webllm inference-engine",
    "rag": "rag-pipeline rag-system knowledge-base question-answering document-ai information-retrieval pdf-chat",
    "tooling": "finetuning-llms fine-tuning-llm model-compression knowledge-distillation automl hyperparameter-optimization experiment-tracking "
        "feature-store data-annotation dvc model-registry unsloth",
    "coding-agents": "ai-code-assistant code-generation ai-code-generation ai-developer-tools claude-code-cli ai-programming code-assistant copilot-chat "
        "ai-ide",
}
# Homework and copies: thousands of them, and nobody looks for one.
_EMPTY = re.compile(r"^(my |a |the )?(first|test|testing|demo|hello world|homework|assignment|practice|untitled|todo|tbd|coming soon|fork of|mirror of|"
                    r"created with|this is my|repository for my)\b", re.I)

# Accounts with a generated name (two random words and a number) copy popular AI projects, often to spread malware.
_GENERATED = re.compile(r"^[A-Za-z]{3,}-[a-z]{4,}\d{2,4}$")
# So do copies with a number behind the name of something known, by accounts nobody has heard of.
_NUMBERED = re.compile(r"-(?!(19|20)\d\d$)\d{3,4}$")
# Cheats for games and cracked programs often carry AI words, and malware.
_CHEAT = re.compile(r"\b(aim ?bots?|wall ?hacks?|undetect(ed|able)|cheats?|(mod|hack) menu|trainer 20\d\d|(external|game) trainer|spoofer|keygen|cracked|"
                    r"(free|license|activation) crack|(roblox|fivem|script) executor|auto ?farm|account generator)\b", re.I)


def generated(owner: str, stars: int) -> bool:
    return stars < 25 and bool(_GENERATED.match(owner))


def words(category: str) -> list[str]:
    """Every topic and package keyword we look for in this category anywhere else."""
    out: dict[str, None] = {}
    for table in (live.LOOKUPS, live_registries.LOOKUPS):
        for key in ("gh", "npm", "gl", "crates", "nuget", "packagist", "hex", "conda"):
            for word in table.get(category, {}).get(key, []):
                if re.fullmatch(r"[a-z0-9][a-z0-9.-]{2,40}", word) and word not in BROAD:
                    out[word] = None
    return list(dict.fromkeys([*out, *MORE.get(category, "").split()]))


def places() -> Iterator[tuple[str, str]]:
    """(category, word), every word once and with the narrowest category that has it."""
    seen: set[str] = set()
    for category in ORDER:
        for word in words(category):
            if word not in seen:
                seen.add(word)
                yield category, word


def address(kind: str, word: str, page: int, *, newest: bool = False) -> str:
    if kind == "packages":  # these come in an order of their own
        return f"{PACKAGES}{quote(word)}?per_page={PER_PAGE}&page={page}"
    return f"{REPOSITORIES}{quote(word)}?per_page={PER_PAGE}&page={page}&sort={'created_at' if newest else 'stargazers_count'}&order=desc"


def _belongs(category: str, name: str, text: str, tags: list[str]) -> bool:
    if len(text) < 20 or not re.search(r"\w{3}", text) or _EMPTY.search(text) or _ADULT.search(f"{name} {text} {' '.join(tags)}") \
            or _CHEAT.search(f"{name.replace('-', ' ')} {text}"):
        return False
    said = " ".join(t.replace("-", " ") for t in tags)
    return category in OF_ITSELF or about_ai(name, text) or bool(facts._AI.search(said))


def _short(text: Any, most: int = 200) -> str:
    line = re.sub(r"\s+", " ", re.sub(r"<[^>]{1,80}>|[\x00-\x1f]", " ", str(text or ""))).strip()
    return line if len(line) <= most else line[:most].rsplit(" ", 1)[0] + "…"


def repository(x: Row, category: str) -> Row | None:
    url, full = str(x.get("html_url") or ""), str(x.get("full_name") or "")
    text, tags = _short(x.get("description")), [str(t) for t in x.get("topics") or []]
    if x.get("fork") or x.get("archived") or x.get("private") or x.get("status") or "/" not in full or not url.startswith("https://"):
        return None
    owner, _, name = full.rpartition("/")
    stars = int(x.get("stargazers_count") or 0)
    if generated(owner, stars) or (stars < 3 and _NUMBERED.search(name)) or not _belongs(category, name, text, tags):
        return None
    host = re.sub(r"^www\.", "", url.split("/")[2]).split(".")[0]
    return {"kind": category, "source": SOURCE, "id": f"{host}/{full}", "name": name, "publisher": owner, "summary": text, "site": url, "repo": url,
            "license": x.get("license"), "pricing": "free" if x.get("license") else "unknown", "count": int(x.get("stargazers_count") or 0),
            "made": str(x.get("created_at") or "")[:19]}


def package(x: Row, category: str) -> Row | None:
    url, name, shop = str(x.get("registry_url") or ""), str(x.get("name") or ""), str(x.get("ecosystem") or "")
    text, tags = _short(x.get("description")), [str(t) for t in x.get("keywords_array") or []]
    if not name or not url.startswith("https://") or x.get("status") or shop in _MODELS or not _belongs(category, name, text, tags):
        return None
    repo = str(x.get("repository_url") or "")
    meta = x.get("repo_metadata") if isinstance(x.get("repo_metadata"), dict) else {}
    return {"kind": category, "source": SOURCE, "id": f"{shop}/{name}", "name": name, "publisher": meta.get("owner") or x.get("namespace") or shop, "summary": text,
            "site": url, "repo": repo if repo.startswith("https://") else None, "license": str(x.get("licenses") or "")[:40] or None,
            "pricing": "free", "count": 0, "rank": int(x.get("downloads") or 0) / 500, "made": str(x.get("created_at") or "")[:19]}


MAKERS = {"repositories": repository, "packages": package}


def read(kind: str, category: str, data: Any) -> tuple[list[Row], int]:
    """The entries of one answer that belong here, and how many it held."""
    found = data.get(kind) if isinstance(data, dict) else None
    found = found if isinstance(found, list) else []
    return [r for x in found if isinstance(x, dict) and (r := MAKERS[kind](x, category))], len(found)


# ------------------------------------------------------------ telling twins --
def marks(row: Row) -> set[str]:
    """What an entry can be known by. Two entries that share one of these are the same thing."""
    repo = re.sub(r"^https?://(www\.)?|\.git$|/$", "", str(row.get("repo") or "").lower())
    out = {f"i:{row['source']}|{row['id']}".lower()}
    if repo.count("/") == 2:
        # One repository often holds many skills or plugins, and then the name tells them apart.
        out.add(f"n:{repo}|{str(row['name']).lower()}" if row["kind"] in ("skills", "plugins") else f"r:{repo}")
    return out
