"""Turn a practical request into structured filters.

"best 3B open-weight coding models that run on CPU" becomes::

    category=models, parameters_b<=3.5, availability=open-weight,
    tasks=coding, hardware=cpu, text="best"

The parser only extracts what it recognises with confidence; everything else
stays as free text for full-text search. Callers apply the filters. When these
leave less than a page of results, listings that contain the typed words follow
the exact matches, because many listings do not state every attribute.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from app.catalogue.identity import WORD, fold
from app.catalogue.taxonomy import CATEGORIES, FREE_GPU

# Longest phrases first so "coding agents" wins over "agents".
_CATEGORY_PHRASES: list[tuple[str, str]] = sorted(
    ((kw, c.slug) for c in CATEGORIES for kw in (*c.keywords, c.name.lower())),
    key=lambda p: -len(p[0]),
)

# phrase -> (facet key, value). Checked as whole words, longest first.
_SYNONYMS: dict[str, tuple[str, Any]] = {
    "open-weight": ("availability", "open-weight"),
    "open weight": ("availability", "open-weight"),
    "open weights": ("availability", "open-weight"),
    "hosted": ("availability", "hosted"),
    "api": ("availability", "hosted"),
    "cpu": ("hardware", "cpu"),
    "on cpu": ("hardware", "cpu"),
    "apple silicon": ("hardware", "apple-silicon"),
    "mac": ("hardware", "apple-silicon"),
    "nvidia": ("hardware", "nvidia-gpu"),
    "gpu": ("hardware", "nvidia-gpu"),
    "edge": ("hardware", "edge"),
    "coding": ("tasks", "coding"),
    "code": ("tasks", "coding"),
    "reasoning": ("tasks", "reasoning"),
    "math": ("tasks", "math"),
    "vision": ("tasks", "vision"),
    "ocr": ("tasks", "ocr"),
    "embedding": ("tasks", "embedding"),
    "embeddings": ("tasks", "embedding"),
    "reranking": ("tasks", "reranking"),
    "reranker": ("tasks", "reranking"),
    "stt": ("tasks", "stt"),
    "speech-to-text": ("tasks", "stt"),
    "speech to text": ("tasks", "stt"),
    "transcription": ("tasks", "stt"),
    "asr": ("tasks", "stt"),
    "tts": ("tasks", "tts"),
    "text-to-speech": ("tasks", "tts"),
    "text to speech": ("tasks", "tts"),
    "translation": ("tasks", "translation"),
    "image generation": ("tasks", "image-generation"),
    "video generation": ("tasks", "video-generation"),
    "gguf": ("quantizations", "gguf"),
    "mcp": ("mcp_support", True),
    "supports mcp": ("mcp_support", True),
    "skills": ("skills_support", True),
    "custom skills": ("skills_support", True),
    "self-hosted": ("deployment", "self-hosted"),
    "self hosted": ("deployment", "self-hosted"),
    "local": ("deployment", "local"),
    "locally": ("deployment", "local"),
    "headless": ("headless", True),
    "control a browser": ("browser_use", True),
    "browser control": ("browser_use", True),
    "terminal": ("surfaces", "terminal"),
    "postgresql": ("_text", "postgres"),
    "postgres": ("_text", "postgres"),
    "pdf": ("_text", "pdf"),
    "pdfs": ("_text", "pdf"),
    "free": ("pricing", "free"),
    "open source": ("license_class", "open-source"),
    "open-source": ("license_class", "open-source"),
}
_SYNONYM_PHRASES = sorted(_SYNONYMS, key=len, reverse=True)

# The many ways to ask for the same thing, rewritten to the one phrase the tables below know.
_MAKE = r"generat(?:e|es|ing|or|ors|ion)|creat(?:e|es|ing|or|ors|ion)|mak(?:e|es|ing|er|ers)|synthesis"
_PICTURE = r"(?:images?|pictures?|photos?|artworks?|illustrations?)"
_CLIP = r"(?:videos?|movies?|animations?)"
_ARTICLE = r"(?:(?:an?|some|new|my|realistic)\s+)*"


def _asks_for(thing: str, before: str) -> re.Pattern[str]:
    return re.compile(rf"\b(?:{before}[- ]?(?:to|2)[- ]?{thing}|{thing}[- ](?:{_MAKE})|(?:{_MAKE}|draw|drawing)\s+{_ARTICLE}{thing})\b")


_REWRITES = [(_asks_for(_PICTURE, "(?:text|image|prompt)"), " image generation "),
             (_asks_for(_CLIP, "(?:text|image|prompt)"), " video generation "),
             (re.compile(r"\b(?:ai )?art generat(?:or|ors|ion)\b"), " image generation "),
             (re.compile(r"\b(?:text|txt)[- ]?(?:to|2)[- ]?(?:speech|voice|audio)\b|\b(?:speech|voice) (?:synthesis|generat(?:ion|or|ing))\b"), " text to speech "),
             (re.compile(r"\b(?:speech|voice|audio)[- ]?(?:to|2)[- ]?text\b|\bspeech recognition\b|\btranscrib(?:e|er|ing)\b"), " speech to text ")]

SPOKEN = {"speech to text": {"tasks": ["stt"], "functions": ["stt"], "subcategories": ["speech-recognition", "speech-to-text"]},
          "text to speech": {"tasks": ["tts"], "functions": ["tts"], "subcategories": ["speech-synthesis", "text-to-speech"]}}

# Which facets make sense for which categories; filters outside the chosen
# category are dropped rather than producing empty results.
_FACET_CATEGORIES: dict[str, set[str]] = {}
for _c in CATEGORIES:
    for _f in _c.all_facets:
        _FACET_CATEGORIES.setdefault(_f.key, set()).add(_c.slug)

_MOST, _LEAST = r"under|below|less than|smaller than|<=?|up to|max(?:imum)?|at most", r"over|above|more than|larger than|bigger than|>=?|at least|min(?:imum)?"
_SIZE = re.compile(rf"(?:\b|(?<=\s)|^)(?:({_MOST})\s*|({_LEAST})\s*)?(\d+(?:\.\d+)?)\s*([bmt])\b(\+)?(?!\s*(?:context|tokens?|ctx))(?:\s*param\w*)?")
_GB = r"(\d+(?:\.\d+)?)\s*(?:gb|gigs?|gigabytes?)"
_GPU = r"(?:v-?ram|gpu(?:\s*(?:memory|ram|vram))?|graphics(?:\s*card)?|nvidia(?:\s*gpu)?|amd(?:\s*gpu)?|cuda)"
_VRAM = re.compile(rf"(?:\b(?:{_MOST})\s*)?\b{_GB}\s*(?:of\s*)?{_GPU}\b|\b(?:(?:amd|nvidia)\s*)?(?:v-?ram|gpu(?:\s*memory)?)\s*(?:of|with|is|:|=)?\s*{_GB}\b")
_RAM = re.compile(rf"(?:\b(?:{_MOST})\s*)?\b{_GB}\s*(?:of\s*)?(?:system\s*|unified\s*)?(?:ram|memory|laptop|computer|machine|pc|mac(?:book)?)\b|\bram\s*(?:of|with|is|:|=)?\s*{_GB}\b")
# Memory of common cards, in GB, for people who name the card.
_CARDS = {"b200": 192, "h200": 141, "h100": 80, "a100": 80, "rtx pro 6000": 96, "l40s": 48, "a6000": 48, "rtx 6000": 48, "rtx 5090": 32, "5090": 32,
          "v100": 16, "t4": 16, "rtx 4090": 24, "4090": 24, "rtx 3090": 24, "3090": 24, "rtx 5080": 16, "rtx 4080": 16, "rtx 4070": 12, "rtx 3060": 12}
_CARD = re.compile(r"\b(?:(\d)\s*x\s*)?(" + "|".join(sorted(map(re.escape, _CARDS), key=len, reverse=True)) + r")\b")
# GPU time that costs nothing. It is a thing of its own: a free service with paid GPUs is not one.
_FREE_GPU = re.compile(r"\b(?:free (?:(?:cloud|online|hosted|remote|unlimited|ai) )?(?:gpus?|graphics cards?)|(?:gpus?|graphics cards?) (?:for )?free)\b"
                       r"(?: (?:cloud|compute|computing|hours?|time|credits?|access|servers?|services?|providers?|platforms?|websites?|sites?|online|rental))*")
_LOW_VRAM = re.compile(r"\blow[- ]?(?:vram|memory|resource)\b")
_STOP = {
    "best", "top", "good", "the", "a", "an", "for", "that", "which", "can", "with", "and", "or", "of", "in",
    "on", "to", "run", "runs", "running", "support", "supports", "using", "use", "find", "show", "me", "i",
    "need", "want", "some", "any", "tools", "tool", "have", "my", "machine", "computer", "pc",
}


@dataclass
class ParsedQuery:
    text: str
    category: str | None = None
    filters: dict[str, list[Any]] = field(default_factory=dict)
    ranges: dict[str, tuple[float | None, float | None]] = field(default_factory=dict)
    terms: list[str] = field(default_factory=list)
    # What the things looked for do, beyond the words: facts and topics, any of which is enough. Inside one kind this narrows the
    # results; without a kind it adds what does the job under another name ("image generator" also finds image models).
    does: dict[str, list[str]] = field(default_factory=dict)

    @property
    def understood(self) -> bool:
        return bool(self.category or self.filters or self.ranges)

    def to_dict(self) -> dict[str, Any]:
        return {
            "text": self.text,
            "category": self.category,
            "filters": self.filters,
            "ranges": {k: list(v) for k, v in self.ranges.items()},
        }


def _has(text: str, phrase: str) -> bool:
    return re.search(rf"(?<![\w-]){re.escape(phrase)}(?![\w-])", text) is not None


def _remove(text: str, phrase: str) -> str:
    return re.sub(rf"(?<![\w-]){re.escape(phrase)}(?![\w-])", " ", text)


# With fewer exact matches than this, a search also lists what matches the typed words.
BROADEN_BELOW = 24


def typed_words(raw: str) -> str:
    """The words as typed, without filler such as "best" or "for"."""
    return " ".join(w for w in WORD.findall(fold((raw or "").lower())) if w not in _STOP)


def _tidy(text: str) -> str:
    """Mend small slips in words this parser knows ("genrating modles")."""
    def mend(m: re.Match[str]) -> str:
        w = m.group(0)
        return w if w in _KNOWN else next((k for k in _KNOWN_LIST if _slip(w, k)), w)

    return " ".join(re.sub(r"\b[a-z]{5,}\b", mend, text).split())


def _settle(text: str) -> str:
    """One phrase per wish: "generate images", "text to image" and "image generator" all ask for image generation."""
    for pattern, phrase in _REWRITES:
        text = pattern.sub(phrase, text)
    return " ".join(text.split())


def wish(q: str) -> tuple[str | None, str]:
    """Whether the words ask for something that makes images or videos ("image", "video"), and the words that are left."""
    text = _settle(_tidy(q.lower()))
    for kind in ("image", "video"):
        if f"{kind} generation" in text:
            return kind, " ".join(text.replace(f"{kind} generation", " ").split())
    return None, q


def _slip(typed: str, known: str) -> bool:
    """The same first and last letter, and either the letters in another order or one of them missing or doubled."""
    if typed[0] != known[0] or typed[-1] != known[-1] or abs(len(typed) - len(known)) > 1:
        return False
    if len(typed) == len(known):
        return sorted(typed) == sorted(known)
    short, long = sorted((typed, known), key=len)
    return any(long[:i] + long[i + 1:] == short for i in range(1, len(long) - 1))


_KNOWN = {w for p in (*_SYNONYMS, *(kw for kw, _ in _CATEGORY_PHRASES)) for w in re.findall(r"[a-z]{5,}", p)} | {
    "image", "images", "picture", "pictures", "photo", "photos", "video", "videos", "speech", "voice", "audio", "music", "generate", "generating",
    "generator", "generation", "create", "creating", "creator", "making", "model", "models", "agent", "agents", "server", "servers"}
_KNOWN_LIST = sorted(_KNOWN)


def _read_machine(text: str, parsed: ParsedQuery) -> str:
    """"80 GB GPU and 248 GB RAM", "2x 4090": the memory a model may need. A graphics card's memory
    decides when there is one; without a card, three quarters of the RAM is free for a model."""
    card, gpu = _CARD.search(text), _VRAM.search(text)
    amount = float(gpu.group(1) or gpu.group(2)) if gpu else None
    if card:
        amount = amount or _CARDS[card.group(2)] * int(card.group(1) or 1)
        parsed.filters["hardware"] = ["nvidia-gpu"]
        text = text.replace(card.group(0), " ", 1)
    if gpu:
        parsed.filters["hardware"] = ["amd-gpu" if "amd" in gpu.group(0) else "nvidia-gpu"]
        text = text.replace(gpu.group(0), " ", 1)
    if ram := _RAM.search(text):
        amount = amount or round(float(ram.group(1) or ram.group(2)) * 0.75, 1)
        text = text.replace(ram.group(0), " ", 1)
    if amount:
        parsed.ranges["min_vram_gb"] = (None, amount)
        if "hardware" in parsed.filters:  # the maker's name was only part of describing the card
            text = re.sub(r"\b(nvidia|amd|gpus?|cuda)\b", " ", text)
    return text


def _remove_models_word(text: str) -> str:
    phrase = next((p for p, slug in _CATEGORY_PHRASES if slug == "models" and _has(text, p)), None)
    return _remove(text, phrase) if phrase else text


def parse_query(raw: str, category: str | None = None) -> ParsedQuery:
    typed = _tidy(fold((raw or "").lower()))
    text = _settle(typed)
    parsed = ParsedQuery(text="", category=category)
    extra_terms: list[str] = []

    def find_category(text: str) -> tuple[str | None, str]:
        found = next(((slug, _remove(text, phrase)) for phrase, slug in _CATEGORY_PHRASES if _has(text, phrase)), None)
        return found or (None, text)

    if parsed.category in (None, "models"):
        # Read the machine first: in "80 GB GPU" the last word is not the GPU cloud category.
        machine = ParsedQuery(text="", category="models")
        rest = _read_machine(text, machine)
        wanted = parsed.category or find_category(rest)[0] or "models"
        if machine.ranges and wanted == "models" and not re.search(r"\b(cloud|rent\w*|hosting|providers?)\b", text):
            parsed.category, parsed.filters, parsed.ranges = "models", machine.filters, machine.ranges
            text = _remove_models_word(rest)
    if parsed.category in (None, "compute") and _FREE_GPU.search(text):
        parsed.category, parsed.filters["free_gpu"], text = "compute", list(FREE_GPU), _FREE_GPU.sub(" ", text)
    if parsed.category is None:
        if (spoken := next((p for p in ("text to speech", "speech to text") if p in text), None)):
            # "speech" alone is the voice category; with "model" the models that do it are meant.
            wants_model = re.search(r"\bmodels?\b", text)
            parsed.category = "models" if wants_model else "voice"
            text = _remove_models_word(text) if wants_model else text.replace(spoken, " ")
            if not wants_model:
                parsed.does = SPOKEN[spoken]
        else:
            parsed.category, text = find_category(text)
            if parsed.category is None:
                kind, rest = wish(typed)
                if kind and not typed_words(rest):
                    parsed.does = {"tasks": [f"{kind}-generation"], "subcategories": [f"{kind}-generation"]}
                text = typed  # apps, skills and connectors make images too: search all of them by the words
    m = _SIZE.search(text)
    if m and (parsed.category in (None, "models")):
        value = float(m.group(3)) * {"m": 0.001, "b": 1, "t": 1000}[m.group(4)]
        # A plain "70B" means about 70B: neither 8B nor 120B.
        parsed.ranges["parameters_b"] = ((None, value) if m.group(1) else (value, None) if m.group(2) or m.group(5)
                                         else (round(value * 0.8, 3), round(value * 1.2, 3)))
        parsed.category = parsed.category or "models"
        text = text[: m.start()] + " " + text[m.end():]

    if "min_vram_gb" in parsed.ranges:
        pass
    elif _LOW_VRAM.search(text):
        parsed.ranges["min_vram_gb"] = (None, 8.0)
        text = _LOW_VRAM.sub(" ", text)

    for phrase in _SYNONYM_PHRASES:
        if not _has(text, phrase):
            continue
        key, value = _SYNONYMS[phrase]
        text = _remove(text, phrase)
        if key == "_text":
            extra_terms.append(value)
            continue
        values = parsed.filters.setdefault(key, [])
        if value not in values:
            values.append(value)

    if parsed.category == "tools":  # apps say what they do under another name than models
        does = {"image-generation": "image", "video-generation": "video", "stt": "stt", "tts": "tts", "ocr": "ocr", "translation": "translation"}
        if found := [does[t] for t in parsed.filters.get("tasks", ()) if t in does]:
            parsed.filters.pop("tasks")
            parsed.filters["functions"] = found
    # "coding agents" is a category; "coding" then must not also become tasks=coding.
    if parsed.category == "coding-agents":
        parsed.filters.pop("tasks", None)
    if parsed.category:
        for key in list(parsed.filters):
            if parsed.category not in _FACET_CATEGORIES.get(key, {parsed.category}):
                # Keep the word as text instead of an impossible filter.
                extra_terms.extend(str(v) for v in parsed.filters.pop(key) if not isinstance(v, bool))
        for key in list(parsed.ranges):
            if parsed.category not in _FACET_CATEGORIES.get(key, set()):
                parsed.ranges.pop(key)

    words = [w for w in WORD.findall(text) if w not in _STOP]
    parsed.terms = words + extra_terms
    parsed.text = " ".join(parsed.terms)
    return parsed
