"""Installation testing without running any package code.

For each listing with a PyPI or npm package we ask the real installer to resolve
the package and its dependencies into an empty, throwaway location:

* pip: ``pip install --dry-run --only-binary=:all: --ignore-installed --report``.
  Wheels only, so no ``setup.py`` or build backend ever runs; nothing is installed.
* npm: ``npm install --package-lock-only --ignore-scripts`` in an empty temporary
  folder. Only a lockfile is written; no lifecycle scripts run and nothing is unpacked.

The result is recorded as the ``install_tested`` check with what was tested, the
platform and the date. A pass means "resolves and downloads metadata on this
platform", which the note says; it is not an execution test.
"""

from __future__ import annotations

import asyncio
import json
import os
import platform
import re
import shutil
import sys
import tempfile
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.catalogue.enrich import mark
from app.models.catalogue import CatalogueResource as R

NAME_RE = {"pypi": re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,200}$"),
           "npm": re.compile(r"^(@[a-z0-9][a-z0-9._~-]*/)?[a-z0-9][a-z0-9._~-]{0,213}$")}
TIMEOUT = 180


def _platform() -> str:
    return f"{platform.system()} {platform.machine()}"


async def _run(cmd: list[str], cwd: str | None = None) -> tuple[int, str, str]:
    env = {**os.environ, "PYTHONIOENCODING": "utf-8", "PYTHONUTF8": "1"}
    proc = await asyncio.create_subprocess_exec(*cmd, cwd=cwd, env=env, stdout=asyncio.subprocess.PIPE,
                                                stderr=asyncio.subprocess.PIPE)
    try:
        out, err = await asyncio.wait_for(proc.communicate(), TIMEOUT)
    except TimeoutError:
        proc.kill()
        await proc.wait()
        return 124, "", "timed out"
    return proc.returncode or 0, out.decode(errors="replace"), err.decode(errors="replace")


def _last_error(stderr: str) -> str:
    lines = [ln.strip() for ln in stderr.splitlines() if ln.strip()]
    errs = [ln for ln in lines if "error" in ln.lower()]
    return ((errs or lines or ["unknown error"])[-1])[:300]


async def test_pypi(name: str) -> tuple[bool, str]:
    if not NAME_RE["pypi"].match(name):
        return False, f"{name!r} is not a valid PyPI name"
    py = f"{sys.version_info.major}.{sys.version_info.minor}"
    code, out, err = await _run([sys.executable, "-m", "pip", "install", "--dry-run", "--quiet",
                                 "--only-binary=:all:", "--ignore-installed", "--no-input",
                                 "--disable-pip-version-check", "--report", "-", name])
    if code != 0:
        return False, f"pip could not resolve {name} from wheels on Python {py}, {_platform()}: {_last_error(err)}"
    try:
        report = json.loads(out)
        n = len(report.get("install") or [])
    except ValueError:
        n = 0
    return True, (f"pip resolved {name} and its dependencies ({n} packages) from wheels on Python {py}, "
                  f"{_platform()}; dry run, no package code was run")


async def test_npm(name: str) -> tuple[bool, str]:
    if not NAME_RE["npm"].match(name):
        return False, f"{name!r} is not a valid npm name"
    npm = shutil.which("npm")
    if not npm:
        raise RuntimeError("npm is not installed on this server")
    with tempfile.TemporaryDirectory(prefix="iap-npm-") as tmp:
        with open(f"{tmp}/package.json", "w", encoding="utf-8") as fh:
            fh.write('{"name":"iap-install-check","version":"0.0.0","private":true}')
        code, _, err = await _run([npm, "install", "--package-lock-only", "--ignore-scripts", "--no-audit",
                                   "--no-fund", "--loglevel=error", name], cwd=tmp)
        if code != 0:
            return False, f"npm could not resolve {name} on {_platform()}: {_last_error(err)}"
        try:
            with open(f"{tmp}/package-lock.json", encoding="utf-8") as fh:
                n = max(0, len(json.load(fh).get("packages") or {}) - 1)
        except (OSError, ValueError):
            n = 0
    return True, (f"npm resolved {name} and its dependencies ({n} packages) on {_platform()}; "
                  "lockfile only, install scripts were not run")


async def check(db: AsyncSession, *, limit: int = 20, older_than: timedelta = timedelta(days=30)) -> dict[str, Any]:
    cutoff = (datetime.now(UTC) - older_than).isoformat()
    rows = (await db.execute(
        select(R).where(R.hidden.is_(False), or_(R.package.has_key("pypi"), R.package.has_key("npm")))
        .order_by(R.popularity.desc().nullslast()).limit(limit * 5))).scalars().all()
    done = passed = 0
    for r in rows:
        if done >= limit:
            break
        last = ((r.verification or {}).get("install_tested") or {}).get("checked_at") or ""
        if last and last > cutoff:
            continue
        registry = "pypi" if "pypi" in (r.package or {}) else "npm"
        ok, note = await (test_pypi if registry == "pypi" else test_npm)(str(r.package[registry]))
        mark(r, "install_tested", ok, note)
        done += 1
        passed += ok
        await db.commit()
    return {"tested": done, "passed": passed}
