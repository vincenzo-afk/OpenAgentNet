"""Research paper tracker.

Papers come from the official arXiv API (metadata is CC0; the API asks for at
most one request every three seconds) and citation counts from OpenAlex (CC0).
Topics are assigned from the paper's own arXiv categories and words in its
title and abstract, and the page says so. There are no generated summaries:
the abstract shown is the authors' own.
"""

from __future__ import annotations

import asyncio
import logging
import os
import re
import time
import xml.etree.ElementTree as ET
from datetime import UTC, datetime, timedelta
from typing import Any
from urllib.parse import quote

import httpx
from sqlalchemy import Text, and_, cast, func, or_, select
from sqlalchemy.dialects.postgresql import ARRAY, insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.catalogue.connectors import USER_AGENT, SourceUnavailable
from app.catalogue.identity import normalize_url
from app.models.catalogue import CatalogueResource
from app.models.intel import ResearchPaper

log = logging.getLogger(__name__)
ARXIV_API = "https://export.arxiv.org/api/query"
OPENALEX_API = "https://api.openalex.org/works"
ATOM = "{http://www.w3.org/2005/Atom}"
ARXIV_NS = "{http://arxiv.org/schemas/atom}"

# slug -> (label, arXiv categories, words that place a paper in the topic)
TOPICS: dict[str, tuple[str, tuple[str, ...], tuple[str, ...]]] = {
    "llm": ("Large language models", (), ("large language model", "llm", "language models")),
    "slm": ("Small language models", (), ("small language model", "slm", "on-device")),
    "architectures": ("Transformer and alternative architectures", (),
                      ("transformer", "state space model", "mamba", "mixture of experts", "attention mechanism",
                       "recurrent", "architecture")),
    "agents": ("AI agents and agentic systems", (), ("agent", "agentic", "tool use", "tool-use", "function calling")),
    "multi-agent": ("Multi-agent systems", ("cs.MA",), ("multi-agent", "multiagent")),
    "reasoning": ("Reasoning and inference", (), ("reasoning", "chain-of-thought", "chain of thought",
                                                  "test-time compute", "inference-time")),
    "rl": ("Reinforcement learning", (), ("reinforcement learning", "rlhf", "policy optimization", "reward model")),
    "vision": ("Computer vision", ("cs.CV",), ("image classification", "object detection", "segmentation")),
    "nlp": ("Natural language processing", ("cs.CL",), ()),
    "multimodal": ("Multimodal AI", (), ("multimodal", "vision-language", "vision language", "audio-visual")),
    "speech": ("Speech and audio", ("eess.AS", "cs.SD"), ("speech", "audio", "asr", "text-to-speech")),
    "generation": ("Image and video generation", (), ("diffusion", "image generation", "video generation",
                                                      "text-to-image", "text-to-video")),
    "compression": ("Compression and quantization", (), ("quantization", "pruning", "distillation", "compression",
                                                         "low-bit")),
    "training": ("Training and fine-tuning", (), ("fine-tuning", "finetuning", "pretraining", "pre-training",
                                                  "instruction tuning", "lora")),
    "rag": ("RAG and retrieval", ("cs.IR",), ("retrieval-augmented", "retrieval augmented", "rag", "retrieval")),
    "safety": ("Safety and alignment", (), ("alignment", "safety", "harmful", "red teaming", "interpretability")),
    "security": ("AI security", ("cs.CR",), ("jailbreak", "prompt injection", "adversarial", "backdoor")),
    "infrastructure": ("AI infrastructure", ("cs.DC",), ("serving", "throughput", "kv cache", "distributed training",
                                                         "inference system")),
    "evaluation": ("Evaluation and benchmarking", (), ("benchmark", "evaluation", "leaderboard")),
    "hardware": ("Hardware and optimization", ("cs.AR",), ("gpu", "accelerator", "fpga", "kernel")),
}
DEFAULT_ARXIV_CATEGORIES = ("cs.AI", "cs.CL", "cs.LG", "cs.CV", "cs.MA", "cs.IR")
_GITHUB_IN_TEXT = re.compile(r"https?://github\.com/[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+")
_ARXIV_ID = re.compile(r"^\d{4}\.\d{4,5}$")


def _now() -> datetime:
    return datetime.now(UTC)


