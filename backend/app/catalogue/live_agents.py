"""Large agent directories, and GitHub's agent projects read past the 1,000 results a search shows.

Open directories count everything that was ever registered: blank entries, token adverts and thousands of
machine-made copies of one sentence. ``worth_listing`` leaves those out, so the numbers here are lower than
the ones such directories give for themselves. All sources are public APIs that answer without a key.
"""

from __future__ import annotations

import re
from collections import Counter
from datetime import UTC, date, datetime, timedelta
from typing import Any

import httpx

from app.catalogue.connectors import GitHubTopics, SourceUnavailable, rate_limit_wait
from app.catalogue.live import Feed, Page, RateLimited, _json, _kept, _rows, map_space
from app.catalogue.live_registries import Rows, _record, _text, _walk, _when

# ------------------------------------------------------- what to leave out --
MIN_WORDS = 40  # characters that a description needs once links and numbers are taken out
MAX_COPIES = 2  # entries on one page that may share the start of their description
_ADVERT = re.compile(r"\bmcap\b|market ?cap|meme ?coin|memecoin|pump\.fun|\|\s*\d+ replies|to the moon|\btest(ing)? agent\b", re.I)


def _gist(name: str, text: str) -> str:
    """The start of a description without the entry's own name, links and numbers: equal for copies of a template."""
    text = re.sub(r"https?://\S+", " ", text)
    if name:
        text = text.replace(name, " ")
    return re.sub(r"[\W\d_]+", " ", text).strip().lower()


def _plain(text: str) -> str:
    return re.sub(r"[_-]+", " ", text)


