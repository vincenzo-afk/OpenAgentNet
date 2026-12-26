"""Comparison, hardware matching and curated collections for the catalogue."""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.catalogue.identity import slugify, verification_summary
from app.catalogue import facts
from app.catalogue.query import ParsedQuery
from app.catalogue.service import _fits_first, card, facet_condition, range_condition
from app.models.catalogue import CatalogueResource

R = CatalogueResource
MAX_COMPARE = 4

# --------------------------------------------------------------- comparison

COMPARE_FIELDS = (
    ("resource_type", "Type"),
    ("publisher", "Publisher"),
    ("license", "Licence"),
    ("license_class", "Licence class"),
    ("pricing", "Pricing"),
    ("maintenance_status", "Maintenance"),
    ("information_status", "Information status"),
    ("version", "Version"),
)


def _attr_value(value: Any) -> Any:
    return ", ".join(map(str, value)) if isinstance(value, list) else value


def compare_rows(resources: list[CatalogueResource]) -> list[dict[str, Any]]:
    """One row per field present on any resource; `differs` marks rows worth reading."""
    rows: list[dict[str, Any]] = []
    for key, label in COMPARE_FIELDS:
        values = [getattr(r, key) for r in resources]
        rows.append({"key": key, "label": label, "values": values})
    rows.append({"key": "verified_checks", "label": "Verified checks",
                 "values": [verification_summary(r.verification)["passed"] for r in resources]})
    attr_keys: list[str] = []
    for r in resources:
        for k in (r.attributes or {}):
            if k not in attr_keys:
                attr_keys.append(k)
    for k in attr_keys:
        rows.append({"key": f"attributes.{k}", "label": k.replace("_", " ").capitalize(),
                     "values": [_attr_value((r.attributes or {}).get(k)) for r in resources]})
    for row in rows:
        present = [v for v in row["values"] if v not in (None, "")]
        row["differs"] = len({str(v) for v in row["values"]}) > 1 and bool(present)
    return rows


async def compare(db: AsyncSession, slugs: list[str]) -> dict[str, Any]:
    slugs = list(dict.fromkeys(s for s in slugs if s))[:MAX_COMPARE]
    found = {
        r.slug: r
        for r in (await db.execute(select(R).where(R.slug.in_(slugs), R.hidden.is_(False)))).scalars().all()
    }
    ordered = [found[s] for s in slugs if s in found]
    return {
        "resources": [card(r) for r in ordered],
        "missing": [s for s in slugs if s not in found],
        "rows": compare_rows(ordered),
    }


# ---------------------------------------------------------- hardware match

DEVICES = ("cpu", "nvidia-gpu", "amd-gpu", "apple-silicon")


def usable_memory(device: str, ram_gb: float, vram_gb: float | None) -> float:
    if device in ("nvidia-gpu", "amd-gpu") and vram_gb:
        return vram_gb
    if device == "apple-silicon":
        return ram_gb * 0.7   # unified memory: macOS keeps a share for the system
    return ram_gb * 0.75


def _family(attrs: dict[str, Any], name: str) -> str:
    """The model a converted copy was made from, so that ten copies of one model take one place in the list."""
    own = str(attrs.get("hf_id") or name).lower()
    base = str(attrs.get("base_model") or own) if attrs.get("base_relation") == "quantized" else own
    return re.sub(r"[-_.](gguf|awq|gptq|exl2|mlx|fp8|int[48]|[48]bit|nvfp4|bnb|i1|qat|w4a16|w8a8|dynamic).*$", "", base.lower().split("/")[-1])


