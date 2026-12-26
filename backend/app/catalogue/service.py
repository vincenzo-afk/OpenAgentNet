"""Catalogue search, detail and upsert (with duplicate resolution)."""

from __future__ import annotations

import re
import uuid
from datetime import UTC, datetime
from typing import Any
from urllib.parse import urlsplit

from sqlalchemy import Float, Numeric, and_, case, cast, func, literal, literal_column, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.catalogue.identity import (
    build_search_text,
    content_hash,
    dedupe_keys,
    github_repo,
    license_class,
    normalize_url,
    slugify,
    verification_summary,
    without_keys,
)
from app.catalogue import facts, semantic
from app.catalogue.query import BROADEN_BELOW, ParsedQuery, parse_query, typed_words
from app.catalogue.taxonomy import BY_SLUG, COLUMN_FACETS, COMMON_FACETS, FREE_GPU, validate_attributes
from app.models.catalogue import (
    CatalogueRelation,
    CatalogueVersion,
    CatalogueResource,
    CatalogueSourceRecord,
)

SORTS = {"relevance", "popular", "newest", "updated", "name"}
MAX_PER_PAGE = 50
R = CatalogueResource

# Fields an external source may fill. Editorial and verified listings are never
# overwritten by automated sources: conflicts stay in catalogue_source_records.
MERGEABLE_FIELDS = (
    "summary", "description", "publisher", "website_url", "repo_url", "docs_url", "api_url", "download_url",
    "install", "version", "license", "released_at",
)
PROTECTED_STATUSES = {"verified", "official"}


def _now() -> datetime:
    return datetime.now(UTC)


# --------------------------------------------------------------------------- #
# Serialisation                                                               #
# --------------------------------------------------------------------------- #


# Where a listing lives, and the GitHub account of whoever runs that place.
_HOST_LOGOS = {
    "n8n.io": "n8n-io", "apify.com": "apify", "virtuals.io": "Virtual-Protocol", "agentverse.ai": "fetchai", "lobehub.com": "lobehub",
    "clawhub.ai": "openclaw", "smithery.ai": "smithery-ai", "docker.com": "docker", "jetbrains.com": "JetBrains", "wordpress.org": "WordPress",
    "mozilla.org": "mozilla", "thunderbird.net": "thunderbird", "modelscope.cn": "modelscope", "openrouter.ai": "OpenRouterTeam",
    "zenodo.org": "zenodo", "npmjs.com": "npm", "pypi.org": "pypi", "crates.io": "rust-lang", "nuget.org": "NuGet", "packagist.org": "composer",
    "rubygems.org": "rubygems", "hex.pm": "hexpm", "artifacthub.io": "artifacthub", "gitlab.com": "gitlabhq", "open-vsx.org": "EclipseFdn",
    "activepieces.com": "activepieces", "terraform.io": "hashicorp", "comfy.org": "Comfy-Org", "dify.ai": "langgenius", "zed.dev": "zed-industries",
    "openml.org": "openml", "composio.dev": "ComposioHQ", "nodered.org": "node-red", "cursor.com": "cursor", "brew.sh": "Homebrew",
    "flathub.org": "flathub", "epoch.ai": "epoch-research", "physionet.org": "MIT-LCP", "doi.org": "datacite", "anaconda.org": "conda-forge",
    "r-universe.dev": "r-universe-org", "obsidian.md": "obsidianmd", "gnome.org": "GNOME", "kestra.io": "kestra-io", "bio.tools": "bio-tools",
}


