"""Run a command an agent wants to run, where it can do little harm: in a container without network, rights or your files.

It uses Docker or Podman on this computer. A container shares the computer's kernel, so for code from people you do not
trust at all a virtual machine is stronger.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import uuid
from pathlib import Path

IMAGE = "python:3.12-slim"


class NoContainers(ValueError):
    pass


def command(engine: str, argv: list[str], *, name: str, image: str = IMAGE, folder: Path | None = None, write: bool = False,
            network: bool = False, memory: str = "512m", cpus: float = 1.0) -> list[str]:
    if not argv:
        raise ValueError("say what to run, after --")
    if image.startswith("-"):
        raise ValueError("that is not the name of an image")
    out = [engine, "run", "--rm", "--name", name, "--read-only", "--cap-drop", "ALL", "--security-opt", "no-new-privileges", "--user", "65534:65534",
           "--pids-limit", "128", "--memory", memory, "--memory-swap", memory, "--cpus", str(cpus), "--tmpfs", "/tmp:rw,noexec,nosuid,size=64m",
           "--workdir", "/work", "--network", "bridge" if network else "none"]
    if folder is not None:
        folder = folder.resolve(strict=True)
        if folder in (Path.home().resolve(), Path(folder.anchor)):
            raise ValueError("share one project folder, not your home folder or the whole disk")
        if "," in str(folder):
            raise ValueError("the folder's name may not contain a comma")
        out += ["--mount", f"type=bind,source={folder},target=/work" + ("" if write else ",readonly")]
    else:
        out += ["--tmpfs", "/work:rw,size=64m,mode=1777"]
    return [*out, image, *argv]


def run(argv: list[str], *, seconds: float = 60, **options: object) -> int:
    engine = shutil.which("docker") or shutil.which("podman")
    if engine is None:
        raise NoContainers("Docker or Podman is needed, and neither is installed. Nothing was run")
    name = f"iap-{uuid.uuid4().hex[:12]}"
    # The client's own surroundings stay outside: a container only gets variables that are named, and none is.
    try:
        return subprocess.run(command(engine, argv, name=name, **options), timeout=seconds, stdin=subprocess.DEVNULL, env=dict(os.environ)).returncode  # type: ignore[arg-type]
    except subprocess.TimeoutExpired:
        subprocess.run([engine, "kill", name], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        raise ValueError(f"stopped after {seconds:g} seconds") from None
