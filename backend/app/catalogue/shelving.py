"""Which category a repository belongs in, told from its topics, name and description alone.

For collections that cover all of GitHub and know nothing of our categories (``scripts/build_archive.py``). An entry has to say
that it is about AI; topics decide first, the narrow ones before the broad ones, then what the description says it is.
"""

from __future__ import annotations

import re
from collections.abc import Iterator
from functools import lru_cache
from typing import Any

from app.catalogue import ecosystem
from app.catalogue.live_more import _ADULT, about_ai

# Topics that say what a thing is, whatever else it is about.
FIRST = {
    "mcp-servers": "mcp-server mcp-servers mcp-tools model-context-protocol-servers model-context-protocol-server",
    "skills": "agent-skills claude-skills claude-code-skills codex-skills claude-skill claude-code-skill ai-skills openclaw-skills agent-skill",
    "plugins": "claude-code-plugin claude-code-plugins chatgpt-plugin opencode-plugin plugin-marketplace",
    "workflows": "n8n-workflow n8n-workflows n8n-template n8n-templates comfyui-workflow comfyui-workflows",
}
# Topics as broad as a whole category.
LAST = {
    "integrations": "ai-integration chatgpt-bot chatgpt-telegram-bot chatgpt-discord-bot n8n-nodes n8n-community-node-package mcp-client",
    "workflows": "agentic-workflow agentic-workflows ai-pipeline ai-workflows n8n",
    "agents": "ai-agents ai-agent autonomous-agents autonomous-agent llm-agent agentic-ai agentic agents-ai conversational-ai chatbot chatbots "
        "ai-assistant virtual-assistant voice-assistant rasa-chatbot",
    "models": "pretrained-models pretrained-model foundation-models foundation-model large-language-model vision-language-model diffusion-models "
        "diffusion-model gan gans",
    "research": "arxiv iccv2025 cvpr cvpr2024 cvpr2025 cvpr2026 iccv neurips iclr icml acl eccv iclr2026 awesome-ai awesome-llm survey",
    "datasets": "dataset datasets benchmark-dataset",
    "mcp-servers": "mcp model-context-protocol",
    "coding-agents": "claude-code codex github-copilot copilot codex-cli cursor-ai",
    "tools": "ai-tools llm-tools image-generation text-to-image video-generation text-to-video ai-writing image-upscaling background-removal ai-art "
        "stable-diffusion generative-ai generative-art chatgpt openai gpt-4 gpt llm llms gemini claude ocr super-resolution artificial-intelligence ai genai "
        "deepseek",
}
_ITS_ABOUT = re.compile(r"^(ai|ml|llms?|gpt.*|chatgpt.*|openai.*|claude.*|gemini(-.*)?|deepseek.*|genai|mcp.*|rag|artificial-intelligence.*|machine-?learning.*|"
                        r"deep-?learning.*|(\w+-)?neural-networks?|generative-ai|large-language-models?|language-models?|huggingface.*|langchain.*|ollama.*|"
                        r"stable-diffusion.*|computer-vision|object-detection|nlp|natural-language-processing|reinforcement-learning.*|pytorch.*|tensorflow.*|"
                        r"keras.*|ai-.*|llm-.*|.*-llms?|.*-ai|agentic.*)$")
_COURSE = re.compile(r"\b(home ?work|assignments?|course ?work|coursera|udacity|udemy|edx|nanodegree|bootcamp|my (solutions?|notes|cv|resume|portfolio|blog|dotfiles)|"
                     r"solutions? (to|for|of) (the )?(exercises|course|assignment|coursera|cs\d+)|lecture notes|exam|final (year )?project|(college|university|school|"
                     r"semester|thesis|capstone|mini|course|class) project|leetcode|kaggle competition|personal (website|page|blog)|interview questions)\b", re.I)