def logo_url(r: CatalogueResource) -> str | None:
    """The maker's own picture: its GitHub or Hugging Face avatar, else the logo of the place it is published.
    The browser loads it from there; nothing is mirrored."""
    if repo := github_repo(r.repo_url) or github_repo(r.website_url):
        return f"https://github.com/{repo.split('/')[0]}.png?size=96"
    for url in (r.website_url, r.source_url, r.repo_url):
        try:
            parts = urlsplit(url or "")
            host = (parts.hostname or "").lower()
        except ValueError:
            continue
        path = [p for p in parts.path.split("/") if p]
        if host == "github.com" and path and re.fullmatch(r"[A-Za-z0-9-]{1,39}", path[0]):
            return f"https://github.com/{path[0]}.png?size=96"
        if host == "huggingface.co":
            path = path[1:] if path[:1] in (["spaces"], ["datasets"]) else path
            if len(path) >= 2 and re.fullmatch(r"[A-Za-z0-9][\w.-]{0,95}", path[0], re.ASCII):
                return f"https://huggingface.co/api/avatars/{path[0]}"
            return "https://github.com/huggingface.png?size=96"
        labels = host.split(".")
        for i in range(len(labels) - 1):
            if owner := _HOST_LOGOS.get(".".join(labels[i:])):
                return f"https://github.com/{owner}.png?size=96"
    return None


def card(r: CatalogueResource) -> dict[str, Any]:
    return {
        "slug": r.slug,
        "name": r.name,
        "resource_type": r.resource_type,
        "categories": list(r.categories or []),
        "subcategories": list(r.subcategories or []),
        "summary": r.summary,
        "publisher": r.publisher,
        "license": r.license,
        "license_class": r.license_class,
        "pricing": r.pricing,
        "maintenance_status": r.maintenance_status,
        "information_status": r.information_status,
        "source": r.source,
        "tags": list(r.tags or [])[:8],
        "attributes": r.attributes or {},
        "website_url": r.website_url,
        "repo_url": r.repo_url,
        "popularity": r.popularity,
        "logo_url": logo_url(r),
        "verified_checks": verification_summary(r.verification)["passed"],
        "network_agent_id": str(r.network_agent_id) if r.network_agent_id else None,
        "updated_at": r.updated_at.isoformat() if r.updated_at else None,
    }


def detail(
    r: CatalogueResource,
    relations: list[dict[str, Any]],
    sources: list[CatalogueSourceRecord],
) -> dict[str, Any]:
    out = card(r)
    out.update(
        {
            "id": str(r.id),
            "description": r.description,
            "docs_url": r.docs_url,
            "api_url": r.api_url,
            "download_url": r.download_url,
            "package": r.package or {},
            "install": r.install,
            "version": r.version,
            "tags": list(r.tags or []),
            "source_id": r.source_id,
            "source_url": r.source_url,
            "verification": verification_summary(r.verification),
            "released_at": r.released_at.isoformat() if r.released_at else None,
            "created_at": r.created_at.isoformat() if r.created_at else None,
            "last_checked_at": r.last_checked_at.isoformat() if r.last_checked_at else None,
            "relations": relations,
            "sources": [
                {
                    "source": s.source,
                    "source_id": s.source_id,
                    "source_url": s.source_url,
                    "fields": s.fields,
                    "fetched_at": s.fetched_at.isoformat() if s.fetched_at else None,
                }
                for s in sources
            ],
        }
    )
    return out


# --------------------------------------------------------------------------- #
# Search                                                                      #
# --------------------------------------------------------------------------- #


def facet_condition(key: str, values: list[Any]):
    """SQL condition for one facet; values of the same facet are OR-ed."""
    if not values:
        return None
    if key in COLUMN_FACETS:
        return getattr(R, key).in_([str(v) for v in values])
    conds = []
    for v in values:
        if isinstance(v, bool) or str(v).lower() in ("true", "false"):
            flag = v if isinstance(v, bool) else str(v).lower() == "true"
            conds.append(R.attributes.contains({key: flag}))
        else:
            # Multi-value facets are stored as arrays, single ones as scalars.
            conds.append(or_(R.attributes.contains({key: [str(v)]}), R.attributes.contains({key: str(v)})))
    return or_(*conds)


def range_condition(key: str, low: float | None, high: float | None):
    value = cast(R.attributes[key].astext, Float)
    conds = [func.jsonb_typeof(R.attributes[key]) == "number"]
    if low is not None:
        conds.append(value >= low)
    if high is not None:
        conds.append(value <= high)
    return and_(*conds)


