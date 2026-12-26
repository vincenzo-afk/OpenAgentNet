"""What the half-hourly runs find, and how it reaches the lists without a deployment."""

import gzip
import json
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from app.catalogue import archive, ecosystem, live_registries

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
import gather_fresh  # noqa: E402

NOW = datetime.now(UTC)


def ago(**kw) -> str:
    return (NOW - timedelta(**kw)).isoformat(timespec="seconds")


def entry(kind: str, name: str, count: int = 0, source: str = "github") -> tuple:
    return kind, archive.OWN, count, name, f"{source}|o/{name}", "o", f"{name} does something useful.", (f"https://{name}.dev", None, source, f"o/{name}", "MIT", "free")


def fresh_file(where: Path, rows: list[tuple[str, tuple]]) -> None:
    archive.write(where, [r for _, r in rows], {"built": NOW.isoformat(timespec="seconds")}, times=[at for at, _ in rows])


@pytest.fixture
def files(tmp_path, monkeypatch):
    folded = ago(days=3)
    archive.write(tmp_path / "archive.db", [entry("agents", "old"), *(entry("rag", f"r{i}") for i in range(20))], {"built": ago(days=2), "folded": folded})
    fresh_file(tmp_path / "fresh.db", [(ago(minutes=5), entry("agents", "today", 3)), (ago(days=2), entry("agents", "tuesday")), (ago(days=5), entry("agents", "old")),
                                       (ago(hours=2), entry("rag", "newrag"))])
    monkeypatch.setenv("IAP_ARCHIVE", str(tmp_path / "archive.db"))
    archive.reset()
    yield tmp_path
    archive.reset()


def names(found: tuple[int, list]) -> list[str]:
    return [r["name"] for r in found[1]]


def test_new_entries_come_first_and_folded_ones_once(files):
    assert names(archive.page("agents", "", 0, 10)) == ["today", "tuesday", "old"]
    assert archive.counts() == {"agents": 3, "rag": 21}
    assert names(archive.page("rag", "", 0, 3)) == ["newrag", "r0", "r1"] and names(archive.page("rag", "", 1, 2)) == ["r0", "r1"]
    assert names(archive.page(None, "tuesday", 0, 5)) == ["tuesday"]
    slug = archive.page("agents", "", 0, 1)[1][0]["slug"]
    assert archive.get(slug)["website_url"] == "https://today.dev"


def test_it_says_how_much_is_new_today(files):
    assert archive.news() == {"updated_at": NOW.isoformat(timespec="seconds"), "today": 2}


def test_the_newest_come_first_when_asked_for(files):
    mine = {"page": 1, "per_page": 4, "total": 9, "pages": 3, "items": [{"name": "database"}]}
    found = archive.extend(mine, "agents", "", sort="newest", narrowed=False)
    assert [i["name"] for i in found["items"]] == ["today", "tuesday", "database"] and (found["total"], found["with_filters"]) == (11, 9)
    everything = archive.extend({"page": 1, "per_page": 4, "total": 9, "pages": 3, "items": []}, None, "", sort="newest", narrowed=False)
    assert {i["name"] for i in everything["items"]} == {"today", "newrag"}


def test_a_running_server_takes_over_a_newer_file(files, monkeypatch, tmp_path_factory):
    newer = tmp_path_factory.mktemp("n") / "newer.db"
    fresh_file(newer, [(ago(minutes=1), entry("agents", "minute"))])
    asked = []

    def download(url, target, etag=""):
        asked.append((url, etag))
        if etag:
            return None
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(newer.read_bytes())
        return "tag-1"

    monkeypatch.setattr(archive, "_download", download)
    archive.keep_fresh()  # nothing happens outside a server
    assert not asked
    archive._refresh()
    assert names(archive.page("agents", "", 0, 5)) == ["minute", "old"]
    archive._refresh()
    assert asked == [(archive.FRESH, ""), (archive.FRESH, "tag-1")] and names(archive.page("agents", "", 0, 1)) == ["minute"]
    monkeypatch.setattr(archive, "_download", lambda *a: (_ for _ in ()).throw(OSError("no network")))
    archive._refresh()
    assert names(archive.page("agents", "", 0, 1)) == ["minute"]


def test_a_download_is_unpacked_and_checked(tmp_path):
    fresh_file(tmp_path / "a.db", [(ago(minutes=1), entry("agents", "a"))])
    (tmp_path / "a.db.gz").write_bytes(gzip.compress((tmp_path / "a.db").read_bytes()))
    archive._download((tmp_path / "a.db.gz").as_uri(), tmp_path / "b.db")
    assert (tmp_path / "b.db").read_bytes() == (tmp_path / "a.db").read_bytes()


