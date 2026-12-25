"""Free AI APIs and free compute: two directories kept as reviewed JSON files in ``data/free``.

Every entry was read from the provider's own pages; ``checked_at`` says when and ``sources`` says where. What those
pages do not say is ``null`` and is shown as unknown, never guessed. To add a service, add an object to a file: the
site needs no change. ``python -m app.catalogue free-check`` validates the files, asks every official address whether
it still answers and lists what a person should look at again. It never edits an entry by itself.
"""

from __future__ import annotations

import asyncio
import functools
import json
import re
from collections import Counter
from collections.abc import Callable
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

DATA = Path(__file__).parent / "data" / "free"
HUBS = ("api", "compute")
TYPES = {
    "GPU_NOTEBOOK": "GPU notebook", "CPU_NOTEBOOK": "CPU notebook", "CLOUD_IDE": "Cloud IDE", "GPU_COMPUTE": "GPU compute",
    "CPU_COMPUTE": "CPU compute", "DISTRIBUTED_COMPUTE": "Distributed compute", "SERVERLESS_COMPUTE": "Serverless",
    "MODEL_TRAINING": "Model training", "MODEL_FINE_TUNING": "Fine-tuning", "INFERENCE_HOSTING": "Inference hosting",
    "RESEARCH_ALLOCATION": "Research allocation", "STUDENT_PROGRAM": "Student programme", "STARTUP_CREDITS": "Startup credits",
    "HPC_CLUSTER": "Supercomputer", "LOCAL_RUNTIME": "Local runtime", "API_PROVIDER": "API provider",
    "MODEL_HOSTING": "Model hosting",
}
ACCESS = {
    "PERMANENT_FREE": "Free to use", "RECURRING_FREE_QUOTA": "Free quota that renews", "ONE_TIME_TRIAL": "One-time trial",
    "TRIAL_CREDITS": "Trial credits", "APPLICATION_REQUIRED": "Free after application", "STUDENT_VERIFIED": "Free for verified students",
    "RESEARCH_ALLOCATION": "Research allocation", "SUBSIDIZED": "Subsidised", "PAID": "Paid", "DISCONTINUED": "Discontinued",
    "UNKNOWN": "Unknown",
}
# "Free" in a filter means free without an end date. A trial runs out, so it is never counted as free.
LASTING = ("PERMANENT_FREE", "RECURRING_FREE_QUOTA")
STATUS = {"active": "Active", "closed_to_new": "Closed to new users", "discontinued": "Discontinued", "renamed": "Renamed",
          "unknown": "Not confirmed"}
# Making a picture and reading one are different services, so each has its own word. "modalities" is what the free offer
# can do; what the same service does only for money goes in "paid_modalities", which no filter counts.
MODALITIES = {"text": "Text", "image": "Creates images", "audio": "Creates sound", "video": "Creates video",
              "image-input": "Reads images", "audio-input": "Understands sound", "video-input": "Understands video",
              "embeddings": "Embeddings", "code": "Code", "rerank": "Reranking", "search": "Search"}
HARDWARE = ("GPU", "CPU", "TPU", "NPU", "LPU", "QPU")
LISTS = ("types", "hardware", "gpus", "frameworks", "models", "modalities", "tags", "sources")
TEXTS = ("docs_url", "pricing_url", "signup_url", "free", "cpu", "memory", "storage", "runtime", "regions", "eligibility", "note")
# free_gpu: whether GPU time itself is part of the lasting free offer, to anyone who signs up. Many services have GPUs and
# give only their CPUs away.
FLAGS = ("india", "card", "signup", "free_gpu")
RECHECK_DAYS = 90
# The questions people arrive with, answered by a filter each.
QUESTIONS: dict[str, dict[str, tuple[str, Callable[[dict[str, Any]], bool]]]] = {
    "compute": {
        "free-gpu": ("Free GPU", lambda e: _lasting(e) and e["free_gpu"] is True),
        "notebooks": ("Free notebooks", lambda e: _lasting(e) and bool({"GPU_NOTEBOOK", "CPU_NOTEBOOK"} & set(e["types"]))),
        "train": ("Train a model", lambda e: "MODEL_TRAINING" in e["types"]),
        "fine-tune": ("Fine-tune a model", lambda e: "MODEL_FINE_TUNING" in e["types"]),
        "free-cpu": ("Free CPU", lambda e: _lasting(e) and "CPU" in e["hardware"] and not {"LOCAL_RUNTIME", "DISTRIBUTED_COMPUTE"} & set(e["types"])),
        "no-card": ("No credit card", lambda e: e["card"] is False),
        "students": ("For students", lambda e: "STUDENT_PROGRAM" in e["types"] or e["access"] == "STUDENT_VERIFIED"),
        "india": ("Open to India", lambda e: e["india"] is True),
        "renews": ("Quota that renews", lambda e: e["access"] == "RECURRING_FREE_QUOTA"),
        "apply": ("Needs an application", lambda e: e["access"] in ("APPLICATION_REQUIRED", "RESEARCH_ALLOCATION")),
    },
    "api": {
        "lasting": ("Free without an end date", lambda e: _lasting(e)),
        "no-card": ("No credit card", lambda e: e["card"] is False),
        "no-signup": ("No account needed", lambda e: e["signup"] is False),
        "renews": ("Quota that renews", lambda e: e["access"] == "RECURRING_FREE_QUOTA"),
        "trial": ("Trial credits", lambda e: e["access"] in ("TRIAL_CREDITS", "ONE_TIME_TRIAL")),
        "india": ("Open to India", lambda e: e["india"] is True),
    },
}
SORTS = ("fit", "checked", "name", "type")