_LEARNING = re.compile(r"\b(neural|deep[- ]learning|machine[- ]learning)\b", re.I)
_GAME = re.compile(r"\b(mobs?|minecraft|npcs?|enem(y|ies))\b", re.I)
# What a description says a thing is, when no topic does. The first that fits counts.
_SAYS = tuple((category, re.compile(rf"\b({words})\b", re.I)) for category, words in (
    ("mcp-servers", r"mcp servers?|model context protocol servers?|model context protocol \(mcp\) servers?"),
    ("skills", r"(agent|claude|codex|claude code) skills?|skills? for (claude|codex|ai agents?|coding agents?)"),
    ("vector-databases", r"vector (database|db|store|search engine)s?"),
    ("memory", r"(long-term|persistent|agent) memory|memory (layer|system|store) for"),
    ("rag", r"rag|retrieval[- ]augmented( generation)?|chat with (your )?(pdfs?|documents?|docs)"),
    ("voice", r"text[- ]to[- ]speech|speech[- ](to[- ]text|recognition|synthesis)|voice (cloning|assistants?|conversion)|tts|speaker (recognition|verification|diari[sz]ation)"),
    ("security", r"(prompt injections?|jailbreak\w*|red[- ]team\w*|guardrails?|adversarial (attacks?|examples?|robustness))"),
    ("observability", r"(llm|agent|token|model) (observability|monitoring|tracing|usage)"),
    ("evaluation", r"benchmark(s|ing)?|evaluat(ion|ing|e)( (framework|suite|toolkit|harness|of))?|leaderboard"),
    ("browsers", r"browser (automation|agents?|use)|web (agents?|scrap(er|ing))|computer[- ]use"),
    ("orchestration", r"multi[- ]agents?|agent (orchestrat\w+|swarms?|teams?)|swarm"),
    ("coding-agents", r"(coding|code) (agents?|assistants?|completion|review(er)?|generation)|pair programm\w+|claude code|codex|copilot|vibe coding"),
    ("low-code", r"(no|low)[- ]code|visual (builder|programming)|drag[- ]and[- ]drop"),
    ("workflows", r"(n8n|comfyui|automation) (workflows?|nodes?)|workflow automation|ai workflows?"),
    ("integrations", r"(slack|discord|telegram|whatsapp|wechat|teams|qq|line|twitter|email) (chat)?bot|home assistant|integration (with|for|of)"),
    ("plugins", r"(vs ?code|visual studio code|chrome|browser|firefox|jetbrains|raycast) extensions?|(neo)?vim|emacs|plugins?|add-?ons?|extension for"),
    ("local-inference", r"run (\w+ ){0,4}locally|local(ly)? (llms?|models?|inference)|llama\.cpp|ollama|on[- ]device|offline (ai|llms?)|inference engine|gguf"),
    ("providers", r"(llm|ai|openai|model) (gateway|proxy|router)|openai[- ]compatible|api (gateway|proxy)"),
    ("sdks", r"(sdk|api (client|wrapper)|client (library|for)|bindings?|wrapper (for|around|of))"),
    ("agents", r"(ai|autonomous|llm|intelligent|personal) (agents?|assistants?)|chat ?bots?|agents? (that|which|for|to)|agentic"),
    ("research", r"official (\w+ )?(implementation|code|repo(sitory)?)|(code|implementation|repo(sitory)?) (for|of|to) (the |our )?(\w+ )?paper|\[?(cvpr|iccv|eccv|neurips|nips|iclr|icml|"
                 r"acl|emnlp|naacl|aaai|ijcai|kdd|miccai|interspeech|icassp|icra|iros|corl|wacv|siggraph|tmlr|tpami)\b[ '’]*\d*|arxiv|papers?|survey|reading list"),
    ("datasets", r"data ?sets?|corpus|corpora|collection of (images|texts|data)"),
    ("tooling", r"fine[- ]?tun\w+|quanti[sz]\w+|train(ing|er)? (framework|toolkit|pipeline|library|code|scripts?)|mlops|annotation|label(l)?ing|hyperparameters?|"
                r"model (compression|serving|deployment|zoo)|experiment tracking|(machine|deep)[- ]learning (library|framework|toolkit|platform|toolbox|compiler)|automl|onnx|"
                r"neural networks? (library|framework)"),
    ("compute", r"gpus?|cuda|kubernetes|clusters?|distributed training"),
    ("ui", r"(web|chat|gradio|streamlit) ?(ui|interface|app|client)|webui|gui for"),
    ("frameworks", r"(framework|library|toolkit) (for|to)( \w+){0,3} (agents?|llms?|ai|applications?|apps)|(agent|llm|ai) (framework|library|toolkit)"),
    ("models", r"(pre-?trained|language|foundation|diffusion|vision|generative|multi-?modal|detection|segmentation|classification) (\w+ )?(models?|networks?)|(implementation|"
               r"reimplementation|re-implementation|pytorch|tensorflow|keras) (of|version|implementation)|(cnns?|gans?|transformers?|bert|yolo\w*|resnet|u-?net|lstm)"),
))