def _dt(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None


def classify(title: str, abstract: str, categories: list[str]) -> list[str]:
    text = f" {title} {abstract} ".lower()
    found = []
    for slug, (_, cats, words) in TOPICS.items():
        if any(c in categories for c in cats) or any(re.search(rf"\b{re.escape(w)}\b", text) for w in words):
            found.append(slug)
    return found


def parse_arxiv(xml_text: str) -> list[dict[str, Any]]:
    """Parse an arXiv API Atom response into paper records."""
    # ElementTree does not fetch external entities, but entity *declarations* can still
    # be used for expansion attacks; a well-formed arXiv response never contains them.
    head = xml_text[:2000].upper()
    if "<!DOCTYPE" in head or "<!ENTITY" in xml_text.upper():
        raise SourceUnavailable("arxiv: response contained a DTD")
    try:
        root = ET.fromstring(xml_text)  # nosec B314
    except ET.ParseError as exc:
        raise SourceUnavailable("arxiv: response was not valid XML") from exc
    out = []
    for entry in root.findall(f"{ATOM}entry"):
        raw_id = (entry.findtext(f"{ATOM}id") or "").strip()
        m = re.search(r"arxiv\.org/abs/([^\s]+?)(v\d+)?$", raw_id)
        if not m:
            continue
        arxiv_id = m.group(1)
        title = " ".join((entry.findtext(f"{ATOM}title") or "").split())
        abstract = " ".join((entry.findtext(f"{ATOM}summary") or "").split())
        authors, affiliations = [], []
        for a in entry.findall(f"{ATOM}author"):
            name = (a.findtext(f"{ATOM}name") or "").strip()
            if name:
                authors.append(name)
            for aff in a.findall(f"{ARXIV_NS}affiliation"):
                if aff.text and aff.text.strip() not in affiliations:
                    affiliations.append(aff.text.strip())
        cats = [c.get("term") for c in entry.findall(f"{ATOM}category") if c.get("term")]
        pdf = next((ln.get("href") for ln in entry.findall(f"{ATOM}link") if ln.get("title") == "pdf"), None)
        doi = entry.findtext(f"{ARXIV_NS}doi")
        venue = entry.findtext(f"{ARXIV_NS}journal_ref")
        comment = entry.findtext(f"{ARXIV_NS}comment") or ""
        code = sorted({u.rstrip(".") for u in _GITHUB_IN_TEXT.findall(abstract + " " + comment)})
        out.append({
            "arxiv_id": arxiv_id,
            "slug": "arxiv-" + arxiv_id.replace("/", "-"),
            "title": title,
            "abstract": abstract,
            "authors": authors,
            "affiliations": affiliations,
            "source_categories": cats,
            "topics": classify(title, abstract, cats),
            "paper_type": "journal" if venue else "preprint",
            "venue": " ".join(venue.split()) if venue else None,
            "doi": doi.strip() if doi else None,
            "url": f"https://arxiv.org/abs/{arxiv_id}",
            "pdf_url": pdf.replace("http://", "https://") if pdf else f"https://arxiv.org/pdf/{arxiv_id}",
            "code_urls": code,
            "published_at": _dt(entry.findtext(f"{ATOM}published")),
            "source_updated_at": _dt(entry.findtext(f"{ATOM}updated")),
        })
    return out


class ArxivConnector:
    name = "arxiv"

    def __init__(self, client: httpx.AsyncClient | None = None, *, delay: float = 3.1):
        self.client = client or httpx.AsyncClient(timeout=40, headers={"User-Agent": USER_AGENT})
        self.delay = delay

    async def fetch(self, categories: tuple[str, ...] = DEFAULT_ARXIV_CATEGORIES, limit: int = 200,
                    query: str | None = None, page_size: int = 100) -> list[dict[str, Any]]:
        search = " OR ".join(f"cat:{c}" for c in categories)
        if query:
            search = f"({search}) AND all:{query}"
        papers: list[dict[str, Any]] = []
        start, page = 0, min(page_size, limit)
        while start < limit:
            try:
                resp = await self._page({"search_query": search, "sortBy": "submittedDate", "sortOrder": "descending",
                                         "start": start, "max_results": page})
            except SourceUnavailable as exc:
                if not papers:
                    raise
                log.warning("%s after %d papers; keeping those", exc, len(papers))
                break
            batch = parse_arxiv(resp.text)
            papers.extend(batch)
            if len(batch) < page:
                break
            start += page
            await asyncio.sleep(self.delay)
        return papers[:limit]


    async def _page(self, params: dict[str, Any]) -> httpx.Response:
        """One result page. arXiv often answers 5xx on deep pages and recovers a few seconds later."""
        for attempt in (1, 2, 3):
            try:
                resp = await self.client.get(ARXIV_API, params=params)
                error = f"HTTP {resp.status_code}" if resp.status_code >= 400 else None
            except httpx.HTTPError as exc:
                resp, error = None, exc.__class__.__name__
            if error is None:
                return resp
            if attempt == 3 or (resp is not None and resp.status_code < 500):
                break
            await asyncio.sleep(self.delay * 2 * attempt)
        raise SourceUnavailable(f"arxiv: {error}")


_arxiv_turn = asyncio.Lock()
_arxiv_last = 0.0


async def older(q: str = "", topic: str | None = None, before: str | None = None, size: int = 40,
                client: httpx.AsyncClient | None = None) -> tuple[list[dict[str, Any]], str | None]:
    """Papers submitted before a moment, straight from arXiv, and the moment the next page starts at.

    Paging by date instead of by offset reaches as far back as arXiv goes. Requests
    take turns, three seconds apart, as the API asks.
    """
    global _arxiv_last
    parts = ["(" + " OR ".join(f"cat:{c}" for c in DEFAULT_ARXIV_CATEGORIES) + ")"]
    parts += [f"all:{w}" for w in re.findall(r"[a-z0-9][a-z0-9-]*", q.lower())[:8]]
    if topic:
        _, cats, words = TOPICS[topic]
        parts.append("(" + " OR ".join([f"cat:{c}" for c in cats] + [f'abs:"{w}"' for w in words[:5]]) + ")")
    at = _dt(before) or _now()
    parts.append(f"submittedDate:[199101010000 TO {at.astimezone(UTC):%Y%m%d%H%M}]")
    connector = ArxivConnector(client)
    async with _arxiv_turn:
        await asyncio.sleep(max(0.0, _arxiv_last + connector.delay - time.monotonic()))
        try:
            resp = await connector._page({"search_query": " AND ".join(parts), "sortBy": "submittedDate",
                                          "sortOrder": "descending", "start": 0, "max_results": size})
        finally:
            _arxiv_last = time.monotonic()
            if client is None:
                await connector.client.aclose()
    found = parse_arxiv(resp.text)
    last = min((p["published_at"] for p in found if p["published_at"]), default=None)
    if len(found) < size or last is None:
        return found, None
    if last >= at - timedelta(minutes=1):  # a full page inside one minute: step past it
        last = at - timedelta(minutes=1)
    return found, last.isoformat()


def _search_text(p: dict[str, Any]) -> str:
    return " ".join([p.get("title") or "", " ".join(p.get("authors") or []), p.get("abstract") or "",
                     " ".join(TOPICS[t][0] for t in p.get("topics") or [] if t in TOPICS)])


async def upsert_papers(db: AsyncSession, papers: list[dict[str, Any]]) -> dict[str, int]:
    created = updated = 0
    now = _now()
    for p in papers:
        values = {**p, "search_text": _search_text(p), "last_checked_at": now}
        stmt = insert(ResearchPaper).values(**values)
        update = {k: stmt.excluded[k] for k in values if k not in ("slug", "arxiv_id")}
        stmt = stmt.on_conflict_do_update(index_elements=["arxiv_id"], set_=update).returning(
            ResearchPaper.discovered_at
        )
        discovered = (await db.execute(stmt)).scalar_one()
        if discovered and abs((discovered - now).total_seconds()) < 5:
            created += 1
        else:
            updated += 1
    await db.commit()
    return {"seen": len(papers), "created": created, "updated": updated}


S2_API = "https://api.semanticscholar.org/graph/v1/paper"
S2_FIELDS = ("url,citationCount,influentialCitationCount,referenceCount,"
             "references.title,references.externalIds,references.year")


def parse_scholar(data: dict[str, Any], cap: int = 40) -> dict[str, Any]:
    """Keep counts and the reference list. The TLDR field is machine-generated and is never stored."""
    refs = []
    for r in data.get("references") or []:
        if not isinstance(r, dict) or not r.get("title"):
            continue
        ext = r.get("externalIds") if isinstance(r.get("externalIds"), dict) else {}
        refs.append({"title": str(r["title"])[:300], "year": r.get("year") if isinstance(r.get("year"), int) else None,
                     "arxiv_id": ext.get("ArXiv"), "doi": ext.get("DOI"), "s2_id": r.get("paperId")})
        if len(refs) >= cap:
            break
    out: dict[str, Any] = {"url": data.get("url"), "references": refs, "checked_at": _now().isoformat()}
    for key, field in (("citations", "citationCount"), ("influential_citations", "influentialCitationCount"),
                       ("reference_count", "referenceCount")):
        if isinstance(data.get(field), int):
            out[key] = data[field]
    return out


async def refresh_scholar(db: AsyncSession, client: httpx.AsyncClient | None = None, limit: int = 50,
                          delay: float = 1.1) -> dict[str, Any]:
    """Semantic Scholar's Graph API (set SEMANTIC_SCHOLAR_API_KEY for a dedicated rate limit)."""
    headers = {"User-Agent": USER_AGENT}
    if key := os.environ.get("SEMANTIC_SCHOLAR_API_KEY"):
        headers["x-api-key"] = key
    client = client or httpx.AsyncClient(timeout=20, headers=headers)
    rows = (await db.execute(
        select(ResearchPaper).where(ResearchPaper.arxiv_id.is_not(None) | ResearchPaper.doi.is_not(None))
        .order_by(ResearchPaper.scholar["checked_at"].astext.asc().nulls_first()).limit(limit)
    )).scalars().all()
    found, errors = 0, []
    for paper in rows:
        ident = f"arXiv:{paper.arxiv_id}" if paper.arxiv_id else f"DOI:{paper.doi}"
        try:
            resp = await client.get(f"{S2_API}/{ident}", params={"fields": S2_FIELDS})
        except httpx.HTTPError as exc:
            errors.append(f"semantic-scholar: {exc.__class__.__name__}")
            break
        if resp.status_code == 429:
            errors.append("semantic-scholar: rate limited (set SEMANTIC_SCHOLAR_API_KEY)")
            break
        if resp.status_code == 200:
            paper.scholar = parse_scholar(resp.json())
            found += 1
        elif resp.status_code == 404:
            paper.scholar = {"checked_at": _now().isoformat(), "not_found": True}
        await asyncio.sleep(delay)
    await db.commit()
    return {"checked": len(rows), "found": found, "errors": errors}


CROSSREF_API = "https://api.crossref.org/works"
CROSSREF_TYPES = {"journal-article": "journal", "proceedings-article": "conference", "posted-content": "preprint"}


def parse_crossref(msg: dict[str, Any]) -> dict[str, Any]:
    """The venue and paper type a Crossref record states. Nothing is inferred."""
    titles = [t for t in msg.get("container-title") or [] if isinstance(t, str) and t.strip()]
    kind = CROSSREF_TYPES.get(msg.get("type") or "")
    return {"venue": " ".join(titles[0].split())[:300] if titles else None, "paper_type": kind}


async def refresh_crossref(db: AsyncSession, client: httpx.AsyncClient | None = None, limit: int = 50,
                           delay: float = 0.5) -> dict[str, Any]:
    """Fill the journal or conference of papers that have a publisher DOI and no venue yet.
    arXiv's own DOIs (10.48550/...) are skipped: they name the preprint server, not a venue."""
    client = client or httpx.AsyncClient(timeout=20, headers={"User-Agent": USER_AGENT})
    rows = (await db.execute(
        select(ResearchPaper).where(ResearchPaper.doi.is_not(None), ResearchPaper.venue.is_(None),
                                    ~ResearchPaper.doi.ilike("10.48550/%"))
        .order_by(ResearchPaper.published_at.desc().nulls_last()).limit(limit)
    )).scalars().all()
    found, errors = 0, []
    for paper in rows:
        try:
            resp = await client.get(f"{CROSSREF_API}/{quote(paper.doi, safe='/')}")
        except httpx.HTTPError as exc:
            errors.append(f"crossref: {exc.__class__.__name__}")
            break
        if resp.status_code == 429:
            errors.append("crossref: rate limited")
            break
        if resp.status_code == 200:
            info = parse_crossref(resp.json().get("message") or {})
            if info["venue"]:
                paper.venue = info["venue"]
                if info["paper_type"]:
                    paper.paper_type = info["paper_type"]
                found += 1
        await asyncio.sleep(delay)
    await db.commit()
    return {"checked": len(rows), "found": found, "errors": errors}


async def refresh_citations(db: AsyncSession, client: httpx.AsyncClient | None = None, limit: int = 50,
                            delay: float = 0.2) -> dict[str, Any]:
    """Fetch citation counts from OpenAlex for papers checked longest ago."""
    client = client or httpx.AsyncClient(timeout=20, headers={"User-Agent": USER_AGENT})
    rows = (await db.execute(
        select(ResearchPaper).order_by(ResearchPaper.last_checked_at.asc().nulls_first()).limit(limit)
    )).scalars().all()
    found = 0
    errors: list[str] = []
    for paper in rows:
        doi = paper.doi or (f"10.48550/arXiv.{paper.arxiv_id}" if paper.arxiv_id else None)
        if not doi:
            continue
        try:
            resp = await client.get(f"{OPENALEX_API}/doi:{doi}")
        except httpx.HTTPError as exc:
            errors.append(f"openalex: {exc.__class__.__name__}")
            break
        if resp.status_code == 429:
            errors.append("openalex: rate limited")
            break
        paper.last_checked_at = _now()
        if resp.status_code == 200:
            data = resp.json()
            if isinstance(data.get("cited_by_count"), int):
                paper.citation_count = data["cited_by_count"]
                paper.citation_source = "OpenAlex"
                found += 1
            insts = []
            for a in data.get("authorships") or []:
                for inst in a.get("institutions") or []:
                    name = inst.get("display_name")
                    if name and name not in insts:
                        insts.append(name)
            if insts and not paper.affiliations:
                paper.affiliations = insts[:20]
        await asyncio.sleep(delay)
    await db.commit()
    return {"checked": len(rows), "with_citations": found, "errors": errors}


# --------------------------------------------------------------------------- #
# Reading                                                                      #
# --------------------------------------------------------------------------- #

def card(p: ResearchPaper) -> dict[str, Any]:
    return {
        "slug": p.slug,
        "title": p.title,
        "authors": p.authors[:8],
        "author_count": len(p.authors),
        "topics": p.topics,
        "published_at": p.published_at.isoformat() if p.published_at else None,
        "discovered_at": p.discovered_at.isoformat() if p.discovered_at else None,
        "has_code": bool(p.code_urls),
        "citation_count": p.citation_count,
        "venue": p.venue,
        "url": p.url,
        "abstract": (p.abstract[:280] + "…") if len(p.abstract) > 280 else p.abstract,
    }


async def search(
    db: AsyncSession, *, q: str = "", topic: str | None = None, author: str | None = None,
    has_code: bool | None = None, paper_type: str | None = None, since_days: int | None = None,
    min_citations: int | None = None, institution: str | None = None, venue: str | None = None,
    new_code: bool = False, sort: str = "newest", page: int = 1, per_page: int = 24,
) -> dict[str, Any]:
    conds = []
    rank = None
    if q.strip():
        tsq = func.websearch_to_tsquery("english", q.strip())
        conds.append(or_(ResearchPaper.search_vector.op("@@")(tsq), ResearchPaper.title.ilike(f"%{q.strip()}%")))
        rank = func.ts_rank(ResearchPaper.search_vector, tsq)
    if topic:
        conds.append(ResearchPaper.topics.contains(cast([topic], ARRAY(Text))))
    if author:
        conds.append(func.array_to_string(ResearchPaper.authors, "|").ilike(f"%{author}%"))
    if has_code is not None:
        conds.append(func.cardinality(ResearchPaper.code_urls) > 0 if has_code
                     else func.cardinality(ResearchPaper.code_urls) == 0)
    if paper_type:
        conds.append(ResearchPaper.paper_type == paper_type)
    if since_days:
        conds.append(ResearchPaper.published_at >= _now() - timedelta(days=since_days))
    if institution:
        conds.append(func.array_to_string(ResearchPaper.affiliations, "|").ilike(f"%{institution}%"))
    if venue:
        conds.append(ResearchPaper.venue.ilike(f"%{venue}%"))
    if new_code:
        # Code link present on a paper first published over 30 days ago: an implementation that came later.
        conds.append(and_(func.cardinality(ResearchPaper.code_urls) > 0,
                          ResearchPaper.published_at < _now() - timedelta(days=30),
                          ResearchPaper.source_updated_at >= _now() - timedelta(days=30)))
    if min_citations:
        conds.append(ResearchPaper.citation_count >= min_citations)
    where = and_(*conds) if conds else True
    total = (await db.execute(select(func.count()).select_from(ResearchPaper).where(where))).scalar_one()
    order = {
        "citations": [ResearchPaper.citation_count.desc().nulls_last()],
        "relevance": [rank.desc()] if rank is not None else [],
    }.get(sort, []) + [ResearchPaper.published_at.desc().nulls_last()]
    rows = (await db.execute(
        select(ResearchPaper).where(where).order_by(*order).offset((page - 1) * per_page).limit(per_page)
    )).scalars().all()
    return {"items": [card(p) for p in rows], "total": total, "page": page, "per_page": per_page,
            "topics": [{"slug": k, "name": v[0]} for k, v in TOPICS.items()]}


async def linked_resources(db: AsyncSession, paper: ResearchPaper) -> list[dict[str, Any]]:
    """Catalogue listings that point at this paper: a model/dataset card citing its arXiv id, or its code repo."""
    conds = []
    if paper.arxiv_id:
        conds.append(CatalogueResource.attributes["arxiv_ids"].contains([paper.arxiv_id]))
    repos = [normalize_url(u) for u in paper.code_urls]
    if repos:
        conds.append(CatalogueResource.repo_url.in_(repos))
    if not conds:
        return []
    rows = (await db.execute(
        select(CatalogueResource).where(CatalogueResource.hidden.is_(False), or_(*conds)).limit(30)
    )).scalars().all()
    out = []
    for r in rows:
        via = "cites this paper on its source card" if paper.arxiv_id in ((r.attributes or {}).get("arxiv_ids") or []) \
            else "is the code repository the authors link"
        out.append({"slug": r.slug, "name": r.name, "resource_type": r.resource_type, "evidence": via})
    return out


async def get(db: AsyncSession, slug: str) -> dict[str, Any] | None:
    p = (await db.execute(select(ResearchPaper).where(ResearchPaper.slug == slug))).scalar_one_or_none()
    if p is None:
        return None
    related_q = select(ResearchPaper).where(ResearchPaper.id != p.id)
    if p.topics:
        related_q = related_q.where(ResearchPaper.topics.overlap(cast(p.topics, ARRAY(Text))))
    shared_authors = (await db.execute(
        select(ResearchPaper).where(ResearchPaper.id != p.id,
                                    ResearchPaper.authors.overlap(cast(p.authors or [""], ARRAY(Text))))
        .order_by(ResearchPaper.published_at.desc().nulls_last()).limit(6)
    )).scalars().all()
    later = []
    if p.topics and p.published_at:
        later = (await db.execute(
            related_q.where(ResearchPaper.published_at > p.published_at)
            .order_by(ResearchPaper.published_at.asc()).limit(6)
        )).scalars().all()
    scholar = dict(p.scholar or {})
    refs = list(scholar.get("references") or [])
    ids = [r["arxiv_id"] for r in refs if r.get("arxiv_id")]
    local = {}
    if ids:
        local = dict((await db.execute(select(ResearchPaper.arxiv_id, ResearchPaper.slug)
                                       .where(ResearchPaper.arxiv_id.in_(ids)))).all())
    for r in refs:
        r["slug"] = local.get(r.get("arxiv_id"))
    followups = []
    if p.arxiv_id:
        followups = (await db.execute(
            select(ResearchPaper).where(ResearchPaper.id != p.id,
                                        ResearchPaper.scholar["references"].contains([{"arxiv_id": p.arxiv_id}]))
            .order_by(ResearchPaper.published_at.desc().nulls_last()).limit(10))).scalars().all()
    data = card(p)
    data.update({
        "scholar": {k: v for k, v in scholar.items() if k != "references"} or None,
        "references": refs,
        "cited_by_tracked": [card(x) for x in followups],
        "abstract": p.abstract,
        "authors": p.authors,
        "affiliations": p.affiliations,
        "source_categories": p.source_categories,
        "topic_names": {t: TOPICS[t][0] for t in p.topics if t in TOPICS},
        "paper_type": p.paper_type,
        "doi": p.doi,
        "arxiv_id": p.arxiv_id,
        "pdf_url": p.pdf_url,
        "code_urls": p.code_urls,
        "project_url": p.project_url,
        "citation_source": p.citation_source,
        "source_updated_at": p.source_updated_at.isoformat() if p.source_updated_at else None,
        "last_checked_at": p.last_checked_at.isoformat() if p.last_checked_at else None,
        "source": p.source,
        "resources": await linked_resources(db, p),
        "by_same_authors": [card(x) for x in shared_authors],
        "later_on_same_topics": [card(x) for x in later],
    })
    return data


def is_arxiv_id(value: str) -> bool:
    return bool(_ARXIV_ID.match(value))