def match_models(rows: Iterable[Any], *, device: str, ram_gb: float, vram_gb: float | None, limit: int = 24) -> dict[str, Any]:
    """Open models for this machine, the most capable first. ``rows`` are model listings with a known size."""
    budget = usable_memory(device, ram_gb, vram_gb)
    on_card = device in ("nvidia-gpu", "amd-gpu") and bool(vram_gb)
    shared = budget + ram_gb * 0.75 if on_card else budget  # layers that do not fit the card can stay in system RAM
    found: dict[str, tuple[float, Any, dict[str, Any]]] = {}
    for r in rows:
        attrs = r.attributes or {}
        size = attrs.get("parameters_b")
        if not isinstance(size, (int, float)) or not attrs.get("tasks") or (
                "hardware" not in (attrs.get("derived") or ()) and device not in (attrs.get("hardware") or [device])):
            continue
        est = facts.memory_estimate(float(size))
        if est["q4_gb"] > shared:
            continue
        score, family = facts.fit_score(size, r.popularity), _family(attrs, r.name)
        if family not in found or score > found[family][0]:
            best = next((k for k in ("fp16", "q8", "q4") if est[f"{k}_gb"] <= budget), None)
            found[family] = (score, r, {**est, "best_fit": best, "fits_fp16": best == "fp16"})
    ranked = sorted(found.values(), key=lambda x: -x[0])
    fits = [{**card(r), "estimate": est} for _, r, est in ranked if est["best_fit"]]
    split = [{**card(r), "estimate": est} for _, r, est in ranked if not est["best_fit"]]
    most = max(0.0, (budget - facts.RUNTIME_OVERHEAD_GB) / facts.Q4_GB_PER_B)
    return {
        "usable_memory_gb": round(budget, 1),
        "max_parameters_b": round(most, 1),
        "shared_memory_gb": round(shared, 1),
        "assumptions": (
            f"Estimates only: about {facts.Q4_GB_PER_B} GB per billion parameters at 4-bit, {facts.Q8_GB_PER_B} GB at 8-bit and "
            f"{facts.FP16_GB_PER_B} GB at 16-bit, plus {facts.RUNTIME_OVERHEAD_GB} GB for the runtime. Long contexts need more."
        ),
        "items": fits[:limit],
        "with_ram": split[:limit // 2],
    }


async def hardware_match(
    db: AsyncSession, *, device: str, ram_gb: float, vram_gb: float | None = None, task: str | None = None,
) -> dict[str, Any]:
    shared = usable_memory(device, ram_gb, vram_gb) + (ram_gb * 0.75 if vram_gb else 0)
    parsed = ParsedQuery(text="", category="models", ranges={"min_vram_gb": (None, shared)})
    conds = [
        R.hidden.is_(False),
        R.categories.contains(["models"]),
        R.attributes.has_key("tasks"),
        range_condition("parameters_b", None, max(0.0, (shared - facts.RUNTIME_OVERHEAD_GB) / facts.Q4_GB_PER_B)),
        # A listing that states its hardware must include this device; one that states none is judged on memory alone.
        or_(~R.attributes.has_key("hardware"), R.attributes.contains({"derived": ["hardware"]}),
            facet_condition("hardware", [device])),
    ]
    if task:
        conds.append(facet_condition("tasks", [task]))
    rows = (await db.execute(select(R).where(*conds).order_by(*_fits_first(parsed)).limit(2000))).scalars().all()
    return match_models(rows, device=device, ram_gb=ram_gb, vram_gb=vram_gb)


# ------------------------------------------------------------- collections


@dataclass(frozen=True)
class Collection:
    slug: str
    title: str
    summary: str
    names: tuple[str, ...]

    @property
    def slugs(self) -> list[str]:
        return [slugify(n) for n in self.names]

    def to_dict(self) -> dict[str, Any]:
        return {"slug": self.slug, "title": self.title, "summary": self.summary, "size": len(self.names)}


COLLECTIONS: tuple[Collection, ...] = (
    Collection("run-ai-on-a-laptop", "Run AI on a laptop",
               "Small open models and the runtimes that run them without a data-centre GPU.",
               ("Ollama", "llama.cpp", "Phi-3.5-mini-instruct", "Gemma 2 2B IT", "Qwen2.5-Coder 1.5B Instruct",
                "Llama 3.1 8B Instruct", "Whisper large-v3", "whisper.cpp")),
    Collection("ai-coding-setup", "An AI coding setup",
               "Coding agents in the terminal and the editor, plus open coding models.",
               ("Claude Code", "Codex CLI", "Aider", "Cline", "Cursor", "Qwen2.5-Coder 7B Instruct",
                "OpenHands", "SWE-bench")),
    Collection("give-your-agent-tools", "Give your agent tools",
               "MCP servers and browser automation for agents that need to act, not just answer.",
               ("Filesystem MCP server", "Fetch MCP server", "GitHub MCP Server", "Playwright MCP", "Browser Use",
                "Stagehand", "MCP Python SDK", "MCP TypeScript SDK")),
    Collection("self-hosted-rag", "Self-hosted RAG",
               "Parse documents, embed them, store vectors and answer questions, all on your own servers.",
               ("Docling", "Unstructured", "nomic-embed-text v1.5", "BGE Reranker v2 M3", "pgvector", "Qdrant",
                "LlamaIndex", "Haystack")),
    Collection("ship-agents-safely", "Ship agents safely",
               "Evaluate, trace and guard agents before real users meet them.",
               ("Langfuse", "promptfoo", "Inspect AI", "lm-evaluation-harness", "garak", "NeMo Guardrails",
                "MLflow")),
    Collection("no-code-automation", "Automation without code",
               "Visual builders for workflows and agents.",
               ("n8n", "Dify", "Flowise", "Langflow", "Zapier", "Make")),
)
COLLECTIONS_BY_SLUG = {c.slug: c for c in COLLECTIONS}


async def all_collections(db: AsyncSession) -> list[dict[str, Any]]:
    from app.models.catalogue import CatalogueCollection

    community = (await db.execute(select(CatalogueCollection).order_by(CatalogueCollection.created_at.desc()))).scalars()
    return [{**c.to_dict(), "curator": "InterAgent Protocol editors"} for c in COLLECTIONS] + [
        {"slug": c.slug, "title": c.title, "summary": c.summary, "size": len(c.resource_slugs),
         "curator": c.curator or "Community"}
        for c in community
    ]


async def _collection_spec(db: AsyncSession, slug: str) -> tuple[dict[str, Any], list[str]] | None:
    from app.models.catalogue import CatalogueCollection

    col = COLLECTIONS_BY_SLUG.get(slug)
    if col is not None:
        return {**col.to_dict(), "curator": "InterAgent Protocol editors"}, col.slugs
    row = (await db.execute(select(CatalogueCollection).where(CatalogueCollection.slug == slug))).scalar_one_or_none()
    if row is None:
        return None
    return ({"slug": row.slug, "title": row.title, "summary": row.summary, "size": len(row.resource_slugs),
             "curator": row.curator or "Community"}, list(row.resource_slugs))


async def works_with(db: AsyncSession, r: CatalogueResource, limit: int = 6) -> list[dict[str, Any]]:
    """Resources of other types that share a curated collection with this one."""
    from app.models.catalogue import CatalogueCollection

    groups = [c.slugs for c in COLLECTIONS if r.slug in c.slugs]
    groups += [
        list(c.resource_slugs)
        for c in (
            await db.execute(select(CatalogueCollection).where(CatalogueCollection.resource_slugs.contains([r.slug])))
        ).scalars()
    ]
    wanted = list(dict.fromkeys(s for g in groups for s in g if s != r.slug))
    if not wanted:
        return []
    rows = (
        await db.execute(select(R).where(R.slug.in_(wanted), R.hidden.is_(False), R.resource_type != r.resource_type))
    ).scalars().all()
    rows = sorted(rows, key=lambda x: -(x.popularity or 0))[:limit]
    return [card(x) for x in rows]


async def collection(db: AsyncSession, slug: str) -> dict[str, Any] | None:
    spec = await _collection_spec(db, slug)
    if spec is None:
        return None
    meta, wanted = spec
    found = {
        r.slug: r
        for r in (await db.execute(select(R).where(R.slug.in_(wanted), R.hidden.is_(False)))).scalars().all()
    }
    return {**meta, "items": [card(found[s]) for s in wanted if s in found]}
