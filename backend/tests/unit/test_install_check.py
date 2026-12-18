import asyncio

from app.catalogue import install_check as ic


def test_invalid_names_never_reach_installer(monkeypatch):
    async def boom(*a, **k):
        raise AssertionError("installer should not run")

    monkeypatch.setattr(ic, "_run", boom)
    assert asyncio.run(ic.test_pypi("x; rm -rf /"))[0] is False
    assert asyncio.run(ic.test_npm("--global evil"))[0] is False


def test_pip_flags_never_build_or_install(monkeypatch):
    seen = {}

    async def fake(cmd, cwd=None):
        seen["cmd"] = cmd
        return 0, '{"install": [{}, {}]}', ""

    monkeypatch.setattr(ic, "_run", fake)
    ok, note = asyncio.run(ic.test_pypi("httpx"))
    assert ok and "2 packages" in note
    for flag in ("--dry-run", "--only-binary=:all:", "--ignore-installed"):
        assert flag in seen["cmd"]
    assert seen["cmd"][-1] == "httpx"


def test_failure_note_keeps_error_line(monkeypatch):
    async def fake(cmd, cwd=None):
        return 1, "", "noise\nERROR: No matching distribution found for nope\n"

    monkeypatch.setattr(ic, "_run", fake)
    ok, note = asyncio.run(ic.test_pypi("nope"))
    assert not ok and "No matching distribution" in note