SEMANTIC_MAX_DISTANCE = 0.45  # cosine distance; closer listings count as matches even without shared words


def _text_condition(text: str, vector: list[float] | None = None):
    tsq = func.websearch_to_tsquery("english", text)
    matches = [
        R.search_vector.op("@@")(tsq),
        func.similarity(R.name, text) > 0.3,
        R.name.ilike(f"%{_escape_like(text)}%"),
    ]
    if not text.isascii():  # the index knows English words only
        matches.append(and_(*(R.search_text.ilike(f"%{_escape_like(w)}%") for w in text.split())))
    score = func.ts_rank_cd(R.search_vector, tsq) + func.similarity(R.name, text) * 2 + case(
        (func.lower(R.name) == text.lower(), 5.0), else_=0.0
    ) + func.log(1 + _standing()) / 3
    if vector is not None:
        distance = R.embedding.cosine_distance(vector)
        matches.append(distance < SEMANTIC_MAX_DISTANCE)
        score = score + func.coalesce(1 - distance, 0) * 2
    return or_(*matches), score


def _escape_like(text: str) -> str:
    return re.sub(r"([%_\\])", r"\\\1", text)


def _does(does: dict[str, list[str]]):
    """What a listing states about itself decides; its topics only where it states nothing."""
    said = [k for k in does if k != "subcategories"]
    silent = [func.coalesce(R.attributes[k].astext, "[]") == "[]" for k in said]
    return or_(*(facet_condition(k, does[k]) for k in said), and_(R.subcategories.overlap(does.get("subcategories") or []), *silent))


def build_conditions(
    parsed: ParsedQuery,
    *,
    subcategory: str | None,
    use_text: bool = True,
    vector: list[float] | None = None,
):
    conds = [R.hidden.is_(False)]
    if parsed.category:
        conds.append(R.categories.contains([parsed.category]))
    if subcategory:
        conds.append(R.subcategories.contains([subcategory]))
    for key, values in parsed.filters.items():
        cond = facet_condition(key, values)
        if cond is not None:
            conds.append(cond)
    for key, (low, high) in parsed.ranges.items():
        conds.append(range_condition(key, low, high))
    score = None
    does = _does(parsed.does) if parsed.does else None
    if use_text and parsed.text:
        match, score = _text_condition(parsed.text, vector)
        if does is not None and not parsed.category:
            match, score = or_(match, does), score + case((does, 6.0), else_=0.0)
        conds.append(match)
    if does is not None and parsed.category:
        conds.append(does)
    return conds, score


def _fits_first(parsed: ParsedQuery):
    """With a memory limit, "relevant" means the most capable models that fit, not the most downloaded small ones."""
    if parsed.category != "models" or parsed.ranges.get("min_vram_gb", (None, None))[1] is None:
        return None
    size = func.greatest(cast(R.attributes["parameters_b"].astext, Float), 0.1)
    fit = 2 * func.log(2, cast(size, Numeric)) + func.log(cast(1 + func.coalesce(R.popularity, 0), Numeric))
    words = parsed.text.split()  # those with the typed words in their name go before those that only mention them
    named = [case((and_(*(R.name.icontains(w, autoescape=True) for w in words)), 1), else_=0).desc()] if words else []
    return [*named, fit.desc().nulls_last()]


def _free_first(parsed: ParsedQuery):
    """Asked for free GPUs, the ones without an end date come before trials and those one applies for."""
    if "free_gpu" not in parsed.filters:
        return None
    return [case({how: n for n, how in enumerate(FREE_GPU)}, value=R.attributes["free_gpu"].astext, else_=len(FREE_GPU))]


def _standing():
    """``facts.standing`` in SQL."""
    per: dict[int, list[str]] = {}
    for source, n in facts.COUNTS_PER_STAR.items():
        per.setdefault(n, []).append(source)
    return func.coalesce(R.popularity, 0) / case(*((R.source.in_(names), float(n)) for n, names in per.items()), else_=1.0)