def _lasting(e: dict[str, Any]) -> bool:
    return e["access"] in LASTING and e["status"] == "active"


def normal_name(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", name.lower())


def normal_url(url: str) -> str:
    parts = urlsplit(url.lower())
    return (parts.hostname or "").removeprefix("www.") + parts.path.rstrip("/") + (f"?{parts.query}" if parts.query else "")


def problems(e: Any) -> list[str]:
    """What is wrong with one entry, in words; empty when it may be published."""
    if not isinstance(e, dict):
        return ["not an object"]
    out = []
    if not re.fullmatch(r"[a-z0-9]+(-[a-z0-9]+)*", str(e.get("slug") or "")):
        out.append("slug must be lower-case words joined by hyphens")
    out += [f"{k} is missing" for k in ("name", "provider", "summary", "official_url") if not str(e.get(k) or "").strip()]
    if e.get("hub") not in HUBS:
        out.append("hub must be api or compute")
    for k in LISTS:
        if not isinstance(e.get(k), list) or not all(isinstance(v, str) and v.strip() for v in e[k]):
            out.append(f"{k} must be a list of words")
    out += [f"{k} must be text or null" for k in TEXTS if not isinstance(e.get(k), str | None)]
    out += [f"{k} must be true, false or null" for k in FLAGS if not isinstance(e.get(k), bool | None)]
    for k, allowed in (("access", ACCESS), ("status", STATUS)):
        if e.get(k) not in allowed:
            out.append(f"{k} is not one of the known values")
    for k, known in (("types", TYPES), ("modalities", MODALITIES), ("paid_modalities", MODALITIES), ("hardware", HARDWARE)):
        out += [f"{k}: {v} is not known" for v in e.get(k) or [] if v not in known]
    if set(e.get("modalities") or []) & set(e.get("paid_modalities") or []):
        out.append("the same ability cannot be both free and paid")
    if not e.get("types"):
        out.append("types is empty")
    links = [e.get(k) for k in ("official_url", "docs_url", "pricing_url", "signup_url") if e.get(k)] + list(e.get("sources") or [])
    out += [f"not a web address: {u}" for u in links if not re.match(r"https?://[^\s/]+\.[^\s/]+", str(u))]
    limits = e.get("limits")
    if not isinstance(limits, list) or not all(isinstance(x, dict) and x.get("label") and x.get("value") for x in limits):
        out.append("limits must be a list of label and value")
    if not isinstance(e.get("verified"), bool):
        out.append("verified must be true or false")
    try:
        if date.fromisoformat(str(e.get("checked_at"))) > datetime.now(UTC).date():
            out.append("checked_at is in the future")
    except ValueError:
        out.append("checked_at must be a date")
    if e.get("verified") and not e.get("sources"):
        out.append("verified without a source")
    if e.get("access") in LASTING and not e.get("verified"):
        out.append("called free without having been verified")
    if "free_gpu" not in e:
        out.append("free_gpu must say whether GPU time itself is free (null when not stated)")
    if e.get("free_gpu") and "GPU" not in (e.get("hardware") or []):
        out.append("free_gpu without a GPU")
    if (e.get("access") == "DISCONTINUED") != (e.get("status") == "discontinued"):
        out.append("access and status disagree about being discontinued")
    return out


def duplicates(entries: list[dict[str, Any]]) -> list[tuple[str, str, str]]:
    """Pairs in one hub that look like the same service, with the reason."""
    out, seen = [], {}
    for e in entries:
        for why, key in (("slug", e["slug"]), ("name", (e["hub"], normal_name(e["name"]))),
                         ("address", (e["hub"], normal_url(e["official_url"])))):
            if (why, key) in seen:
                out.append((seen[why, key], e["slug"], why))
            else:
                seen[why, key] = e["slug"]
    return out


def read(folder: Path = DATA) -> list[dict[str, Any]]:
    return [e for f in sorted(folder.glob("*.json")) for e in json.loads(f.read_text(encoding="utf-8"))]


@functools.lru_cache(maxsize=1)
def entries() -> tuple[dict[str, Any], ...]:
    """The published entries. A broken one is left out rather than shown; the tests keep that from happening."""
    good, slugs = [], set()
    for e in read():
        if problems(e) or e["slug"] in slugs:
            continue
        slugs.add(e["slug"])
        words = [e["name"], e["provider"], e["summary"], e["free"], e["note"], e["regions"], e["eligibility"], e["memory"],
                 *(TYPES[t] for t in e["types"]), ACCESS[e["access"]], *e["gpus"], *e["hardware"], *e["frameworks"], *e["models"],
                 *(MODALITIES[m] for m in e["modalities"]), *e["tags"]]
        good.append({**e, "_text": " ".join(str(w) for w in words if w).lower().replace("_", " "), "_name": e["name"].lower()})
    return tuple(good)


def _worth(e: dict[str, Any]) -> tuple:
    """Free and confirmed first, names most people know before others (an
    editor's tag, not a measurement), services with only their own word for it after them, then what is most clearly described; closed services last."""
    order = list(ACCESS)
    known = sum(e[k] is not None for k in (*FLAGS, "free", "memory", "storage", "runtime")) + bool(e["limits"]) + bool(e["gpus"])
    return (e["status"] in ("discontinued", "renamed"), e["status"] != "active", not e["verified"],
            "YOUNG_SERVICE" in e["tags"], "WELL_KNOWN" not in e["tags"], order.index(e["access"]),
            -known, e["_name"])


def _show(e: dict[str, Any]) -> dict[str, Any]:
    age = (datetime.now(UTC).date() - date.fromisoformat(e["checked_at"])).days
    return {**{k: v for k, v in e.items() if not k.startswith("_")},
            "access_label": ACCESS[e["access"]], "status_label": STATUS[e["status"]], "is_free": _lasting(e),
            "type_labels": [TYPES[t] for t in e["types"]], "modality_labels": [MODALITIES[m] for m in e["modalities"]],
            "paid_labels": [MODALITIES[m] for m in e.get("paid_modalities", ())],
            "young": "YOUNG_SERVICE" in e["tags"],  # new and little known: nobody but the maker vouches for the offer
            "check_due": age > RECHECK_DAYS}


AUDIENCES = {"students": {"STUDENT_PROGRAM"}, "researchers": {"RESEARCH_ALLOCATION", "HPC_CLUSTER"}, "startups": {"STARTUP_CREDITS"}}
COUNTRIES = {c.lower(): c for c in """Argentina|Australia|Austria|Belgium|Brazil|Canada|Chile|China|Costa Rica|Croatia|Czechia|Denmark|Ecuador|Egypt|Finland|France
Germany|Greece|India|Indonesia|Ireland|Israel|Italy|Japan|Luxembourg|Mexico|Morocco|Nepal|Netherlands|Norway|Philippines|Poland|Portugal|Saudi Arabia
Singapore|Slovakia|South Africa|South Korea|Spain|Sweden|Switzerland|Taiwan|Thailand|Turkey|United Kingdom|United States|Vietnam|Zimbabwe
Africa|Europe""".replace("\n", "|").split("|")}
_ALIASES = {"uk": "United Kingdom", "usa": "United States", "us": "United States", "eu": "Europe", "european union": "Europe"}
_COUNTRY = re.compile(r"\b(" + "|".join(map(re.escape, sorted([*COUNTRIES, *_ALIASES], key=len, reverse=True))) + r")\b(?!-)", re.IGNORECASE)


def countries(e: dict[str, Any]) -> list[str]:
    """The places an entry names as served. Wording about where it is *not* offered gives none."""
    text = e["regions"] or ""
    if re.search(r"\b(not|except|excluding)\b", text, re.IGNORECASE):
        text = ""
    found = [COUNTRIES.get(w.lower()) or _ALIASES[w.lower()] for w in _COUNTRY.findall(text)]
    if e["india"] is True:
        found.append("India")
    return list(dict.fromkeys(found))


def _facet(name: str) -> Callable[[dict[str, Any]], list[str]]:
    if name in ("access", "status"):
        return lambda e: [e[name]]
    if name == "card":
        return lambda e: [{True: "needed", False: "not-needed", None: "unknown"}[e["card"]]]
    if name == "country":
        return countries
    if name == "audience":
        return lambda e: [a for a, kinds in AUDIENCES.items() if kinds & set(e["types"])]
    return lambda e: e[{"type": "types", "framework": "frameworks", "modality": "modalities", "gpu": "gpus"}.get(name, name)]


FACETS = ("type", "access", "hardware", "gpu", "framework", "modality", "audience", "country", "card", "status")
LABELS = {"type": TYPES, "access": ACCESS, "status": STATUS, "modality": MODALITIES,
          "audience": {"students": "Students", "researchers": "Researchers", "startups": "Startups"},
          "card": {"needed": "Needed", "not-needed": "Not needed", "unknown": "Not stated"}}


_FILLER = set("a an and any are can do find for get give have how i in is me my need of on or platform platforms provider providers "
              "service services some that the to use want what where which who with without api apis ai".split())


def understand(q: str) -> tuple[Callable[[dict[str, Any]], bool], list[str]]:
    """What a search asks for, as a test of one entry, and the words a name should hold.

    "free" and "free gpu" are taken at their word, and "image generator" asks for services that create images.
    """
    from app.catalogue.query import wish

    said = [w for w in dict.fromkeys(re.split(r"[^\w.+-]+", q.lower())) if w]
    makes, q = wish(q)
    words = [w for w in dict.fromkeys(re.split(r"[^\w.+-]+", q.lower())) if w and w not in _FILLER]
    if makes:
        words = [w for w in words if w not in ("model", "models", "ai", "generator", "generators")]
    elif not words:
        words = said  # nothing but small words: look for them as they are
    free_only = "free" in words
    rest = [w for w in words if w not in ("free", makes)]
    free_gpu = free_only and bool({"gpu", "gpus"} & set(rest))
    if free_gpu:
        rest = [w for w in rest if w not in ("gpu", "gpus")]

    def fits(e: dict[str, Any]) -> bool:
        return (all(w in e["_text"] or w.removesuffix("s") in e["_text"] for w in rest) and (not makes or makes in e["modalities"])
                and (not free_only or _lasting(e)) and (not free_gpu or e["free_gpu"] is True))
    return fits, rest


def listing(hub: str, *, q: str = "", want: str | None = None, sort: str = "fit", page: int = 1, per_page: int = 24,
            **chosen: str | None) -> dict[str, Any]:
    """One page of a hub. Each filter's counts take every *other* filter into account."""
    everything = [e for e in entries() if e["hub"] == hub]
    fits, words = understand(q)
    asked = QUESTIONS[hub].get(want or "")
    base = [e for e in everything if fits(e) and (not asked or asked[1](e))]
    picks = {k: v for k in FACETS if (v := chosen.get(k))}

    def match(e: dict[str, Any], skip: str = "") -> bool:
        return all(v in _facet(k)(e) for k, v in picks.items() if k != skip)

    found = [e for e in base if match(e)]
    found.sort(key=_worth)
    if words:
        found.sort(key=lambda e: 0 if all(w in e["_name"] for w in words) else 1)
    if sort == "checked":
        found.sort(key=lambda e: e["checked_at"], reverse=True)
    elif sort == "name":
        found.sort(key=lambda e: e["_name"])
    elif sort == "type":
        found.sort(key=lambda e: (list(TYPES).index(e["types"][0]), _worth(e)))
    facets = {}
    for k in FACETS:
        counts = Counter(v for e in base if match(e, k) for v in dict.fromkeys(_facet(k)(e)))
        if k in picks:
            counts.setdefault(picks[k], 0)  # the choice stays visible, so it can be undone
        facets[k] = [{"value": v, "label": LABELS.get(k, {}).get(v, v), "count": n}
                     for v, n in sorted(counts.items(), key=lambda x: (-x[1], x[0]))[:40]]
    return {
        "items": [_show(e) for e in found[(page - 1) * per_page: page * per_page]], "total": len(found), "page": page,
        "per_page": per_page, "facets": facets,
        "questions": [{"value": k, "label": label, "count": sum(map(test, everything))} for k, (label, test) in QUESTIONS[hub].items()],
        "summary": {"all": len(everything), "lasting": sum(map(_lasting, everything)), "verified": sum(e["verified"] for e in everything),
                    "ended": sum(e["status"] in ("discontinued", "renamed") for e in everything),
                    "checked_at": max((e["checked_at"] for e in everything), default=None)},
    }


def search(q: str, limit: int = 3) -> dict[str, Any]:
    """The hub entries that fit a site-wide search. The counts are what each hub shows for the same words."""
    from app.catalogue.query import wish

    if not wish(q)[0] and not any(w and w not in _FILLER for w in re.split(r"[^\w.+-]+", q.lower())):
        return {"items": [], "hubs": []}
    fits, rest = understand(q)
    every = [e for e in entries() if fits(e)]
    found = [e for e in every if e["status"] == "active"]
    found.sort(key=lambda e: (0 if rest and all(w in e["_name"] for w in rest) else 1, _worth(e)))
    return {"items": [_show(e) for e in found[:limit]],
            "hubs": [{"hub": h, "count": n} for h in HUBS if (n := sum(e["hub"] == h for e in every))]}


def detail(slug: str) -> dict[str, Any] | None:
    e = next((x for x in entries() if x["slug"] == slug), None)
    if e is None:
        return None
    kinds = set(e["types"])
    near = sorted((x for x in entries() if x["hub"] == e["hub"] and x["slug"] != slug and kinds & set(x["types"]) and x["status"] == "active"),
                  key=lambda x: (-len(kinds & set(x["types"])), x["access"] != e["access"], _worth(x)))[:6]
    return {**_show(e), "similar": [_show(x) for x in near]}


def slugs() -> list[dict[str, str]]:
    return [{"slug": e["slug"], "hub": e["hub"], "updated_at": e["checked_at"]} for e in entries()]


async def recheck(limit_seconds: float = 20.0) -> dict[str, Any]:
    """Look for entries that need a person: broken records, dead or moved addresses, checks gone stale."""
    import httpx

    from app.catalogue.connectors import USER_AGENT

    rows = read()
    review: list[dict[str, str]] = [{"slug": str(e.get("slug")), "why": why} for e in rows for why in problems(e)]
    review += [{"slug": b, "why": f"same {why} as {a}"} for a, b, why in duplicates([e for e in rows if not problems(e)])]
    gate = asyncio.Semaphore(8)
    now = datetime.now(UTC).date()

    async def one(client: httpx.AsyncClient, e: dict[str, Any]) -> None:
        if (now - date.fromisoformat(e["checked_at"])).days > RECHECK_DAYS:
            review.append({"slug": e["slug"], "why": f"last checked {e['checked_at']}"})
        if e["status"] in ("discontinued", "renamed"):
            return
        async with gate:
            try:
                resp = await client.get(e["official_url"])
            except httpx.HTTPError as exc:
                review.append({"slug": e["slug"], "why": f"{e['official_url']} did not answer ({type(exc).__name__})"})
                return
        # 401, 403 and 429 mean "not to a program", which says nothing about the service.
        if resp.status_code >= 400 and resp.status_code not in (401, 403, 405, 429):
            review.append({"slug": e["slug"], "why": f"{e['official_url']} answered {resp.status_code}"})
        elif resp.url.host.removeprefix("www.") != (urlsplit(e["official_url"]).hostname or "").removeprefix("www."):
            review.append({"slug": e["slug"], "why": f"{e['official_url']} now leads to {resp.url.host}"})

    async with httpx.AsyncClient(timeout=limit_seconds, follow_redirects=True, headers={"User-Agent": USER_AGENT}) as client:
        await asyncio.gather(*(one(client, e) for e in rows if not problems(e)))
    return {"entries": len(rows), "review": sorted(review, key=lambda r: r["slug"])}
