"""Secrets and personal data in what is about to leave. Findings name the kind and the place, never the value."""

from __future__ import annotations

import math
import re
from collections import Counter
from dataclasses import dataclass
from typing import Any

from app.security.content import Texts, plain

SECRETS: tuple[tuple[str, re.Pattern[str]], ...] = tuple((k, re.compile(p)) for k, p in (
    ("private key", r"-----BEGIN (?:[A-Z]+ )*PRIVATE KEY-----"),
    ("AWS key", r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b"),
    ("GitHub token", r"\b(?:gh[pousr]_[A-Za-z0-9]{36,}|github_pat_[A-Za-z0-9_]{60,})"),
    ("GitLab token", r"\bglpat-[A-Za-z0-9_-]{20,}"),
    ("AI service key", r"\bsk-(?:ant-|proj-|or-v1-)?[A-Za-z0-9_-]{32,}"),
    ("Google key", r"\bAIza[0-9A-Za-z_-]{35}"),
    ("Hugging Face token", r"\bhf_[A-Za-z0-9]{30,}"),
    ("Slack token", r"\bxox[abprs]-[A-Za-z0-9-]{10,}"),
    ("Stripe key", r"\b[sr]k_live_[A-Za-z0-9]{20,}"),
    ("npm token", r"\bnpm_[A-Za-z0-9]{36}\b"),
    ("sign-in token", r"\beyJ[A-Za-z0-9_-]{10,}\.eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}"),
    ("database password", r"\b(?:postgres(?:ql)?|mysql|mongodb|redis|amqp)(?:\+\w+)?://[^\s:/@]*:[^\s@/]{3,}@"),
))
# What each kind cannot do without, so that most text is passed over at once.
PART = {"private key": "PRIVATE KEY", "AWS key": "IA", "GitHub token": "_", "GitLab token": "glpat-", "AI service key": "sk-", "Google key": "AIza",
        "Hugging Face token": "hf_", "Slack token": "xox", "Stripe key": "k_live_", "npm token": "npm_", "sign-in token": ".eyJ",
        "database password": "://"}
LABEL = re.compile(r"pass|secret|key|token", re.I)
MAX_SECRET, MAX_PERSONAL = 1_048_576, 65_536  # a whole request; the slower personal checks look at its beginning
NAMED = re.compile(r"(?:^|[\s.\"'_-])(?:pass(?:word|wd)|secret|api[_-]?key|access[_-]?token|auth[_-]?token|client[_-]?secret|private[_-]?key)"
                   r"[\"']?\s*[:=]\s*[\"']?([^\s\"',;]{8,200})", re.I)
NAME = re.compile(r"(?:^|[._-])(?:password|passwd|secret|api_?key|access_?token|auth_?token|client_?secret|private_?key)$", re.I)
PLACEHOLDER = re.compile(r"^(?:<.*>|\$\{?.*|%.*%|\{\{.*|x{4,}.*|\*{3,}.*|\.{3,}|your[_-].*|example.*|changeme|redacted|none|null|true|false)$", re.I)
PERSONAL: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("email address", re.compile(r"\b[\w.+-]{1,64}@[\w-]{1,63}(?:\.[\w-]{1,63}){1,4}\b")),
    ("card number", re.compile(r"\b(?:\d[ -]?){12,18}\d\b")),
    ("US social security number", re.compile(r"\b(?!000|666|9\d\d)\d{3}-(?!00)\d\d-(?!0000)\d{4}\b")),
    ("bank account (IBAN)", re.compile(r"\b[A-Z]{2}\d{2}(?: ?[A-Z0-9]{4}){3,7}(?: ?[A-Z0-9]{1,3})?\b")),
)


@dataclass(frozen=True)
class Found:
    secrets: tuple[tuple[str, str], ...] = ()  # (kind, place)
    personal: tuple[tuple[str, str], ...] = ()
    complete: bool = True
    personal_complete: bool = True

    def names(self) -> list[str]:
        return sorted({k for k, _ in (*self.secrets, *self.personal)})


def _luhn(number: str) -> bool:
    digits = [int(c) for c in number if c.isdigit()]
    return sum(d if i % 2 == 0 else (d * 2 - 9 if d > 4 else d * 2) for i, d in enumerate(reversed(digits))) % 10 == 0 and len(set(digits)) > 1


def _iban(text: str) -> bool:
    s = text.replace(" ", "")
    return 15 <= len(s) <= 34 and int("".join(str(int(c, 36)) for c in s[4:] + s[:4])) % 97 == 1


def _random(text: str) -> bool:
    """Whether it looks generated: a word or a sentence after "password:" is not worth stopping a message for."""
    if PLACEHOLDER.match(text) or len(text) < 8:
        return False
    entropy = -sum(n / len(text) * math.log2(n / len(text)) for n in Counter(text).values())
    kinds = sum(bool(re.search(p, text)) for p in (r"[a-z]", r"[A-Z]", r"\d", r"[^\w]"))
    return entropy >= 2.5 and kinds >= 2 and (kinds >= 3 or len(text) >= 16)


def _personal(kind: str, m: re.Match[str]) -> bool:
    return _luhn(m[0]) if kind == "card number" else _iban(m[0]) if kind.startswith("bank") else True


def inspect(value: Any) -> Found:
    texts = Texts(value, left=MAX_SECRET)
    left = MAX_PERSONAL
    secrets: dict[tuple[str, str], None] = {}
    personal: dict[tuple[str, str], None] = {}
    for path, raw in texts:
        text = plain(raw)
        for kind, p in SECRETS:
            if PART[kind] in text and p.search(text):
                secrets[kind, path] = None
        if (LABEL.search(text) and any(_random(m[1]) for m in NAMED.finditer(text))) or (NAME.search(path) and _random(text)):
            secrets["password or key", path] = None
        for kind, p in PERSONAL:
            if any(_personal(kind, m) for m in p.finditer(text[:left])):
                personal[kind, path] = None
        left = max(0, left - len(text))
    return Found(tuple(secrets)[:20], tuple(personal)[:20], texts.complete, left > 0)


def redact(text: str) -> str:
    """For logs and records: the text with anything secret taken out."""
    for kind, p in SECRETS:
        text = p.sub(f"[{kind} removed]", text)
    return NAMED.sub(lambda m: m[0].replace(m[1], "[removed]") if _random(m[1]) else m[0], text)
