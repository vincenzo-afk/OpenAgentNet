"""Look for new listings and add them to the fresh file (runs every half hour in .github/workflows/fresh.yml).

    python scripts/gather_fresh.py state/ --minutes 12

``state/`` holds what the last run left: fresh.jsonl.gz (the entries, each with the time it was found) and places.json (where every
source goes on). known.bin.gz comes from the weekly build and says what is listed already. Writes fresh.db.gz for the sites.
"""

from __future__ import annotations

import argparse
import asyncio
import gzip
import json
import sys
import time
from array import array
from bisect import bisect_left
from collections import Counter
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.catalogue import archive, ecosystem, live, service, shelving  # noqa: E402
from app.catalogue.connectors import USER_AGENT  # noqa: E402

KEEP_DAYS = 45  # an entry the weekly archive has taken over stays this long, for sites that still have an older archive


class Known:
    def __init__(self, file: Path) -> None:
        self.old = array("Q")
        if file.exists():
            self.old.frombytes(gzip.decompress(file.read_bytes()))
        self.new: set[int] = set()

    def add(self, row: dict[str, Any]) -> bool:
        """True when nothing we have is the same thing."""
        codes = {ecosystem_code(m) for m in ecosystem.marks(row)}
        for c in codes:
            i = bisect_left(self.old, c)
            if c in self.new or (i < len(self.old) and self.old[i] == c):
                return False
        self.new |= codes
        return True


def ecosystem_code(mark: str) -> int:
    return archive.key_of("mark", mark)


def slim(record: dict[str, Any]) -> dict[str, Any] | None:
    """A record of a live source, as short as the archive keeps it."""
    try:
        r = service.prepare(record)
    except (ValueError, TypeError):
        return None
    site = r.get("website_url") or r.get("docs_url") or r.get("source_url") or r.get("repo_url")
    if ecosystem.generated(str(r.get("publisher") or ""), int(r.get("popularity") or 0)):
        return None
    if not site or r["resource_type"] not in archive.KINDS or len(str(r.get("summary") or "")) < 15:
        return None
    return {"kind": r["resource_type"], "name": r["name"], "publisher": r.get("publisher"), "summary": archive.tidy(r["summary"], 220), "site": site, "repo": r.get("repo_url"),
            "source": r["source"], "id": r["source_id"], "count": int(r.get("popularity") or 0), "license": r.get("license"), "pricing": r.get("pricing")}


async def newest_projects(client: httpx.AsyncClient, places: dict[str, str], save: Any, until: float, start: str) -> int:
    """New repositories of every word, since the last time it was asked. The one that waited longest goes first."""
    jobs = [("repositories", category, word) for category, word in (*ecosystem.places(), *shelving.topics())]
    at = lambda job: json.loads(places.get(f"new:{job[0]}:{job[2]}") or f'[0, "{start}"]')  # noqa: E731
    todo, found = iter(sorted(jobs, key=lambda job: at(job)[0])), 0
    # Three at a time and at most 1,500 a run keep far away from the 5,000 an hour that are allowed.
    left = [1500]
    lately = _earlier(datetime.now(UTC).isoformat()[:19])  # their index is about half a day behind, so never ask for less than two days

    async def work() -> None:
        nonlocal found
        for kind, category, word in todo:
            since, top = min(at((kind, category, word))[1], lately), ""
            for page in range(1, 11):
                if time.monotonic() > until or left[0] <= 0:
                    return
                left[0] -= 1
                try:
                    answer = await client.get(ecosystem.address(kind, word, page, newest=True))
                    if answer.status_code == 429:
                        left[0] = 0
                        return
                    data = answer.json() if answer.status_code == 200 else {}
                except (httpx.HTTPError, ValueError):
                    break
                rows, n = ecosystem.read(kind, category, data)
                times = [str(x.get("created_at") or "")[:19] for x in data.get(kind) or [] if isinstance(x, dict)]
                top = max([top, *times])
                found += save([r for r in rows if r["made"] > since])
                if n < ecosystem.PER_PAGE or min(times) <= since:
                    break
            places[f"new:{kind}:{word}"] = json.dumps([time.time(), min(_earlier(top), lately) if top else since])

    await asyncio.gather(*(work() for _ in range(3)))
    return found


def _earlier(stamp: str) -> str:
    return (datetime.fromisoformat(stamp) - timedelta(days=2)).isoformat(timespec="seconds")