def _order(sort: str, score, fits=None, kind: str | None = None):
    if sort == "relevance" and fits is not None:
        return [*fits, R.name]
    if sort == "relevance" and score is not None:
        return [score.desc(), _standing().desc(), R.name]
    if sort == "relevance" and kind:  # looking through a kind: things of that kind before those that also belong to it
        return [case((R.resource_type == kind, 1), else_=0).desc(), _standing().desc(), R.name]
    return {
        "popular": [_standing().desc(), R.name],
        "newest": [R.created_at.desc(), R.name],
        "updated": [R.updated_at.desc(), R.name],
        "name": [func.lower(R.name)],
    }.get(sort, [_standing().desc(), R.updated_at.desc(), R.name])


async def search(
    db: AsyncSession,
    *,
    q: str = "",
    category: str | None = None,
    subcategory: str | None = None,
    filters: dict[str, list[Any]] | None = None,
    ranges: dict[str, tuple[float | None, float | None]] | None = None,
    sort: str = "relevance",
    page: int = 1,
    per_page: int = 24,
    understand: bool = True,
    with_facets: bool = False,
) -> dict[str, Any]:
    if category and category not in BY_SLUG:
        raise ValueError(f"Unknown category '{category}'")
    sort = sort if sort in SORTS else "relevance"
    page = max(1, page)
    per_page = max(1, min(per_page, MAX_PER_PAGE))

    parsed = parse_query(q, category) if (understand and q) else ParsedQuery(text=(q or "").strip(), category=category)
    for key, values in (filters or {}).items():
        parsed.filters[key] = list(values)
    for key, bounds in (ranges or {}).items():
        parsed.ranges[key] = bounds

    vector = await semantic.query_vector(parsed.text) if parsed.text else None
    conds, score = build_conditions(parsed, subcategory=subcategory, vector=vector)
    total = (await db.execute(select(func.count()).select_from(R).where(*conds))).scalar() or 0
    relaxed = False
    if total == 0 and q and understand and parsed.understood:
        # The interpretation over-constrained the search: fall back to the words as typed.
        parsed = ParsedQuery(text=" ".join(q.split()), category=category, filters=dict(filters or {}),
                             ranges=dict(ranges or {}))
        vector = await semantic.query_vector(parsed.text) if parsed.text else None
        conds, score = build_conditions(parsed, subcategory=subcategory, vector=vector)
        total = (await db.execute(select(func.count()).select_from(R).where(*conds))).scalar() or 0
        relaxed = True

    exact_total, order = total, _order(sort, score, _fits_first(parsed) or _free_first(parsed), parsed.category)
    if 0 < total < BROADEN_BELOW and understand and parsed.understood and "free_gpu" not in parsed.filters and (words := typed_words(q)):
        # Many listings do not state every attribute: after the exact matches, list those with the typed words.
        broad = ParsedQuery(text=words, category=category, filters=dict(filters or {}), ranges=dict(ranges or {}))
        broad_conds, broad_score = build_conditions(broad, subcategory=subcategory)
        exact = and_(*conds)
        conds = [or_(exact, and_(*broad_conds))]
        total = (await db.execute(select(func.count()).select_from(R).where(*conds))).scalar() or 0
        order = _order(sort, broad_score, _fits_first(parsed))
        if sort == "relevance":
            order.insert(0, case((exact, 1), else_=0).desc())

    rows = (
        await db.execute(
            select(R).where(*conds).order_by(*order).offset((page - 1) * per_page).limit(per_page)
        )
    ).scalars().all()

    result: dict[str, Any] = {
        "query": parsed.to_dict(),
        "relaxed": relaxed,
        "total": total,
        "exact_total": exact_total,
        "page": page,
        "per_page": per_page,
        "pages": (total + per_page - 1) // per_page,
        "items": [card(r) for r in rows],
        "semantic": vector is not None,
    }
    if with_facets:
        result["facets"] = await facet_counts(db, conds, parsed.category)
        # A filter's other options are counted as if it were not set, so a second choice can be added to the first.
        for key in [k for k in parsed.filters if k in result["facets"]]:
            others = ParsedQuery(text=parsed.text, category=parsed.category, ranges=parsed.ranges, does=parsed.does,
                                 filters={k: v for k, v in parsed.filters.items() if k != key})
            wider, _ = build_conditions(others, subcategory=subcategory, vector=vector)
            result["facets"][key] = (await facet_counts(db, wider, parsed.category, only=key))[key]
        wider, _ = build_conditions(parsed, subcategory=None, vector=vector)
        result["subcategories"] = {str(k): int(n) for k, n in (await db.execute(
            select(func.unnest(R.subcategories), func.count()).where(*wider).group_by(literal_column("1")))).all()}
    return result


