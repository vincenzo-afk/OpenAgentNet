"""The local preview on a host that has no database yet: everything can be looked at, nothing is kept.

It reads the archive made by ``python -m app.local.share export``. Accounts, profiles and publishing need the real
server (``app.main``), so here they answer that they are not open yet instead of losing what somebody made.
"""

from __future__ import annotations

import os
import tempfile
from pathlib import Path

from starlette.responses import JSONResponse

from app.local.share import read

ARCHIVE = Path(__file__).resolve().parents[2] / ".local-data" / "share.json.gz"
OPEN = ("/v1/security/check", "/v1/catalogue/events/click")  # keep nothing about anyone

os.environ["OAN_LOCAL_DATA"] = str(Path(tempfile.gettempdir()) / "oan" / "catalogue.json")

from app.local import api  # noqa: E402 - it looks up where the data is when it is imported


async def _nothing() -> None:
    """Sources are read elsewhere: a host like this stops between requests."""


api.store.keep_fresh = _nothing
api.store.save = lambda: None
data = read(ARCHIVE) if ARCHIVE.exists() else {}
scores = data.pop("arena", None) or {"records": {}, "runs": {}}
api.store.arena.records, api.store.arena.runs, api.store.arena._loaded = scores["records"], scores["runs"], True
api.store.load(data)
api.store.load = lambda: None  # already here when the server starts
del data, scores


class LookOnly:
    def __init__(self, app) -> None:
        self.app = app

    async def __call__(self, scope, receive, send) -> None:
        if scope["type"] == "http" and scope["method"] not in ("GET", "HEAD", "OPTIONS") and scope["path"] not in OPEN:
            await JSONResponse({"detail": "Not open yet: this address shows the catalogue only, until its database is connected."}, 503)(scope, receive, send)
            return
        await self.app(scope, receive, send)


api.app.add_middleware(LookOnly)
app = api.app
