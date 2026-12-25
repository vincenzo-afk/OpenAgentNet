"""Deciding when two sources talk about the same model. Only exact matches of cleaned-up names count, never similar ones."""

from __future__ import annotations

import re
from collections import defaultdict
from collections.abc import Iterable
from typing import Any

from app.arena.registry import KNOWN_ORGS

EFFORT = r"none|minimal|low|medium|high|xhigh|max|promax|unknown|\d+k(?:-thinking)?|thinking"
_UNDERSCORE = re.compile(rf"_({EFFORT})$", re.I)
_SETTING = re.compile(rf"^(?:{EFFORT}|\d+k thinking|thinking[ -]\d+k|no[n]?[ -]thinking|high effort|FC|Prompt(?: \+ Thinking)?|FC thinking)$", re.I)
_BRACKET = re.compile(r"\s*\(([^()]*)\)$")
# Only in families where the ending is known to be a setting: "devstral-medium" and "kimi-k2-thinking" are models of their own.
_DASH = re.compile(r"^((?:gpt|o\d|claude|gemini|grok|chatgpt)[\w.-]*?)-(minimal|low|medium|high|xhigh|thinking-\d+k|no-thinking)$", re.I)
_CLAUDE = re.compile(r"^(claude-(?:[\w.]+-)*?[a-z]+-\d+(?:-\d+)*)-(thinking)$", re.I)
_CLAUDE_ORDER = re.compile(r"^claude-(\d)(-\d{1,2})?-(opus|sonnet|haiku)(?=-|$)")
_DATE = re.compile(r"-(20\d\d-\d\d-\d\d)$")
HF_URL = re.compile(r"^https?://huggingface\.co/(?!datasets/|spaces/|papers/|collections/)([\w.-]+/[\w.-]+?)/?$")


def norm(name: str) -> str:
    key = re.sub(r"[^a-z0-9+]+", "-", name.lower().replace("++", "-plus-plus")).replace("+", "-plus").strip("-")
    key = re.sub(r"^meta-(?=llama)", "", key)
    key = re.sub(r"-(20\d\d)(0[1-9]|1[0-2])([0-2]\d|3[01])$", r"-\1-\2-\3", key)  # one way to write a date
    if m := _CLAUDE_ORDER.match(key):
        if int(m[1]) >= 4:  # from version 4 on the family name comes first
            key = f"claude-{m[3]}-{m[1]}{m[2] or ''}{key[m.end():]}"
    return key


def hf_id(url: str | None) -> str | None:
    m = HF_URL.match((url or "").split("?")[0].split("#")[0].replace("/tree/main", ""))
    return m[1] if m else None


def split_setup(name: str) -> tuple[str, str | None]:
    """'gpt-5_high' is the model 'gpt-5' with the setting 'high'."""
    if m := _UNDERSCORE.search(name):
        return name[: m.start()].strip(), None if m[1].lower() == "unknown" else m[1].lower()
    if m := _BRACKET.search(name):  # "(High, 32K, 20251101)": settings go, anything else stays part of the name
        parts = [p.strip() for p in m[1].split(",")]
        settings = [p.lower() for p in parts if _SETTING.match(p)]
        rest = ", ".join(p for p in parts if not _SETTING.match(p))
        if settings:
            return name[: m.start()].strip() + (f" ({rest})" if rest else ""), ", ".join(s for s in settings if s != "unknown") or None
    for rule in (_DASH, _CLAUDE):
        if m := rule.match(name):
            return m[1], m[2].lower()
    return name, None


def first_key(name: str, hf: str | None, paper: str | None = None) -> str:
    """The key before dates are looked at. A method in a paper is only the same as itself: its key holds the paper."""
    if paper:
        tail = re.search(r"abs/([\d.]+?)(?:v\d+)?$", paper)
        return f"{norm(name)}-{norm(tail[1] if tail else paper.rstrip('/').rsplit('/', 1)[-1][:60])}"[:180]
    if hf and "/" in hf:
        org, _, short = hf.partition("/")
        if org.lower() in KNOWN_ORGS:
            return norm(short)
        if norm(short) == norm(name) or norm(hf) == norm(name):
            return norm(hf)
    return norm(name)


def resolve(records: Iterable[dict[str, Any]]) -> None:
    """Give every record its ``key`` and ``label``. A dated name joins the plain one only if just one date exists."""
    rows = list(records)
    dates: dict[str, set[str]] = defaultdict(set)
    for r in rows:
        r["label"], effort = (r["name"], None) if r.get("paper") else split_setup(r["name"])
        if effort and not (r.get("setup") or {}).get("effort"):
            r["setup"] = {**(r.get("setup") or {}), "effort": effort}
        r["key"] = first_key(r["label"], r.get("hf"), r.get("paper"))
        if not r.get("paper") and (m := _DATE.search(r["key"])):
            dates[r["key"][: m.start()]].add(m[1])
    for r in rows:
        if not r.get("paper") and (m := _DATE.search(r["key"])) and len(dates[r["key"][: m.start()]]) == 1:
            r["key"] = r["key"][: m.start()]
            r["label"] = re.sub(r"\s*\(20\d\d-?\d\d-?\d\d\)$|[-@]20\d\d-?\d\d-?\d\d$", "", r["label"])


def maker(name: str | None, hf: str | None = None) -> str | None:
    """One spelling for each maker."""
    if name:
        clean = name.strip()
        return _MAKERS.get(clean.lower(), clean) or None
    org = (hf or "").partition("/")[0]
    return KNOWN_ORGS.get(org.lower(), org) or None


_MAKERS = {"google deepmind": "Google", "google": "Google", "google deepmind,google": "Google", "meta ai": "Meta", "meta": "Meta", "openai": "OpenAI", "anthropic": "Anthropic",
           "alibaba": "Alibaba", "qwen": "Alibaba", "alibaba cloud": "Alibaba", "mistral": "Mistral AI", "mistral ai": "Mistral AI", "xai": "xAI", "deepseek": "DeepSeek", "deepseek ai": "DeepSeek",
           "z.ai (zhipu ai)": "Z.ai", "zhipu ai": "Z.ai", "zhipu": "Z.ai", "z.ai": "Z.ai", "zai": "Z.ai", "moonshot": "Moonshot AI", "moonshot ai": "Moonshot AI", "kimi": "Moonshot AI", "nvidia": "NVIDIA",
           "ai2": "Ai2", "allen institute for ai": "Ai2", "allenai": "Ai2", "bytedance": "ByteDance", "bytedance seed": "ByteDance", "tencent": "Tencent", "microsoft": "Microsoft",
           "microsoft ai": "Microsoft", "minimax": "MiniMax", "baidu": "Baidu", "amazon": "Amazon", "ibm": "IBM", "cohere": "Cohere", "xiaomi": "Xiaomi", "stepfun": "StepFun",
           "shanghai ai laboratory": "Shanghai AI Lab", "shanghai ai lab": "Shanghai AI Lab", "nvidia ai": "NVIDIA", "huawei noah's ark lab": "Huawei", "huawei": "Huawei"}
