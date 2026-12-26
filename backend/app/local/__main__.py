"""Run the website's API on live data without a database: ``python -m app.local [--port 8000]``."""

from __future__ import annotations

import argparse
import logging

import uvicorn

from app.catalogue import archive


def main() -> None:
    p = argparse.ArgumentParser(prog="python -m app.local", description=__doc__)
    p.add_argument("--port", type=int, default=8000)
    args = p.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    archive.serve()  # look for newer listings while running
    uvicorn.run("app.local.api:app", host="localhost", port=args.port, log_level="warning")


if __name__ == "__main__":
    main()
