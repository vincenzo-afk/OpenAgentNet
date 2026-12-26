"""Official announcements from publishers' own blog and news feeds (RSS 2.0 / Atom).

Only the title, link and date are stored; the post itself stays on the
publisher's site. The feed list is fixed and was checked by hand to be each
publisher's own feed. Feeds that declare a DTD with entities are refused.
"""

from __future__ import annotations

import asyncio
import re
import xml.etree.ElementTree as ET
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from typing import Any

import httpx
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.catalogue.connectors import USER_AGENT
from app.models.intel import Announcement as A

# publisher name as used in the catalogue -> its own feed
FEEDS: dict[str, str] = {
    "OpenAI": "https://openai.com/news/rss.xml",
    "Google": "https://blog.google/technology/ai/rss/",
    "Google DeepMind": "https://deepmind.google/blog/rss.xml",
    "Hugging Face": "https://huggingface.co/blog/feed.xml",
    "Mistral AI": "https://mistral.ai/rss.xml",
    "NVIDIA": "https://blogs.nvidia.com/feed/",
    "AWS": "https://aws.amazon.com/blogs/machine-learning/feed/",
    "GitHub": "https://github.blog/feed/",
    "Ollama": "https://ollama.com/blog/rss.xml",
    "Qwen": "https://qwenlm.github.io/blog/index.xml",
    "Google Research": "https://research.google/blog/rss/",
    "Microsoft Research": "https://www.microsoft.com/en-us/research/feed/",
    "Apple ML Research": "https://machinelearning.apple.com/rss.xml",
    "Ai2": "https://allenai.org/rss.xml",
    "EleutherAI": "https://blog.eleuther.ai/index.xml",
    "BAIR": "https://bair.berkeley.edu/blog/feed.xml",
    "PyTorch": "https://pytorch.org/feed/",
    "TensorFlow": "https://blog.tensorflow.org/feeds/posts/default",
    "NVIDIA Developer": "https://developer.nvidia.com/blog/feed/",
    "Model Context Protocol": "https://blog.modelcontextprotocol.io/index.xml",
    "Together AI": "https://www.together.ai/blog/rss.xml",
    "Replicate": "https://replicate.com/blog/rss",
    "ElevenLabs": "https://elevenlabs.io/blog/rss.xml",
    "Qdrant": "https://qdrant.tech/blog/index.xml",
    "Weaviate": "https://weaviate.io/blog/rss.xml",
    "Cloudflare": "https://blog.cloudflare.com/tag/ai/rss/",
    "Google Cloud": "https://cloudblog.withgoogle.com/products/ai-machine-learning/rss/",
    "Meta Engineering": "https://engineering.fb.com/category/ai-research/feed/",
    "n8n": "https://blog.n8n.io/rss/",
    "JetBrains AI": "https://blog.jetbrains.com/ai/feed/",
    "Weights & Biases": "https://wandb.ai/fully-connected/rss.xml",
    "CMU Machine Learning": "https://blog.ml.cmu.edu/feed/",
    "LangChain": "https://www.langchain.com/blog/rss.xml",
    "Microsoft Foundry": "https://devblogs.microsoft.com/foundry/feed/",
    "Microsoft Agent Framework": "https://devblogs.microsoft.com/semantic-kernel/feed/",
    "AWS News": "https://aws.amazon.com/blogs/aws/category/artificial-intelligence/feed/",
    "Red Hat AI": "https://www.redhat.com/en/rss/blog/channel/artificial-intelligence",
    "ComfyUI": "https://blog.comfy.org/feed",
    "Pinecone": "https://www.pinecone.io/blog/rss.xml",
    "Roboflow": "https://blog.roboflow.com/rss/",
}
# Independent reporting on AI: headline and link only, always labelled as press rather than as an announcement.
PRESS: dict[str, str] = {
    "TechCrunch": "https://techcrunch.com/category/artificial-intelligence/feed/",
    "The Verge": "https://www.theverge.com/rss/ai-artificial-intelligence/index.xml",
    "Ars Technica": "https://arstechnica.com/ai/feed/",
    "Wired": "https://www.wired.com/feed/tag/ai/latest/rss",
    "MIT Technology Review": "https://www.technologyreview.com/topic/artificial-intelligence/feed",
    "MIT News": "https://news.mit.edu/rss/topic/artificial-intelligence2",
    "The Decoder": "https://the-decoder.com/feed/",
    "The Guardian": "https://www.theguardian.com/technology/artificialintelligenceai/rss",
    "The Register": "https://www.theregister.com/software/ai_ml/headlines.atom",
    "IEEE Spectrum": "https://spectrum.ieee.org/feeds/topic/artificial-intelligence.rss",
    "Simon Willison": "https://simonwillison.net/tags/ai.atom",
    "ZDNET": "https://www.zdnet.com/topic/artificial-intelligence/rss.xml",
    "MarkTechPost": "https://www.marktechpost.com/feed/",
    "The New Stack": "https://thenewstack.io/category/ai/feed/",
    "SiliconANGLE": "https://siliconangle.com/category/ai/feed/",
    "Import AI": "https://importai.substack.com/feed",
    "Latent Space": "https://www.latent.space/feed",
    "Last Week in AI": "https://lastweekin.ai/feed",
    "Ahead of AI": "https://magazine.sebastianraschka.com/feed",
    "Interconnects": "https://www.interconnects.ai/feed",
    "Lilian Weng": "https://lilianweng.github.io/index.xml",
    "Alignment Forum": "https://www.alignmentforum.org/feed.xml",
}
ALL_FEEDS = {**FEEDS, **PRESS}
ATOM = "{http://www.w3.org/2005/Atom}"


