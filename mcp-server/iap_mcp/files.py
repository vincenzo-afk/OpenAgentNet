"""One folder an agent may work in, and nothing outside it.

    folder = Folder("work")
    text = folder.read("notes.txt")
    folder.write("out/result.txt", "...")

Names come from other people's tasks, so they are checked: no way out with ``..``, an absolute path, a link or a
Windows device name; no keys and settings; and no file so large that it fills the computer. This guards the names an
agent is given. It is not a sandbox: Python code of the agent itself can still open any file its user can.
"""

from __future__ import annotations

import os
import re
import stat
import tempfile
from pathlib import Path, PurePosixPath, PureWindowsPath

MAX_BYTES = 5_000_000
PROTECTED = re.compile(r"^(\.env(\..*)?|\.git|\.ssh|\.aws|\.gnupg|\.kube|\.docker|\.netrc|\.npmrc|\.pypirc|\.interagentprotocol|\.openagentnet|id_(rsa|dsa|ecdsa|ed25519)(\..*)?|"
                       r"credentials(\..*)?|secrets?(\..*)?|.*\.(pem|key|pfx|p12|jks|keystore|kdbx))$", re.I)
DEVICES = re.compile(r"^(con|prn|aux|nul|com[0-9¹²³]|lpt[0-9¹²³]|conin\$|conout\$)(\..*)?$", re.I)


class NotInFolder(PermissionError):
    """The name points somewhere this agent may not go."""


class Folder:
    def __init__(self, root: str | Path, max_bytes: int = MAX_BYTES):
        self.root = Path(root).resolve(strict=True)
        if not self.root.is_dir():
            raise NotADirectoryError(str(root))
        self.max_bytes = max_bytes

    def path(self, name: str) -> Path:
        """The place a name stands for, or :class:`NotInFolder`."""
        if not isinstance(name, str) or not name.strip() or any(ord(c) < 32 for c in name):
            raise NotInFolder("That is not a file name")
        if PureWindowsPath(name).anchor or PurePosixPath(name).is_absolute() or ":" in name:
            raise NotInFolder("Use a name inside the folder, not a full path")
        parts = [p for p in re.split(r"[\\/]+", name) if p not in ("", ".")]
        for p in parts:
            if p == ".." or p != p.rstrip(". ") or DEVICES.match(p):
                raise NotInFolder("That name leads out of the folder")
            if PROTECTED.match(p):
                raise NotInFolder("Keys and settings are never handed out")
        if not parts:
            raise NotInFolder("That is the folder itself")
        at = self.root
        for p in parts:
            at = at / p
            if _is_link(at):
                raise NotInFolder("Links are not followed")
        if not at.resolve().is_relative_to(self.root):
            raise NotInFolder("That name leads out of the folder")
        return at

    def read_bytes(self, name: str) -> bytes:
        at = self.path(name)
        fd = os.open(at, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0) | getattr(os, "O_BINARY", 0))
        with os.fdopen(fd, "rb") as f:
            facts = os.fstat(f.fileno())  # of what was really opened
            if not stat.S_ISREG(facts.st_mode) or facts.st_nlink > 1:
                raise NotInFolder("Only ordinary files are read")
            data = f.read(self.max_bytes + 1)
        if len(data) > self.max_bytes:
            raise ValueError(f"{name} is larger than {self.max_bytes:,} bytes")
        return data

    def read(self, name: str) -> str:
        return self.read_bytes(name).decode("utf-8")

    def write(self, name: str, content: str | bytes) -> Path:
        """Written beside its place first and then moved there, so nobody ever sees half a file."""
        data = content.encode("utf-8") if isinstance(content, str) else content
        if len(data) > self.max_bytes:
            raise ValueError(f"That is more than {self.max_bytes:,} bytes")
        at = self.path(name)
        at.parent.mkdir(parents=True, exist_ok=True)
        self.path(name)  # the folders above it are there now: look at them again
        if at.exists() and not at.is_file():
            raise NotInFolder("There is a folder with that name")
        fd, part = tempfile.mkstemp(dir=at.parent, prefix=".part-")
        try:
            with os.fdopen(fd, "wb") as f:
                f.write(data)
            os.replace(part, at)
        except BaseException:
            Path(part).unlink(missing_ok=True)
            raise
        return at


def _is_link(at: Path) -> bool:
    try:
        facts = at.lstat()
    except OSError:
        return False
    # A Windows junction is no symlink but leads elsewhere just the same.
    return stat.S_ISLNK(facts.st_mode) or bool(getattr(facts, "st_file_attributes", 0) & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0))
