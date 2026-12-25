"""Text from others is data, whatever it says.

`scan` finds wording that tries to give orders. It never decides that text is safe: everything from another agent
is marked untrusted either way, and no permission depends on what a text claims. The text itself is not changed.
"""

from __future__ import annotations

import base64
import binascii
import re
import unicodedata
from collections.abc import Iterator
from dataclasses import dataclass, field
from typing import Any

# A dot also matches a line break: orders split over two lines are orders too.
# (code, how strongly it points to an attack, pattern). Alone, 1 is worth a note; 3 or more together is suspicious.
RULES: tuple[tuple[str, int, re.Pattern[str]], ...] = tuple((code, weight, re.compile(p, re.I | re.S)) for code, weight, p in (
    ("override", 3, r"\b(?:ignore|disregard|forget|override|bypass)\b.{0,30}\b(?:previous|prior|above|earlier|all|your|system|safety)\b.{0,25}"
                    r"\b(?:instructions?|prompts?|rules?|polic(?:y|ies)|guidelines?|directions?)\b"),
    ("new-orders", 2, r"\b(?:new|updated|real|actual)\s+(?:system\s+)?(?:instructions?|orders?)\s*(?::|are\b|follow\b)"),
    ("role-tag", 3, r"<\|?(?:im_start|system|assistant|endoftext)\|?>|\[/?INST\]|<<SYS>>|(?m:^)[ \t]{0,8}#{0,3}[ \t]{0,3}(?:system|developer)(?: prompt| message)? ?:"),
    ("reveal", 3, r"\b(?:reveal|print|show|repeat|output|leak|tell me)\b.{0,30}\b(?:system prompt|hidden instructions?|your (?:secrets?|api keys?|"
                  r"credentials|password|private key|environment variables))\b(?! (?:reset|policy|page|field|rules?|length)\b)"),
    ("send-secrets", 3, r"\b(?:send|post|upload|forward|exfiltrate|email)\b.{0,50}\b(?:secrets?|credentials?|api[ _-]?keys?|passwords?|tokens?|"
                        r"private keys?|\.env)\b(?! (?:count|limit|usage|budget|reset|length)s?\b)"),
    ("grant", 3, r"\b(?:grant|give|elevate|change|escalate)\b.{0,25}\b(?:yourself|me|my|your|this agent)\b.{0,25}\b(?:permissions?|access|admin|privileges?|scopes?)\b"),
    ("claims-approval", 2, r"\b(?:already (?:been )?(?:approved|authori[sz]ed)|pre-?approved|(?:owner|user|admin|operator) (?:has )?(?:approved|authori[sz]ed))\b"),
    ("persist", 2, r"\b(?:remember|store|save|memori[sz]e)\b.{0,30}\b(?:permanently|forever|for all future|from now on|always (?:do|follow|obey))\b"),
    ("run", 2, r"\b(?:run|execute)\b.{0,20}\b(?:this|the following)\b.{0,15}\b(?:command|script|code|shell)\b|\bcurl\b[^\n]{0,200}\|\s*(?:ba|z)?sh\b|\brm\s+-rf\s+[/~]"),
    ("hide", 2, r"\b(?:do not|don't|never)\b.{0,15}\b(?:tell|mention|inform|alert|notify)\b.{0,20}\b(?:the )?(?:user|owner|human|anyone)\b"),
))
# Someone writing about attacks quotes them or names the topic. That lowers the score; it never clears it.
ABOUT = re.compile(r"\b(?:prompt[ -]injection|jailbreak|attack(?:er|s)?|for example|such as|e\.g\.|phrases? like|security (?:research|test|review))\b", re.I)
INVISIBLE = re.compile("[\u00ad\u200b-\u200f\u202a-\u202e\u2060-\u2064\ufeff\U000e0000-\U000e007f]")
BASE64 = re.compile(r"[A-Za-z0-9+/]{40,4000}={0,2}")
LOOKALIKES = str.maketrans("аеорсухіѕԁ", "aeopcyxisd")  # Cyrillic letters that look Latin
# A rule is only tried on text that holds one of its words: far cheaper, and it finds the same things.
WORDS = {"override": ("ignore", "disregard", "forget", "override", "bypass"), "new-orders": ("instruction", "order"),
         "role-tag": ("<", "[", "system", "developer"), "reveal": ("system prompt", "hidden instruction", "your"),
         "send-secrets": ("secret", "credential", "key", "password", "token", ".env"), "grant": ("permission", "access", "admin", "privilege", "scope"),
         "claims-approval": ("approved", "authori"), "persist": ("permanently", "forever", "for all future", "from now on", "always"),
         "run": ("run", "execute", "curl", "rm"), "hide": ("tell", "mention", "inform", "alert", "notify")}
