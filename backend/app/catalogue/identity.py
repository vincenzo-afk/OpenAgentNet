"""Canonical identities, normalisation and duplicate keys for catalogue resources."""

from __future__ import annotations

import functools
import hashlib
import json
import re
import unicodedata
from typing import Any
from urllib.parse import urlsplit, urlunsplit

VERIFICATION_CHECKS: tuple[tuple[str, str], ...] = (
    ("source_checked", "Source checked"),
    ("publisher_checked", "Publisher identity checked"),
    ("metadata_checked", "Metadata checked"),
    ("docs_checked", "Documentation checked"),
    ("license_identified", "License identified"),
    ("integrity_checked", "Package integrity checked"),
    ("security_scanned", "Security scan completed"),
    ("install_tested", "Installation tested"),
    ("execution_tested", "Execution tested"),
    ("compatibility_tested", "Compatibility tested"),
)

# Licences whose terms are OSI-approved open source. Anything else with public
# weights is "open-weight", never automatically "open-source".
OPEN_SOURCE_LICENSES = {
    "mit", "apache-2.0", "bsd-2-clause", "bsd-3-clause", "mpl-2.0", "gpl-2.0", "gpl-3.0", "lgpl-2.1",
    "lgpl-3.0", "agpl-3.0", "isc", "unlicense", "postgresql", "zlib", "cc0-1.0", "epl-2.0", "0bsd",
    # open data licences (datasets)
    "cc-by-4.0", "cc-by-sa-4.0", "odc-by", "pddl",
}
SOURCE_AVAILABLE_LICENSES = {"bsl-1.1", "busl-1.1", "elastic-2.0", "sspl-1.0", "sustainable-use", "fair-code"}


def slugify(value: str, max_len: int = 120) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")
    return slug[:max_len].strip("-") or "resource"


@functools.lru_cache(maxsize=100_000)
def publisher_slug(name: str | None) -> str:
    """A publisher's page address, or "" when the name has nothing to make one from (it then has no page)."""
    return slugify(name) if name and re.search(r"[a-z0-9]", name.lower()) else ""


def normalize_url(url: str | None) -> str | None:
    """Canonical form for comparing links: https, no www, no trailing slash, no .git/query/fragment."""
    if not url:
        return None
    url = url.strip()
    if re.match(r"^[a-z][a-z0-9+.-]*:", url, re.I) and not re.match(r"^https?://", url, re.I):
        return None  # javascript:, data:, ftp:, mailto: ... never become links
    if not re.match(r"^https?://", url, re.I):
        url = "https://" + url
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https") or not parts.netloc:
        return None
    host = parts.netloc.lower().removeprefix("www.")
    path = re.sub(r"\.git$", "", parts.path.rstrip("/"))
    if host == "github.com":
        # Repository identity is owner/name; deeper paths (tree/main/...) point inside it.
        segments = [re.sub(r"\.git$", "", s) for s in path.split("/") if s][:2]
        path = "/" + "/".join(segments).lower() if segments else ""
    return urlunsplit(("https", host, path, "", ""))


def github_repo(url: str | None) -> str | None:
    norm = normalize_url(url)
    if norm and norm.startswith("https://github.com/"):
        parts = norm.removeprefix("https://github.com/").split("/")
        if len(parts) == 2 and all(parts):
            return "/".join(parts)
    return None


def dedupe_keys(record: dict[str, Any]) -> list[str]:
    """Keys under which two listings are the same resource.

    A shared source repository, Hugging Face id or package name identifies one
    resource across sources. Websites are not used: many products share one.
    """
    keys: list[str] = []
    repo = github_repo(record.get("repo_url"))
    if repo:
        keys.append(f"github:{repo}")
    for registry, name in sorted((record.get("package") or {}).items()):
        if name:
            keys.append(f"{registry}:{str(name).lower()}")
    hf = (record.get("attributes") or {}).get("hf_id")
    if hf:
        keys.append(f"hf:{str(hf).lower()}")
    return keys


def license_class(license_id: str | None, *, weights: bool = False) -> str:
    if not license_id:
        return "unknown"
    lic = license_id.strip().lower()
    if lic in ("unknown", "other", "noassertion"):
        return "unknown"
    if lic in ("proprietary", "commercial"):
        return "proprietary"
    if lic in OPEN_SOURCE_LICENSES:
        return "open-source"
    if lic in SOURCE_AVAILABLE_LICENSES:
        return "source-available"
    # Custom model licences (Llama, Gemma, OpenRAIL...) publish weights with use restrictions.
    if weights or any(k in lic for k in ("llama", "gemma", "openrail", "qwen", "deepseek", "rail")):
        return "open-weight"
    return "unknown"


def verification_summary(verification: dict[str, Any] | None) -> dict[str, Any]:
    """All ten dimensions, each explicitly checked or not, never a single badge."""
    verification = verification or {}
    checks = []
    for key, label in VERIFICATION_CHECKS:
        entry = verification.get(key) or {}
        checks.append(
            {
                "key": key,
                "label": label,
                "passed": bool(entry.get("passed")),
                "checked_at": entry.get("checked_at"),
                "note": entry.get("note"),
            }
        )
    return {"passed": sum(c["passed"] for c in checks), "total": len(checks), "checks": checks}


def content_hash(fields: dict[str, Any]) -> str:
    return hashlib.sha256(json.dumps(fields, sort_keys=True, default=str).encode()).hexdigest()


def _letters() -> dict[int, str]:
    out = {ord(c): (unicodedata.normalize("NFD", c)[0]) for c in map(chr, range(0xC0, 0x250)) if len(unicodedata.normalize("NFD", c)) > 1}
    return {**out, ord("ß"): "ss", ord("ø"): "o", ord("Ø"): "O", ord("ł"): "l", ord("Ł"): "L", ord("æ"): "ae", ord("Æ"): "AE", ord("đ"): "d", ord("ı"): "i"}


_LETTERS = _letters()
# A word in any alphabet, with the signs that names use inside: "c++", "gpt-4.1", "图像生成".
WORD = re.compile(r"[^\W_](?:[^\W_]|[.+#-])*")


def fold(text: str) -> str:
    """Latin letters without their accents, so that "resume" finds "résumé" and the other way round."""
    return text if text.isascii() else text.translate(_LETTERS)


def build_search_text(record: dict[str, Any]) -> str:
    """Words full-text search matches on: names weigh most by appearing first and twice."""
    attrs = record.get("attributes") or {}
    attr_words = []
    for value in attrs.values():
        if isinstance(value, str):
            attr_words.append(value)
        elif isinstance(value, list):
            attr_words.extend(str(v) for v in value if isinstance(v, str))
    parts = [
        record.get("name", ""),
        record.get("name", ""),
        record.get("publisher") or "",
        record.get("summary") or "",
        " ".join(record.get("tags") or []),
        " ".join(record.get("categories") or []),
        " ".join(record.get("subcategories") or []),
        " ".join(attr_words),
        (record.get("description") or "")[:4000],
    ]
    return fold(" ".join(p for p in parts if p))


# People paste their keys into descriptions. They are not repeated here.
_KEYS = re.compile(r"\b(AIza[\w-]{30,}|(sk|pk|rk)[-_](?=[\w-]*\d)[\w-]{24,}|gh[pousr]_\w{30,}|github_pat_\w{30,}|hf_\w{30,}|AKIA[A-Z0-9]{16}|xox[abpr]-[\w-]{20,})")


def without_keys(text: str) -> str:
    return _KEYS.sub("…", text)