def worth_listing(entries: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Entries that describe something of their own."""
    gists = [_gist(str(e.get("name") or ""), str(e.get("description") or "")) for e in entries]
    copies = Counter(g[:50] for g in gists)
    return [e for e, g in zip(entries, gists, strict=True)
            if len(g) >= MIN_WORDS and copies[g[:50]] <= MAX_COPIES and str(e.get("name") or "").strip().lower() not in ("", "none", "test")
            and not _ADVERT.search(f"{e.get('name')} {e.get('description')}")]


# ------------------------------------------------------------- directories --
def _virtuals(words: list[str], category: str) -> Feed:
    async def fetch(client: httpx.AsyncClient, _: str, q: str, page: int) -> Rows:
        data, _resp = await _json(client, "Virtuals", "https://acpx.virtuals.io/api/agents", {
            "pagination[pageSize]": 100, "pagination[page]": page + 1, "sort": "successfulJobCount:desc",
            **({"filters[name][$containsi]": q} if q else {})})
        rows = _rows(data, "data")
        return [map_virtuals(x, category) for x in worth_listing(rows)], len(rows) == 100
    return _walk("Virtuals", "acpx.virtuals.io", words, fetch)


def map_virtuals(a: dict[str, Any], category: str) -> dict[str, Any] | None:
    offers = [x for x in a.get("jobs") or a.get("offerings") or [] if isinstance(x, dict)]
    if not a.get("id") or a.get("isHidden") or a.get("isSandbox") or not offers:
        return None  # without a service on offer there is nothing anyone could use
    url = f"https://app.virtuals.io/acp/agent-details/{a['id']}"
    does = [_text(x.get("name"), 60).split(" - ")[0] for x in offers]
    paid = any(isinstance(x.get("price"), (int, float)) and x["price"] > 0 for x in offers)
    return _record("virtuals", str(a["id"]), a.get("name"), category, url, website_url=url, summary=_text(a["description"]),
                   subcategories=["Specialised"], attributes={"deployment": ["cloud"]}, pricing="usage-based" if paid else "unknown",
                   tags=["agent-commerce", *dict.fromkeys(d.lower() for d in does if d)][:10],
                   popularity=int(a.get("successfulJobCount") or 0), released_at=_when(a.get("createdAt")))


async def _agentverse_page(client: httpx.AsyncClient, q: str, page: int) -> list[dict[str, Any]]:
    try:
        resp = await client.post("https://agentverse.ai/v1/search/agents", json={"search_text": q, "limit": 50, "offset": page * 50})
    except httpx.HTTPError as exc:
        raise SourceUnavailable(f"Agentverse: {exc.__class__.__name__}") from exc
    if (wait := rate_limit_wait(resp)) is not None:
        raise RateLimited("Agentverse", wait)
    if resp.status_code >= 400:
        raise SourceUnavailable(f"Agentverse: HTTP {resp.status_code}")
    return _rows(resp.json(), "agents")


def _agentverse(words: list[str], category: str) -> Feed:
    """One search shows 10,000 agents at most, so several subjects are read after the overall list."""
    async def fetch(client: httpx.AsyncClient, word: str, q: str, page: int) -> Rows:
        rows = await _agentverse_page(client, q or word, page)
        return [map_agentverse(x, category) for x in worth_listing(rows)], len(rows) == 50 and page < 199
    return _walk("Agentverse", "agentverse.ai", words, fetch)


def map_agentverse(a: dict[str, Any], category: str) -> dict[str, Any] | None:
    address = str(a.get("address") or "")
    if not address.startswith("agent1") or str(a.get("name")).startswith("hf-info-"):
        return None  # "hf-info-..." are made by machine, one per Hugging Face model
    url = f"https://agentverse.ai/agents/details/{address}/profile"
    return _record("agentverse", address, a.get("name"), category, url, website_url=url, summary=_text(a["description"]),
                   subcategories=["Specialised"], attributes={"deployment": ["cloud"]},
                   tags=["fetch-ai", *(str(t).lower()[:40] for t in a.get("system_wide_tags") or [])][:12],
                   popularity=int(a.get("total_interactions") or 0), released_at=_when(a.get("created_at")))


# Only networks whose page address has been checked.
CHAINS = {1: "ethereum", 10: "optimism", 56: "bsc", 8453: "base", 137: "polygon", 42220: "celo",
          43114: "avalanche", 100: "gnosis", 143: "monad"}


def _onchain(words: list[str], category: str) -> Feed:
    """The best-rated part of the ERC-8004 registry. Its API shows 100 pages; far below that scores mean nothing."""
    async def fetch(client: httpx.AsyncClient, _: str, q: str, page: int) -> Rows:
        data, _resp = await _json(client, "8004scan", "https://8004scan.io/api/v1/public/agents", {
            "limit": 100, "page": page + 1, "sortBy": "total_score", "sortOrder": "desc", **({"search": q} if q else {})})
        rows = _rows(data, "data")
        return [map_onchain(x, category) for x in worth_listing(rows)], len(rows) == 100 and page < 99
    return _walk("8004scan", "8004scan.io", words, fetch)


def map_onchain(a: dict[str, Any], category: str) -> dict[str, Any] | None:
    chain = CHAINS.get(a.get("chain_id") or 0)
    if not chain or a.get("is_testnet") or not a.get("token_id"):
        return None
    url = f"https://8004scan.io/agents/{chain}/{a['token_id']}"
    speaks = [str(p) for p in a.get("supported_protocols") or []]
    return _record("8004scan", f"{chain}/{a['token_id']}", a.get("name"), category, url, website_url=url,
                   summary=_text(a["description"]), publisher=a.get("owner_username") or a.get("owner_ens"),
                   subcategories=["Specialised"], attributes={"deployment": ["cloud"], **({"mcp_support": True} if "MCP" in speaks else {})},
                   tags=["erc-8004", chain, *(p.lower() for p in speaks)][:12],
                   popularity=int(a.get("total_feedbacks") or 0), released_at=_when(a.get("created_at")))


# ------------------------------------------------------ Hugging Face Spaces --
# Every student of the agents course publishes a copy of these.
COURSE_COPIES = re.compile(r"first agent template|final assignment|agents? course|unit ?\d", re.I)


def _spaces(terms: list[str], category: str) -> Feed:
    """Apps that somebody liked, most liked first."""
    async def read(client: httpx.AsyncClient, q: str, token: Any) -> Page:
        k, cursor = token if isinstance(token, list) and len(token) == 2 else (0, None)
        kind, _, term = terms[int(k)].partition(":")
        params: dict[str, Any] = {"sort": "likes", "direction": "-1", "limit": 100, "full": "true", kind: term}
        if q:
            params["search"] = q
        if cursor:
            params["cursor"] = str(cursor)
        data, resp = await _json(client, "Hugging Face", "https://huggingface.co/api/spaces", params)
        rows = _rows(data)
        liked = [x for x in rows if int(x.get("likes") or 0) > 0]
        good = [x for x in liked if not COURSE_COPIES.search(_plain(f"{x.get('id')} {(x.get('cardData') or {}).get('title')}"))
                and (kind == "filter" or term in f"{str(x.get('id')).split('/')[-1]} {x.get('cardData') or ''}".lower())]
        after = resp.links.get("next", {}).get("url")
        cursor = httpx.URL(after).params.get("cursor") if after and len(liked) == len(rows) else None
        following = [k, cursor] if cursor else [int(k) + 1, None] if int(k) + 1 < len(terms) else None
        return _kept([map_space(x, category) for x in good]), following
    return Feed("Hugging Face", "huggingface.co", read)


# ------------------------------------------------------------------ GitHub --
AGENT_TOPICS = ["ai-agents", "ai-agent", "agentic-ai", "autonomous-agents", "llm-agent", "multi-agent", "chatbot topic:llm"]
NOT_AN_AGENT = re.compile(r"^awesome|awesome[- ]list|curated list|\b(course|tutorials?|roadmap|interview|cheat ?sheet|bootcamp|homework|"
                          r"reading list|paper list|lecture)\b", re.I)
FIRST_DAY = date(2008, 1, 1)


def _github_deep(topics: list[str], category: str) -> Feed:
    """All starred repositories of a topic, most starred first.

    A search shows 1,000 results. The next one goes on below the last star count, and where a single star count
    has more than 1,000 repositories, that count is read by creation date, halving the period until it fits.
    """
    async def read(client: httpx.AsyncClient, q: str, token: Any) -> Page:
        at = token if isinstance(token, dict) else {"t": 0, "max": None, "page": 1}
        t, top, page, days = int(at["t"]), at.get("max"), int(at["page"]), at.get("days")
        next_topic = {"t": t + 1, "max": None, "page": 1} if t + 1 < len(topics) else None
        stars = "stars:>=1" if top is None else f"stars:{top}" if days else f"stars:1..{top}"
        period = f" created:{days[-1][0]}..{days[-1][1]}" if days else ""
        data, _ = await _json(client, "GitHub", GitHubTopics.API, {
            "q": f"{q} topic:{topics[t]} archived:false {stars}{period}".strip(), "sort": "stars", "order": "desc",
            "per_page": 100, "page": page})
        rows = _rows(data, "items")
        out = _kept([GitHubTopics.map(x, topics[t], (category, "Community")) for x in rows
                     if x.get("description") and not NOT_AN_AGENT.search(_plain(f"{x.get('name')} {x['description']}"))])
        below = {"t": t, "max": top - 1, "page": 1} if top and top > 1 else next_topic
        if days:
            low, high = (date.fromisoformat(d) for d in days[-1])
            if page == 1 and int(data.get("total_count") or 0) > 1000 and low < high:
                middle = low + (high - low) // 2
                halves = [[str(low), str(middle)], [str(middle + timedelta(days=1)), str(high)]]
                return out, {**at, "days": [*days[:-1], *halves]}
            if len(rows) == 100 and page < 10:
                return out, {**at, "page": page + 1}
            return out, {**at, "days": days[:-1], "page": 1} if len(days) > 1 else below
        if len(rows) < 100:
            return out, next_topic
        if page < 10:
            return out, {**at, "page": page + 1}
        last = int(rows[-1].get("stargazers_count") or 0)
        if top is None or last < top:
            return out, {"t": t, "max": last, "page": 1}
        today = datetime.now(UTC).date()
        return out, {"t": t, "max": top, "page": 1, "days": [[str(FIRST_DAY), str(today)]]}
    return Feed("GitHub", "api.github.com", read)


MAKERS = {"virtuals": _virtuals, "averse": _agentverse, "onchain": _onchain, "liked": _spaces, "ghdeep": _github_deep}
SUBJECTS = ["", "assistant", "trading", "travel", "research", "health", "finance", "education", "shopping", "news", "weather",
            "legal", "marketing", "coding", "data", "email", "calendar", "music", "food", "real estate", "sports", "jobs"]
# What scrolling the agents list and searching in it use as well.
LOOKUPS: dict[str, list[str]] = {"virtuals": [""], "averse": SUBJECTS, "onchain": [""]}
# Read by the background sweep only.
DEEP: dict[str, list[str]] = {"liked": ["filter:agent", "filter:agents", "filter:smolagents", "search:agent", "search:assistant",
                                        "search:chatbot"], "ghdeep": AGENT_TOPICS}