async def facet_counts(db: AsyncSession, conds: list, category: str | None, only: str | None = None) -> dict[str, dict[str, int]]:
    """How many results each option of each facet would keep (for the filter panel)."""
    known = BY_SLUG[category].all_facets if category else COMMON_FACETS
    base = select(R).where(*conds).subquery()
    counts: dict[str, dict[str, int]] = {}
    if not category and not only:
        counts["category"] = {str(k): int(n) for k, n in (await db.execute(
            select(func.unnest(R.categories), func.count()).where(*conds).group_by(literal_column("1")))).all()}
    for f in known:
        if only and f.key != only:
            continue
        if f.type == "range":  # a number can only be asked for where it is known
            counts[f.key] = {"stated": int((await db.execute(
                select(func.count()).select_from(base).where(func.jsonb_typeof(base.c.attributes[f.key]) == "number"))).scalar() or 0)}
            continue
        if f.key in COLUMN_FACETS:
            col = base.c[f.key]
            rows = (await db.execute(select(col, func.count()).group_by(col))).all()
        elif f.type == "bool":
            col = base.c.attributes[f.key].astext
            rows = (
                await db.execute(select(col, func.count()).where(col.in_(("true", "false"))).group_by(col))
            ).all()
        else:
            attr = base.c.attributes[f.key]
            as_array = case(
                (func.jsonb_typeof(attr) == "array", attr),
                else_=func.jsonb_build_array(attr),
            )
            value = func.jsonb_array_elements_text(as_array).table_valued("value").render_derived()
            rows = (
                await db.execute(
                    select(value.c.value, func.count())
                    .select_from(base)
                    .join(value, literal(True))
                    .where(attr.isnot(None))
                    .group_by(value.c.value)
                )
            ).all()
        counts[f.key] = {str(k): int(n) for k, n in rows if k is not None}
    return counts


async def suggest(db: AsyncSession, prefix: str, limit: int = 8) -> list[dict[str, Any]]:
    """Autocomplete: names starting with or close to what was typed (typo tolerant)."""
    prefix = prefix.strip()
    if len(prefix) < 2:
        return []
    rows = (
        await db.execute(
            select(R.slug, R.name, R.resource_type)
            .where(
                R.hidden.is_(False),
                or_(R.name.ilike(f"{_escape_like(prefix)}%"), func.similarity(R.name, prefix) > 0.25),
            )
            .order_by(
                case((R.name.ilike(f"{_escape_like(prefix)}%"), 0), else_=1),
                func.similarity(R.name, prefix).desc(),
                R.popularity.desc(),
            )
            .limit(max(1, min(limit, 20)))
        )
    ).all()
    categories = [
        {"type": "category", "slug": c.slug, "name": c.name}
        for c in BY_SLUG.values()
        if c.name.lower().startswith(prefix.lower()) or any(k.startswith(prefix.lower()) for k in c.keywords)
    ][:3]
    return categories + [{"type": "resource", "slug": s, "name": n, "resource_type": t} for s, n, t in rows]


# --------------------------------------------------------------------------- #
# Detail                                                                      #
# --------------------------------------------------------------------------- #


