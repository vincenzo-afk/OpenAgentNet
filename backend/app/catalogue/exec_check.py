"""Execution testing in throwaway Docker containers.

The package's code does run here, so it never runs on the host:

1. An install container (network on, so the registry is reachable) installs the
   package into a fresh Docker volume. npm install scripts stay off.
2. A test container with **no network**, the volume mounted read-only, all Linux
   capabilities dropped, no-new-privileges, and memory/CPU/process limits imports
   the package's top-level module(s).

Both containers and the volume are removed afterwards. A pass is recorded as the
``execution_tested`` check ("imports without error in an isolated container"),
which is not a claim that the package works for any purpose. Without Docker the
command refuses to run instead of falling back to the host.
"""

from __future__ import annotations

import asyncio
import secrets
import shutil
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.catalogue.enrich import mark
from app.catalogue.install_check import NAME_RE, _last_error, _run
from app.models.catalogue import CatalogueResource as R

PY_IMAGE = "python:3.12-slim"
NODE_IMAGE = "node:22-slim"
LIMITS = ["--memory", "1g", "--cpus", "1", "--pids-limit", "256", "--cap-drop", "ALL",
          "--security-opt", "no-new-privileges"]

# Runs inside the no-network container: import every top-level module the distribution declares.
PY_IMPORT = r"""
import importlib, importlib.metadata as md, sys, re
sys.path.insert(0, "/pkgs")
want = re.sub(r"[-_.]+", "-", sys.argv[1]).lower()
dist = next(d for d in md.distributions(path=["/pkgs"]) if re.sub(r"[-_.]+", "-", d.metadata["Name"]).lower() == want)
tops = (dist.read_text("top_level.txt") or "").split()
if not tops:
    tops = sorted({f.parts[0].removesuffix(".py") for f in dist.files or []
                   if f.parts and not f.parts[0].endswith((".dist-info", ".data")) and f.parts[0] not in ("bin", "..")
                   and (f.suffix == ".py" or len(f.parts) > 1)})
tops = [t for t in tops if t.isidentifier() and not t.startswith("_")][:3]
assert tops, "no importable top-level module found"
for t in tops:
    importlib.import_module(t)
print("imported", ",".join(tops))
"""


def docker() -> str:
    path = shutil.which("docker")
    if not path:
        raise RuntimeError("Docker is not installed here; execution tests only run inside containers")
    return path


def install_cmd(dk: str, registry: str, name: str, volume: str) -> list[str]:
    if registry == "pypi":
        return [dk, "run", "--rm", *LIMITS, "-v", f"{volume}:/pkgs", PY_IMAGE,
                "pip", "install", "--no-cache-dir", "--disable-pip-version-check", "--target", "/pkgs", name]
    return [dk, "run", "--rm", *LIMITS, "-v", f"{volume}:/pkgs", "-w", "/pkgs", NODE_IMAGE,
            "npm", "install", "--ignore-scripts", "--no-audit", "--no-fund", "--loglevel=error", name]


def test_cmd(dk: str, registry: str, name: str, volume: str) -> list[str]:
    base = [dk, "run", "--rm", "--network", "none", "--read-only", "--tmpfs", "/tmp", *LIMITS,  # nosec B108
            "-v", f"{volume}:/pkgs:ro"]
    if registry == "pypi":
        return [*base, PY_IMAGE, "python", "-c", PY_IMPORT, name]
    return [*base, "-w", "/pkgs", NODE_IMAGE, "node", "--input-type=module", "-e",
            f"await import({name!r}); console.log('imported {name}')"]


async def test_package(registry: str, name: str) -> tuple[bool, str]:
    if registry not in NAME_RE or not NAME_RE[registry].match(name):
        return False, f"{name!r} is not a valid {registry} name"
    dk = docker()
    volume = "iap-exec-" + secrets.token_hex(6)
    await _run([dk, "volume", "create", volume])
    try:
        code, _, err = await _run(install_cmd(dk, registry, name, volume))
        if code != 0:
            return False, f"install failed in an isolated container: {_last_error(err)}"
        code, out, err = await _run(test_cmd(dk, registry, name, volume))
        if code != 0:
            return False, f"import failed in an isolated container with no network: {_last_error(err)}"
        what = (out.strip().splitlines() or ["imported"])[-1][:200]
        image = PY_IMAGE if registry == "pypi" else NODE_IMAGE
        return True, f"{what} in a {image} container with no network, read-only files and no capabilities"
    finally:
        await _run([dk, "volume", "rm", "-f", volume])


async def check(db: AsyncSession, *, limit: int = 10, older_than: timedelta = timedelta(days=30)) -> dict[str, Any]:
    docker()  # refuse early when Docker is missing
    cutoff = (datetime.now(UTC) - older_than).isoformat()
    rows = (await db.execute(
        select(R).where(R.hidden.is_(False), or_(R.package.has_key("pypi"), R.package.has_key("npm")))
        .order_by(R.popularity.desc().nullslast()).limit(limit * 5))).scalars().all()
    done = passed = 0
    for r in rows:
        if done >= limit:
            break
        last = ((r.verification or {}).get("execution_tested") or {}).get("checked_at") or ""
        if last and last > cutoff:
            continue
        registry = "pypi" if "pypi" in (r.package or {}) else "npm"
        ok, note = await test_package(registry, str(r.package[registry]))
        mark(r, "execution_tested", ok, note)
        done += 1
        passed += ok
        await db.commit()
    return {"tested": done, "passed": passed}