async def every_source(client: httpx.AsyncClient, places: dict[str, str], save: Any, until: float) -> int:
    """What scrolling would find: every category goes on with its sources where the last run stopped, the smaller ones three times."""
    async def keep(records: list[dict[str, Any]]) -> int:
        return save([r for x in records if (r := slim(x))])

    found = 0
    try:
        async with asyncio.timeout(max(1, until - time.monotonic())):
            while True:
                before = found
                for category in sorted(live.BY_SLUG, key=lambda c: places.get(f"at:{c}", "")):
                    for _ in range(3 if category in ecosystem.ORDER else 1):
                        try:
                            batch = await live.gather(category, "", places.get(category, ""), client)
                        except ValueError:  # the sources changed since the place was saved
                            places.pop(category, None)
                            continue
                        found += await keep(batch["records"])
                        places[category] = batch["cursor"] or ""
                        if not batch["cursor"] or not batch["records"]:
                            break
                        await asyncio.sleep(1)
                    places[f"at:{category}"] = datetime.now(UTC).isoformat()
                if found == before:
                    break
    except TimeoutError:
        pass
    return found


def as_row(r: dict[str, Any]) -> tuple:
    if r["source"] == ecosystem.SOURCE:
        return r["kind"], ecosystem.SOURCE, r["count"], r["name"], r["id"], r["publisher"], r["summary"], (r["site"], r["repo"], r["license"])
    return (r["kind"], archive.OWN, r["count"], r["name"], f"{r['source']}|{r['id']}", r["publisher"], r["summary"],
            (r["site"], r["repo"], r["source"], r["id"], r["license"], r["pricing"]))


def main(state: Path, minutes: float) -> None:
    begun, now = time.monotonic(), datetime.now(UTC).isoformat(timespec="seconds")
    known, places_file, file = Known(state / "known.bin.gz"), state / "places.json", state / "fresh.jsonl.gz"
    places: dict[str, str] = json.loads(places_file.read_text("utf-8")) if places_file.exists() else {}
    built = json.loads((state / "built.json").read_text("utf-8")) if (state / "built.json").exists() else {}
    rows = [json.loads(line) for line in gzip.open(file, "rt", encoding="utf-8")] if file.exists() else []
    old = (datetime.now(UTC) - timedelta(days=KEEP_DAYS)).isoformat(timespec="seconds")
    rows = [r for r in rows if r["at"] > min(old, built.get("folded") or "")]
    for r in rows:
        known.new |= {ecosystem_code(m) for m in ecosystem.marks(r)}
    new: list[dict[str, Any]] = []

    def save(found: list[dict[str, Any]]) -> int:
        good = [r for r in found if known.add(r)]
        new.extend({**{k: v for k, v in r.items() if k not in ("made", "rank")}, "at": now} for r in good)
        return len(good)

    async def run() -> list[int]:
        async with httpx.AsyncClient(timeout=30, headers={"User-Agent": USER_AGENT}, follow_redirects=True) as client:
            until = begun + minutes * 60
            return await asyncio.gather(newest_projects(client, places, save, until, (built.get("built") or now)[:19]), every_source(client, places, save, until))

    found = asyncio.run(run())
    new.sort(key=lambda r: -r["count"])
    rows = sorted(new + rows, key=lambda r: r["at"], reverse=True)  # stable: the best of a run stay in front
    with gzip.open(file, "wt", encoding="utf-8") as out:
        out.writelines(json.dumps(r, ensure_ascii=False) + "\n" for r in rows)
    places_file.write_text(json.dumps(places), "utf-8")
    rows.sort(key=lambda r: r["kind"])
    archive.write(state / "fresh.db", map(as_row, rows), {"built": datetime.now(UTC).isoformat(timespec="seconds")}, times=[r["at"] for r in rows])
    (state / "fresh.db.gz").write_bytes(gzip.compress((state / "fresh.db").read_bytes(), 9))
    print(json.dumps({"new": len(new), "projects": found[0], "sources": found[1], "in all": len(rows), "by kind": Counter(r["kind"] for r in new).most_common(),
                      "KB": (state / "fresh.db.gz").stat().st_size // 1000, "seconds": round(time.monotonic() - begun)}))


if __name__ == "__main__":
    ask = argparse.ArgumentParser()
    ask.add_argument("state", type=Path)
    ask.add_argument("--minutes", type=float, default=12)
    given = ask.parse_args()
    main(given.state, given.minutes)
