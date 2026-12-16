"""Comparison, hardware matching and curated collections for the catalogue."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.catalogue.identity import slugify, verification_summary
from app.catalogue.service import card, facet_condition, range_condition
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
Q4_GB_PER_B = 0.6     # 4-bit weights plus quantisation overhead
FP16_GB_PER_B = 2.0
RUNTIME_OVERHEAD_GB = 1.0


def memory_estimate(parameters_b: float) -> dict[str, float]:
    """Rough memory needed to load the weights; context length adds more. Always shown as an estimate."""
    return {
        "q4_gb": round(parameters_b * Q4_GB_PER_B + RUNTIME_OVERHEAD_GB, 1),
        "fp16_gb": round(parameters_b * FP16_GB_PER_B + RUNTIME_OVERHEAD_GB, 1),
    }


def usable_memory(device: str, ram_gb: float, vram_gb: float | None) -> float:
    if device in ("nvidia-gpu", "amd-gpu") and vram_gb:
        return vram_gb
    if device == "apple-silicon":
        return ram_gb * 0.7   # unified memory: macOS keeps a share for the system
    return ram_gb * 0.75


async def hardware_match(
    db: AsyncSession, *, device: str, ram_gb: float, vram_gb: float | None = None, task: str | None = None,
    limit: int = 24,
) -> dict[str, Any]:
    budget = usable_memory(device, ram_gb, vram_gb)
    max_params = max(0.0, (budget - RUNTIME_OVERHEAD_GB) / Q4_GB_PER_B)
    conds = [
        R.hidden.is_(False),
        R.categories.contains(["models"]),
        range_condition("parameters_b", None, max_params),
        facet_condition("hardware", [device]),
    ]
    if task:
        conds.append(facet_condition("tasks", [task]))
    rows = (
        await db.execute(select(R).where(*conds).order_by(R.popularity.desc()).limit(limit))
    ).scalars().all()
    items = []
    for r in rows:
        est = memory_estimate(float((r.attributes or {})["parameters_b"]))
        items.append({**card(r), "estimate": {**est, "fits_fp16": est["fp16_gb"] <= budget}})
    return {
        "usable_memory_gb": round(budget, 1),
        "max_parameters_b": round(max_params, 1),
        "assumptions": (
            f"Estimates only: about {Q4_GB_PER_B} GB per billion parameters at 4-bit and {FP16_GB_PER_B} GB at "
            f"16-bit, plus {RUNTIME_OVERHEAD_GB} GB for the runtime. Long contexts need more."
        ),
        "items": items,
    }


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


async def collection(db: AsyncSession, slug: str) -> dict[str, Any] | None:
    col = COLLECTIONS_BY_SLUG.get(slug)
    if col is None:
        return None
    wanted = col.slugs
    found = {
        r.slug: r
        for r in (await db.execute(select(R).where(R.slug.in_(wanted), R.hidden.is_(False)))).scalars().all()
    }
    return {**col.to_dict(), "items": [card(found[s]) for s in wanted if s in found]}