def _date(text: str | None) -> datetime | None:
    if not text:
        return None
    text = text.strip()
    try:
        d = parsedate_to_datetime(text)
    except (TypeError, ValueError):
        try:
            d = datetime.fromisoformat(text.replace("Z", "+00:00"))
        except ValueError:
            return None
    return d if d.tzinfo else d.replace(tzinfo=UTC)


def parse_feed(xml_text: str, limit: int = 30) -> list[dict[str, Any]]:
    if re.search(r"<!DOCTYPE[^>]*\[", xml_text[:2000], re.I) or "<!ENTITY" in xml_text[:5000]:
        raise ValueError("feed declares entities; refused")
    root = ET.fromstring(xml_text)  # nosec B314
    out: list[dict[str, Any]] = []
    for item in root.iter("item"):  # RSS 2.0
        title, link = (item.findtext("title") or "").strip(), (item.findtext("link") or "").strip()
        if title and link.startswith("https://"):
            out.append({"title": title[:400], "url": link[:1000], "published_at": _date(item.findtext("pubDate"))})
    for entry in root.iter(f"{ATOM}entry"):  # Atom
        title = (entry.findtext(f"{ATOM}title") or "").strip()
        link = ""
        for ln in entry.findall(f"{ATOM}link"):
            if ln.get("rel", "alternate") == "alternate" and (ln.get("href") or "").startswith("https://"):
                link = ln.get("href")
                break
        if title and link:
            out.append({"title": title[:400], "url": link[:1000],
                        "published_at": _date(entry.findtext(f"{ATOM}published") or entry.findtext(f"{ATOM}updated"))})
    out.sort(key=lambda x: x["published_at"] or datetime.min.replace(tzinfo=UTC), reverse=True)
    return out[:limit]


async def refresh(db: AsyncSession, client: httpx.AsyncClient | None = None, delay: float = 0.5) -> dict[str, Any]:
    client = client or httpx.AsyncClient(timeout=30, follow_redirects=True, headers={"User-Agent": USER_AGENT})
    new, errors = 0, []
    for publisher, url in ALL_FEEDS.items():
        try:
            resp = await client.get(url)
            resp.raise_for_status()
            entries = parse_feed(resp.text)
        except (httpx.HTTPError, ET.ParseError, ValueError) as exc:
            errors.append(f"{publisher}: {exc.__class__.__name__}")
            continue
        for e in entries:
            stmt = insert(A).values(publisher=publisher, feed_url=url, **e).on_conflict_do_nothing(index_elements=["url"])
            new += (await db.execute(stmt)).rowcount or 0
        await asyncio.sleep(delay)
    await db.commit()
    return {"feeds": len(ALL_FEEDS), "new": new, "errors": errors}


def row(a: A) -> dict[str, Any]:
    return {"publisher": a.publisher, "title": a.title, "url": a.url, "feed_url": a.feed_url,
            "kind": "press" if a.publisher in PRESS else "official",
            "published_at": a.published_at.isoformat() if a.published_at else None,
            "discovered_at": a.discovered_at.isoformat()}


async def recent(db: AsyncSession, *, publisher: str | None = None, kind: str | None = None, q: str = "",
                 page: int = 1, per_page: int = 40) -> dict[str, Any]:
    conds = []
    if publisher:
        conds.append(func.lower(A.publisher) == publisher.lower())
    if kind:
        conds.append(A.publisher.in_(list(PRESS)) if kind == "press" else A.publisher.not_in(list(PRESS)))
    if q:
        conds.append(A.title.ilike(f"%{q}%"))
    when = func.coalesce(A.published_at, A.discovered_at)
    total = (await db.execute(select(func.count()).select_from(A).where(*conds))).scalar_one()
    rows = (await db.execute(select(A).where(*conds).order_by(when.desc())
                             .offset((page - 1) * per_page).limit(per_page))).scalars().all()
    return {"items": [row(a) for a in rows], "total": int(total), "page": page, "per_page": per_page,
            "publishers": sorted(PRESS if kind == "press" else FEEDS if kind == "official" else ALL_FEEDS)}


async def since(db: AsyncSession, publishers: list[str], when: datetime, limit: int = 20) -> list[dict[str, Any]]:
    if not publishers:
        return []
    rows = (await db.execute(select(A).where(func.lower(A.publisher).in_([p.lower() for p in publishers]),
                                             A.discovered_at >= when)
                             .order_by(A.published_at.desc().nullslast()).limit(limit))).scalars().all()
    return [row(a) for a in rows]