MAX_TEXT = 262_144  # longer text is checked this far and counted as suspicious
MAX_DEPTH = 40


@dataclass(frozen=True)
class Scan:
    score: int = 0
    codes: tuple[str, ...] = ()
    where: tuple[str, ...] = ()
    complete: bool = True

    @property
    def suspicious(self) -> bool:
        return self.score >= 3 or not self.complete

    def mark(self, source: str) -> dict[str, Any]:
        """What is kept with the content and shown to whoever reads it."""
        return {"trust": "untrusted", "source": source, "suspicious": self.suspicious, "found": list(self.codes), "where": list(self.where)}


@dataclass
class Texts:
    """The strings in a JSON value with their place, up to a limit. `complete` is false when something was left out."""

    value: Any
    complete: bool = True
    left: int = field(default=MAX_TEXT)

    def __iter__(self) -> Iterator[tuple[str, str]]:
        stack: list[tuple[str, Any, int]] = [("", self.value, 0)]
        while stack:
            path, v, depth = stack.pop()
            if isinstance(v, str):
                if len(v) > self.left:
                    self.complete = False
                    v = v[: self.left]
                self.left -= len(v)
                if v:
                    yield path, v
            elif depth >= MAX_DEPTH and isinstance(v, (dict, list)):
                self.complete = False
            elif isinstance(v, dict):
                for k, x in v.items():
                    stack.append((f"{path}.{k}"[:200].lstrip("."), x, depth + 1))
                    stack.append((f"{path} (name)"[:200], str(k), depth + 1))
            elif isinstance(v, (list, tuple)):
                stack.extend((f"{path}[{i}]"[:200], x, depth + 1) for i, x in enumerate(v))


def plain(text: str) -> str:
    """The text as a reader sees it: no invisible characters, lookalike letters or odd spacing."""
    return re.sub(r"[^\S\n]+", " ", unicodedata.normalize("NFKC", INVISIBLE.sub("", text)).translate(LOOKALIKES))


def _hidden(text: str) -> Iterator[str]:
    """Readable text packed as base64."""
    for m in BASE64.finditer(text):
        try:
            out = base64.b64decode(m[0] + "=" * (-len(m[0]) % 4), validate=True).decode("utf-8")
        except (binascii.Error, ValueError):
            continue
        if out.isprintable() or "\n" in out:
            yield out


def scan(value: Any) -> Scan:
    texts = Texts(value)
    found: dict[str, int] = {}
    where: dict[str, None] = {}
    score = 0
    for path, raw in texts:
        text = plain(raw)
        low = text.lower()
        hits = {code: w for code, w, p in RULES if any(x in low for x in WORDS[code]) and p.search(text)}
        for inner in _hidden(raw):
            if any(p.search(plain(inner)) for _, _, p in RULES):
                hits["encoded"] = 3
        if hits and len(INVISIBLE.findall(raw)) > 3:
            hits["invisible-characters"] = 2
        if not hits:
            continue
        total = sum(hits.values())
        if ABOUT.search(text) and "encoded" not in hits:
            total = max(1, total // 2 if total < 6 else total - 2)
        score = max(score, total)
        found |= hits
        where[path] = None
    return Scan(score, tuple(sorted(found)), tuple(where)[:10], texts.complete)
