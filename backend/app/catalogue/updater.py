"""Keep the catalogue current: every source on its own schedule, one failure never stopping the rest.

    python -m app.catalogue update                # run each step once
    python -m app.catalogue update --every 60     # stay running; fast steps hourly, the rest twice a day
"""

from __future__ import annotations

import asyncio
import logging
import time
from typing import Any, Awaitable, Callable

log = logging.getLogger(__name__)
Step = tuple[str, bool, Callable[[], Awaitable[Any]]]  # name, runs on every pass, action
SLOW_SECONDS = 12 * 3600


def steps() -> list[Step]:
    from app.catalogue.__main__ import run_derive, run_gather, run_ingest, run_intel, run_refresh

    def src(name: str, limit: int, fast: bool = False) -> Step:
        return (name, fast, lambda: run_ingest(name, limit))

    def intel(name: str, limit: int, fast: bool = False) -> Step:
        return (name, fast, lambda: run_intel(name, limit))

    return [
        intel("announcements", 0, True), intel("prices", 0, True),
        src("free-hub", 2000, True), src("huggingface-trending", 500, True), src("huggingface-datasets-trending", 200, True),
        src("mcp-registry-recent", 600, True), intel("papers", 1000, True),
        intel("hackathons-codabench", 0, True), intel("hackathons-unstop", 0, True),
        intel("hackathons-hackerearth", 0, True), intel("hackathons-hackclub", 0, True),
        ("gather", True, lambda: run_gather(3)),
        src("huggingface", 2000), src("huggingface-datasets", 1000), src("mcp-registry", 3000), src("github", 2400),
        src("github-new", 900), src("npm", 750), src("smithery", 600), src("n8n-templates", 800),
        src("flowise-templates", 60), src("langflow-templates", 60), src("dify-templates", 60),
        src("uci-datasets", 200), src("datagov-datasets", 90),
        intel("releases", 350, True), intel("changelogs", 100), intel("citations", 200), intel("scholar", 50),
        intel("crossref", 100), intel("arena", 0), ("refresh", False, lambda: run_refresh(300, 7, True)),
        ("derive", False, run_derive),
    ]


async def run_once(todo: list[Step]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for name, _, action in todo:
        try:
            out[name] = await action()
        except Exception as exc:  # noqa: BLE001 - a broken source must not stop the others
            log.exception("update step %s failed", name)
            out[name] = {"error": f"{exc.__class__.__name__}: {exc}"[:300]}
    return out


async def run(every_minutes: int | None, plan: list[Step] | None = None) -> dict[str, Any]:
    plan = plan or steps()
    if not every_minutes:
        return await run_once(plan)
    last_full = None
    while True:
        started = time.monotonic()
        full = last_full is None or started - last_full >= SLOW_SECONDS
        result = await run_once([s for s in plan if full or s[1]])
        if full:
            last_full = started
        log.info("update pass finished: %s", result)
        await asyncio.sleep(max(60.0, every_minutes * 60 - (time.monotonic() - started)))