async def get_resource(db: AsyncSession, slug: str) -> dict[str, Any] | None:
    r = (await db.execute(select(R).where(R.slug == slug, R.hidden.is_(False)))).scalar_one_or_none()
    if r is None:
        return None
    rels = []
    out_rows = (
        await db.execute(
            select(CatalogueRelation, R)
            .join(R, R.id == CatalogueRelation.to_id)
            .where(CatalogueRelation.from_id == r.id, R.hidden.is_(False))
        )
    ).all()
    in_rows = (
        await db.execute(
            select(CatalogueRelation, R)
            .join(R, R.id == CatalogueRelation.from_id)
            .where(CatalogueRelation.to_id == r.id, R.hidden.is_(False))
        )
    ).all()
    for rel, other_r, direction in [(a, b, "out") for a, b in out_rows] + [(a, b, "in") for a, b in in_rows]:
        rels.append(
            {
                "relation": rel.relation,
                "direction": direction,
                "evidence_url": rel.evidence_url,
                "source": rel.source,
                "resource": {"slug": other_r.slug, "name": other_r.name, "resource_type": other_r.resource_type},
            }
        )
    sources = (
        await db.execute(select(CatalogueSourceRecord).where(CatalogueSourceRecord.resource_id == r.id))
    ).scalars().all()
    data = detail(r, rels, list(sources))
    data["alternatives"] = await alternatives(db, r)
    versions = (
        await db.execute(
            select(CatalogueVersion)
            .where(CatalogueVersion.resource_id == r.id)
            .order_by(CatalogueVersion.seen_at.desc())
            .limit(20)
        )
    ).scalars().all()
    data["versions"] = [
        {"version": v.version, "source": v.source, "seen_at": v.seen_at.isoformat() if v.seen_at else None}
        for v in versions
    ]
    return data


async def alternatives(db: AsyncSession, r: CatalogueResource, limit: int = 6) -> list[dict[str, Any]]:
    """Same primary category and at least one shared subcategory or tag."""
    shared = []
    if r.subcategories:
        shared.append(R.subcategories.overlap(list(r.subcategories)))
    if r.tags:
        shared.append(R.tags.overlap(list(r.tags)))
    if not shared:
        return []
    rows = (
        await db.execute(
            select(R)
            .where(R.hidden.is_(False), R.id != r.id, R.resource_type == r.resource_type, or_(*shared))
            .order_by(R.popularity.desc())
            .limit(limit)
        )
    ).scalars().all()
    return [card(x) for x in rows]


async def category_overview(db: AsyncSession) -> dict[str, int]:
    """Number of visible resources in each category (a resource counts in each of its categories)."""
    cat = func.unnest(R.categories).label("category")
    sub = select(cat).where(R.hidden.is_(False)).subquery()
    rows = (await db.execute(select(sub.c.category, func.count()).group_by(sub.c.category))).all()
    return {str(c): int(n) for c, n in rows}


# --------------------------------------------------------------------------- #
# Writing (seed, ingestion, accepted submissions)                             #
# --------------------------------------------------------------------------- #


def prepare(record: dict[str, Any]) -> dict[str, Any]:
    """Validate and normalise a record before it touches the database."""
    rec = dict(record)
    cats = list(dict.fromkeys(rec.get("categories") or [rec.get("resource_type")]))
    if not cats or not all(c in BY_SLUG for c in cats):
        raise ValueError(f"Unknown category in {cats}")
    rec["resource_type"] = rec.get("resource_type") or cats[0]
    if rec["resource_type"] not in cats:
        cats.insert(0, rec["resource_type"])
    rec["categories"] = cats
    rec["name"] = (rec.get("name") or "").strip()
    if not rec["name"]:
        raise ValueError("name is required")
    rec["attributes"] = validate_attributes(cats, rec.get("attributes") or {})
    for key in ("website_url", "repo_url", "docs_url", "api_url", "download_url", "source_url"):
        if rec.get(key):
            norm = normalize_url(rec[key])
            if norm is None:
                raise ValueError(f"{key} is not a valid http(s) URL")
            # Keep the original link for people, but canonicalise repositories for dedupe.
            rec[key] = norm if key == "repo_url" else rec[key].strip()
    if not rec.get("license_class"):
        weights = "open-weight" in (rec["attributes"].get("availability") or [])
        rec["license_class"] = license_class(rec.get("license"), weights=weights)
    rec.setdefault("summary", "")
    for key in ("name", "summary", "description"):
        if rec.get(key):
            clean = without_keys(rec[key])
            if clean != rec[key] and not re.search(r"\w", clean):
                raise ValueError(f"{key} is only a secret key")
            rec[key] = clean
    rec["subcategories"] = [slugify(s) for s in rec.get("subcategories") or []]
    rec["tags"] = sorted({t.strip().lower() for t in rec.get("tags") or [] if t and t.strip()})[:30]
    facts.derive(rec)
    rec["search_text"] = build_search_text(rec)
    return rec


