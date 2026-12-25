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

from app.catalogue.taxonomy import CATEGORIES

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

# Which facets make sense for which categories; filters outside the chosen
# category are dropped rather than producing empty results.
_FACET_CATEGORIES: dict[str, set[str]] = {}
for _c in CATEGORIES:
    for _f in _c.all_facets:
        _FACET_CATEGORIES.setdefault(_f.key, set()).add(_c.slug)

_SIZE = re.compile(r"\b(?:(under|below|less than|<=?|up to|max)\s*)?(\d+(?:\.\d+)?)\s*([bm])\b(?:\s*param\w*)?")
_VRAM = re.compile(r"\b(?:(?:under|below|less than|<=?|up to|max)\s*)?(\d+(?:\.\d+)?)\s*gb\s*(?:of\s*)?v?ram\b")
_LOW_VRAM = re.compile(r"\blow[- ]?(?:vram|memory|resource)\b")
_STOP = {
    "best", "top", "good", "the", "a", "an", "for", "that", "which", "can", "with", "and", "or", "of", "in",
    "on", "to", "run", "runs", "running", "support", "supports", "using", "use", "find", "show", "me", "i",
    "need", "want", "some", "any", "tools", "tool",
}


@dataclass
class ParsedQuery:
    text: str
    category: str | None = None
    filters: dict[str, list[Any]] = field(default_factory=dict)
    ranges: dict[str, tuple[float | None, float | None]] = field(default_factory=dict)
    terms: list[str] = field(default_factory=list)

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
    return " ".join(w for w in re.findall(r"[a-z0-9][a-z0-9.+#-]*", (raw or "").lower()) if w not in _STOP)


def parse_query(raw: str, category: str | None = None) -> ParsedQuery:
    text = " ".join((raw or "").lower().split())
    parsed = ParsedQuery(text="", category=category)
    extra_terms: list[str] = []

    if parsed.category is None:
        for phrase, slug in _CATEGORY_PHRASES:
            if _has(text, phrase):
                parsed.category = slug
                text = _remove(text, phrase)
                break

    m = _SIZE.search(text)
    if m and (parsed.category in (None, "models")):
        value = float(m.group(2)) / (1000 if m.group(3) == "m" else 1)
        # "3B" means about 3B: allow a little headroom (3.2B, 3.5B) but not 7B.
        parsed.ranges["parameters_b"] = (None, round(value * 1.2, 3))
        parsed.category = parsed.category or "models"
        text = text[: m.start()] + " " + text[m.end():]

    m = _VRAM.search(text)
    if m:
        parsed.ranges["min_vram_gb"] = (None, float(m.group(1)))
        text = text[: m.start()] + " " + text[m.end():]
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

    words = [w for w in re.findall(r"[a-z0-9][a-z0-9.+#-]*", text) if w not in _STOP]
    parsed.terms = words + extra_terms
    parsed.text = " ".join(parsed.terms)
    return parsed
