from __future__ import annotations

import os
import shutil
from pathlib import Path

import pytest

from oan import sandbox
from oan.main import build_parser, main


def test_everything_is_closed_unless_it_is_opened(tmp_path) -> None:
    args = build_parser().parse_args(["sandbox", "--folder", str(tmp_path), "--", "python", "-c", "print(1)"])
    assert args.argv == ["python", "-c", "print(1)"]
    line = sandbox.command("docker", args.argv, name="x", folder=args.folder, write=args.write, network=args.network)
    text = " ".join(line)
    for part in ("--network none", "--cap-drop ALL", "--read-only", "no-new-privileges", "--user 65534", "--pids-limit", "--memory 512m", "target=/work,readonly"):
        assert part in text
    assert line[-4:] == [sandbox.IMAGE, "python", "-c", "print(1)"]


def test_it_refuses_the_whole_home_folder_and_odd_images() -> None:
    with pytest.raises(ValueError, match="project folder"):
        sandbox.command("docker", ["ls"], name="x", folder=Path.home())
    with pytest.raises(ValueError, match="image"):
        sandbox.command("docker", ["ls"], name="x", image="--privileged")


def test_without_docker_nothing_runs(monkeypatch, capsys) -> None:
    monkeypatch.setattr(shutil, "which", lambda _: None)
    assert main(["sandbox", "--", "echo", "hi"]) == 1
    assert "Nothing was run" in capsys.readouterr().err


@pytest.mark.skipif(not os.environ.get("OAN_TEST_DOCKER"), reason="needs Docker")
def test_in_a_real_container(tmp_path) -> None:
    (tmp_path / "seen.txt").write_text("x")
    tmp_path.chmod(0o755)
    inside = """
import os, pathlib, socket, sys
bad = []
if os.getuid() == 0: bad.append('root')
if not pathlib.Path('/work/seen.txt').exists(): bad.append('folder missing')
for place in ('/work/new', '/etc/new'):
    try: pathlib.Path(place).write_text('x'); bad.append('wrote ' + place)
    except OSError: pass
try: socket.create_connection(('1.1.1.1', 443), 3); bad.append('network')
except OSError: pass
print(bad); sys.exit(bool(bad))
"""
    assert sandbox.run(["python", "-c", inside], folder=tmp_path) == 0
    with pytest.raises(ValueError, match="stopped after"):
        sandbox.run(["python", "-c", "import time; time.sleep(60)"], seconds=5)