@lru_cache
def _table() -> dict[str, tuple[int, str]]:
    """Topic to (place in line, category)."""
    out: dict[str, tuple[int, str]] = {}
    # An embedding of anything is no vector database.
    lines = [(c, w) for c, some in FIRST.items() for w in some.split()] + [p for p in ecosystem.places() if p[1] != "embeddings"] + [(c, w) for c, some in LAST.items() for w in some.split()]
    for i, (category, word) in enumerate(lines):
        out.setdefault(word, (i, category))
    return out


def shelf(name: str, text: str | None, topics: list[str] | None) -> str | None:
    """The category, or None when it has nothing to do with AI, says too little or is somebody's homework."""
    text, tags = str(text or ""), [str(t).lower() for t in topics or []]
    if len(text) < 20 or not re.search(r"\w{3}", text) or ecosystem._EMPTY.search(text) or _COURSE.search(f"{name.replace('-', ' ')} {text}") \
            or _ADULT.search(f"{name} {text} {' '.join(tags)}"):
        return None
    table = _table()
    known = min((table[t] for t in tags if t in table), default=None)
    said = f"{name.replace('-', ' ').replace('_', ' ')}. {text}"
    of_itself = any(c in ecosystem.OF_ITSELF and words.search(said) for c, words in _SAYS)
    if not (of_itself or about_ai(name, text) or any(_ITS_ABOUT.match(t) for t in tags) or (known and known[1] in ecosystem.OF_ITSELF)):
        return None
    broad = known is None or known[1] in LAST
    if known and not broad:
        return known[1]
    if (found := next((c for c, words in _SAYS if words.search(said)), known[1] if known else None)) or not about_ai(name, text):
        return found
    return None if _GAME.search(said) else "research" if _LEARNING.search(said) else "tools"


# Keywords of packages about AI at large. Repositories about them come from a collection of its own.
WIDE = ("machine-learning deep-learning computer-vision nlp natural-language-processing pytorch tensorflow keras jax neural-network neural-networks transformers "
        "transformer huggingface object-detection image-classification image-segmentation reinforcement-learning recommender-system named-entity-recognition "
        "sentiment-analysis text-classification diffusers scikit-learn xgboost onnx llama anthropic claude-ai gemini-api gpt-3 gpt4 bert word-embeddings "
        "langchain-community langgraph llamaindex llama-index vercel-ai ai-sdk ai-sdk-provider pydantic-ai semantic-kernel litellm openrouter groq mistral "
        "chatgpt-cli claude-agent-sdk opencode openclaw cursor windsurf cline ai-coding vscode-ai prompt prompts prompt-engineering tokenizer tiktoken tokens "
        "embedding generative-models flux sora midjourney elevenlabs deepgram assemblyai").split()


def wide() -> Iterator[tuple[str, str]]:
    """(kind, word) of what is too broad for one category, so that every entry has to be sorted by itself."""
    broad = [w for _, w in topics()]
    small = {w for _, w in ecosystem.places()}
    yield from (("repositories", w) for w in broad)
    yield from (("packages", w) for w in dict.fromkeys([*broad, *WIDE]) if w not in small)


def read(kind: str, data: Any) -> tuple[list[ecosystem.Row], int]:
    """The entries of one answer about a broad word, each in the category it belongs in, and how many it held."""
    found = data.get(kind) if isinstance(data, dict) else None
    out = []
    for x in found if isinstance(found, list) else []:
        row = ecosystem.MAKERS[kind](x, "tools") if isinstance(x, dict) else None
        if row and (where := shelf(row["name"], row["summary"], x.get("topics") or x.get("keywords_array"))):
            # A package nothing more can be said about is something to build with, not an app.
            out.append({**row, "kind": "sdks" if kind == "packages" and where == "tools" else where})
    return out, len(found) if isinstance(found, list) else 0


def topics() -> Iterator[tuple[str, str]]:
    """(category, topic) of the large categories, for looking up what is new."""
    small = {w for _, w in ecosystem.places()}
    for table in (FIRST, LAST):
        yield from ((c, w) for c, some in table.items() for w in some.split() if w not in small)