async def _find_duplicate(db: AsyncSession, rec: dict[str, Any]) -> CatalogueResource | None:
    if rec.get("source_id"):
        found = (
            await db.execute(select(R).where(R.source == rec["source"], R.source_id == rec["source_id"]))
        ).scalar_one_or_none()
        if found:
            return found
    conds = []
    if github_repo(rec.get("repo_url")):
        conds.append(R.repo_url == rec["repo_url"])
    for registry, name in (rec.get("package") or {}).items():
        if name:
            conds.append(R.package.contains({registry: name}))
    if rec["source"] == "editorial" and not rec.get("source_id"):  # the starter set has no numbers, only names
        conds.append(and_(R.source == "editorial", R.name == rec["name"]))
    hf = (rec.get("attributes") or {}).get("hf_id")
    if hf:
        conds.append(R.attributes.contains({"hf_id": hf}))
    if not conds:
        return None
    return (await db.execute(select(R).where(or_(*conds)).limit(1))).scalars().first()


async def _unique_slug(db: AsyncSession, wanted: str) -> str:
    slug = wanted
    n = 2
    while (await db.execute(select(R.id).where(R.slug == slug))).first():
        slug = f"{wanted}-{n}"
        n += 1
    return slug


async def upsert(db: AsyncSession, record: dict[str, Any]) -> tuple[CatalogueResource, str]:
    """Insert a resource, or merge it into the existing listing it duplicates.

    Returns ``(resource, action)`` where action is ``created``, ``updated``,
    ``merged`` (another source's listing gained this source) or ``unchanged``.
    """
    rec = prepare(record)
    rec.setdefault("source", "editorial")
    fields = {k: rec.get(k) for k in (*MERGEABLE_FIELDS, "name", "categories", "attributes", "tags", "package")}
    digest = content_hash(fields)
    existing = await _find_duplicate(db, rec)
    now = _now()

    if existing is None:
        res = R(
            id=uuid.uuid4(),
            slug=await _unique_slug(db, rec.get("slug") or slugify(rec["name"])),
            **{
                k: rec.get(k)
                for k in (
                    "name", "resource_type", "categories", "subcategories", "summary", "description", "publisher",
                    "website_url", "repo_url", "docs_url", "api_url", "download_url", "install", "version",
                    "license", "license_class", "tags", "attributes", "source", "source_id", "source_url",
                    "released_at", "search_text",
                )
            },
            package=rec.get("package") or {},
            pricing=rec.get("pricing") or "unknown",
            maintenance_status=rec.get("maintenance_status") or "unknown",
            information_status=rec.get("information_status") or "unverified",
            verification=rec.get("verification") or {},
            popularity=int(rec.get("popularity") or 0),
            last_checked_at=now,
        )
        db.add(res)
        await db.flush()
        action = "created"
    else:
        res = existing
        same_source = res.source == rec["source"]
        protected = res.information_status in PROTECTED_STATUSES and not same_source
        changed = False
        for key in MERGEABLE_FIELDS:
            new = rec.get(key)
            if new in (None, "") or getattr(res, key) == new:
                continue
            if same_source or (not protected and getattr(res, key) in (None, "")):
                setattr(res, key, new)
                changed = True
        merged_cats = list(dict.fromkeys([*(res.categories or []), *rec["categories"]]))
        if merged_cats != list(res.categories or []):
            res.categories = merged_cats
            changed = True
        attrs = facts.merge(res.attributes or {}, rec["attributes"], same_source)
        changed = changed or attrs != (res.attributes or {})
        res.attributes = attrs
        res.subcategories = list(dict.fromkeys([*(res.subcategories or []), *rec["subcategories"]]))
        if rec.get("maintenance_status") and not protected:
            res.maintenance_status = rec["maintenance_status"]
        res.tags = sorted(set(res.tags or []) | set(rec["tags"]))[:30]
        res.package = {**(rec.get("package") or {}), **(res.package or {})}
        res.popularity = facts.joint_popularity(res.source, res.popularity, rec["source"], rec.get("popularity"))
        res.search_text = build_search_text(
            {**rec, "name": res.name, "summary": res.summary, "description": res.description, "tags": res.tags,
             "categories": res.categories, "attributes": res.attributes, "publisher": res.publisher}
        )
        res.last_checked_at = now
        action = ("updated" if changed else "unchanged") if same_source else "merged"

    if rec.get("source_id"):
        source_row = (
            await db.execute(
                select(CatalogueSourceRecord).where(
                    CatalogueSourceRecord.resource_id == res.id,
                    CatalogueSourceRecord.source == rec["source"],
                    CatalogueSourceRecord.source_id == rec["source_id"],
                )
            )
        ).scalar_one_or_none()
        if source_row is None:
            db.add(
                CatalogueSourceRecord(
                    resource_id=res.id,
                    source=rec["source"],
                    source_id=rec["source_id"],
                    source_url=rec.get("source_url"),
                    fields=_jsonable(fields),
                    content_hash=digest,
                    fetched_at=now,
                )
            )
        elif source_row.content_hash != digest:
            source_row.fields = _jsonable(fields)
            source_row.content_hash = digest
            source_row.fetched_at = now
        else:
            source_row.fetched_at = now
    if rec.get("version"):
        await record_version(db, res.id, str(rec["version"]), rec["source"])
    await db.flush()
    return res, action