# ------------------------------------------------------------- ecosyste.ms --
REPO = {"full_name": "ann/pocket-rag", "html_url": "https://github.com/ann/pocket-rag", "description": "A small RAG engine for local LLM apps.", "topics": ["rag"],
        "stargazers_count": 41, "license": "mit", "created_at": "2026-12-20T10:00:00.000Z"}
PACK = {"name": "pocket-rag", "ecosystem": "pypi", "registry_url": "https://pypi.org/project/pocket-rag/", "description": "Retrieval for LLM agents, in one file.",
        "keywords_array": ["rag"], "repository_url": "https://github.com/ann/pocket-rag", "licenses": "MIT", "downloads": 9000, "created_at": "2026-12-21T10:00:00Z"}


def test_projects_become_entries():
    (repo,), n = ecosystem.read("repositories", "rag", {"repositories": [REPO, {**REPO, "fork": True}, {**REPO, "archived": True}, {**REPO, "description": "homework"}]})
    assert n == 4 and (repo["id"], repo["name"], repo["publisher"], repo["count"], repo["made"]) == ("github/ann/pocket-rag", "pocket-rag", "ann", 41, "2026-12-20T10:00:00")
    (pack,), _ = ecosystem.read("packages", "rag", {"packages": [PACK, {**PACK, "ecosystem": "huggingface"}]})
    assert (pack["id"], pack["count"]) == ("pypi/pocket-rag", 0) and ecosystem.marks(repo) & ecosystem.marks(pack)  # the same project
    assert not ecosystem.read("repositories", "tooling", {"repositories": [{**REPO, "description": "Sort photographs of wild birds by colour.", "topics": ["birds"]}]})[0]
    copy = {**REPO, "full_name": "onthescene-proboscidian983/pocket-rag", "stargazers_count": 2}
    assert not ecosystem.read("repositories", "rag", {"repositories": [copy]})[0]
    assert ecosystem.read("repositories", "rag", {"error_msg": "no"}) == ([], 0)


def test_words_are_asked_once():
    pairs = list(ecosystem.places())
    assert len(pairs) == len({w for _, w in pairs}) > 200 and {c for c, _ in pairs} <= set(ecosystem.ORDER)
    assert "sort=created_at" in ecosystem.address("repositories", "rag", 1, newest=True)


def test_a_run_keeps_only_what_is_new(tmp_path, monkeypatch, capsys):
    async def sources(client, places, save, until):
        return save([{"kind": "agents", "name": "a", "publisher": "o", "summary": "Books trips.", "site": "https://a.dev", "repo": None, "source": "npm", "id": "a",
                      "count": 1, "license": None, "pricing": "free"}])

    async def projects(client, places, save, until, start):
        return save(ecosystem.read("repositories", "rag", {"repositories": [REPO]})[0])

    monkeypatch.setattr(gather_fresh, "every_source", sources)
    monkeypatch.setattr(gather_fresh, "newest_projects", projects)
    for new in (2, 0):
        gather_fresh.main(tmp_path, 0.1)
        assert json.loads(capsys.readouterr().out)["new"] == new
    monkeypatch.setenv("IAP_ARCHIVE", str(tmp_path / "none.db"))
    archive.reset()
    rag = archive.page("rag", "", 0, 5)[1][0]
    archive.reset()
    assert rag["repo_url"] == REPO["html_url"] and rag["attributes"] == {"github_stars": 41} and rag["source"] == "ecosystems"


def test_images_that_only_share_a_word_stay_out():
    image = {"pull_count": 5_000_000}
    assert live_registries.map_image("jenkins/jenkins", "The leading open source automation server", image, "browsers") is None
    assert live_registries.map_image("jellyfin/jellyfin", "The Free Software Media Browser", image, "browsers") is None
    for name, about in (("n8nio/n8n", "Free and source-available workflow automation tool"), ("x/browser", "Remote browser for AI agents and scraping"), ("mcp/time", "Time and zones")):
        assert live_registries.map_image(name, about, image, "browsers")


def test_a_late_index_does_not_hide_new_projects():
    """They list a project hours after it was made; asking only for what is newer than the last run would miss it."""
    import asyncio

    import httpx

    made = (datetime.now(UTC) - timedelta(hours=20)).isoformat()[:19]
    found: list = []

    def answer(request):
        mine = request.url.path.endswith("/rag")
        return httpx.Response(200, json={"repositories": [{**REPO, "created_at": made}] if mine else []})

    async def run(places):
        async with httpx.AsyncClient(transport=httpx.MockTransport(answer)) as client:
            return await gather_fresh.newest_projects(client, places, lambda rows: found.extend(rows) or len(rows), gather_fresh.time.monotonic() + 60, datetime.now(UTC).isoformat()[:19])

    places: dict = {}
    assert asyncio.run(run(places)) == 1 and found[0]["made"] == made
    assert json.loads(places["new:repositories:rag"])[1] < made