async def record_version(db: AsyncSession, resource_id: uuid.UUID, version: str, source: str) -> bool:
    """Remember a version the first time any source reports it. Returns True when it is new."""
    version = version.strip()[:100]
    if not version:
        return False
    seen = (
        await db.execute(
            select(CatalogueVersion.id).where(
                CatalogueVersion.resource_id == resource_id, CatalogueVersion.version == version
            )
        )
    ).first()
    if seen:
        return False
    db.add(CatalogueVersion(resource_id=resource_id, version=version, source=source))
    return True


def _jsonable(fields: dict[str, Any]) -> dict[str, Any]:
    return {k: (v.isoformat() if isinstance(v, datetime) else v) for k, v in fields.items() if v not in (None, "", [], {})}


async def add_relation(
    db: AsyncSession, from_slug: str, relation: str, to_slug: str, *, evidence_url: str | None, source: str
) -> bool:
    ids = dict(
        (await db.execute(select(R.slug, R.id).where(R.slug.in_((from_slug, to_slug))))).all()
    )
    if from_slug not in ids or to_slug not in ids or from_slug == to_slug:
        return False
    exists = (
        await db.execute(
            select(CatalogueRelation.id).where(
                CatalogueRelation.from_id == ids[from_slug],
                CatalogueRelation.to_id == ids[to_slug],
                CatalogueRelation.relation == relation,
            )
        )
    ).first()
    if not exists:
        db.add(
            CatalogueRelation(
                from_id=ids[from_slug], to_id=ids[to_slug], relation=relation, evidence_url=evidence_url, source=source
            )
        )
        await db.flush()
    return True


__all__ = [
    "SORTS",
    "add_relation",
    "card",
    "category_overview",
    "dedupe_keys",
    "detail",
    "get_resource",
    "prepare",
    "search",
    "suggest",
    "upsert",
]
