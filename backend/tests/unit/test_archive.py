"""The read-only archive that carries on where the database ends."""

import os
from pathlib import Path

import pytest

from app.catalogue import archive


@pytest.fixture
def small(tmp_path, monkeypatch):
    rows = [
        ("agents", archive.OWN, 90, "Own Agent", "github|o/own", "o", "Books trips for you.", ("https://own.dev", "https://github.com/o/own", "github", "o/own", "MIT", "free")),
        ("mcp-servers", "mcptoplist", 12, "weather", "io.github.a/weather", "a", "MCP server listed on Glama.", ("a/weather",)),
        ("mcp-servers", "mcptoplist", 0, "site", "com.b/site", "com.b", "MCP server listed on the official MCP Registry.", ("",)),
        *(("skills", "gitskills", 50 - i, f"review-{i}", f"o/r/skills/review-{i}", "o", f"Reviews pull requests, part {i}.", ()) for i in range(40)),
        ("tools", "huggingface-spaces", 3, "Résumé Helper", "x/cv", "x", "Writes your cv.", ("mit",)),
    ]
    file = tmp_path / "archive.db"
    assert archive.write(file, rows + rows[:1], {"built": "today"}) == {"agents": 1, "mcp-servers": 2, "skills": 40, "tools": 1}
    monkeypatch.setenv("IAP_ARCHIVE", str(file))
    archive.reset()
    yield file
    archive.reset()


def test_pages_go_on_after_the_database(small):
    def after(page, total, items):
        return archive.extend({"page": page, "per_page": 10, "total": total, "pages": 9, "items": items}, "skills", "", sort="relevance", narrowed=False)

    first = after(1, 7, [{}] * 7)
    assert (first["total"], first["pages"], len(first["items"])) == (47, 5, 10)
    assert [i["name"] for i in first["items"][7:]] == ["review-0", "review-1", "review-2"]
    assert after(2, 7, [])["items"][0]["name"] == "review-3" and len(after(5, 7, [])["items"]) == 7
    assert after(1, 25, [{}] * 10)["total"] == 65 and len(after(1, 25, [{}] * 10)["items"]) == 10
    kept = {"page": 1, "per_page": 10, "total": 7, "pages": 1, "items": []}
    assert archive.extend(dict(kept), "skills", "", sort="newest", narrowed=False) == kept
    assert archive.extend(dict(kept), "skills", "", sort="relevance", narrowed=True) == kept


def test_words_find_entries_of_every_kind(small):
    assert archive.page(None, "resume", 0, 5)[1][0]["website_url"] == "https://huggingface.co/spaces/x/cv"
    assert archive.page("skills", "reviewing pull request", 38, 5)[0] == 40 and len(archive.page("skills", "review", 38, 5)[1]) == 2
    assert archive.page("agents", "review", 0, 5) == (0, []) and archive.page(None, "", 0, 5) == (0, [])
    assert archive.page(None, '") OR "', 0, 5) == (0, [])


def test_entries_link_to_where_they_live(small):
    skill, server, site, mine = (archive.page(k, w, 0, 1)[1][0] for k, w in (("skills", ""), ("mcp-servers", "weather"), ("mcp-servers", "site"), ("agents", "")))
    assert skill["website_url"] == "https://github.com/o/r/tree/HEAD/skills/review-0" and skill["repo_url"] == "https://github.com/o/r"
    assert server["repo_url"] == "https://github.com/a/weather" and server["attributes"] == {"github_stars": 12}
    assert site["website_url"] == "https://registry.modelcontextprotocol.io/?q=com.b/site" and "repo_url" not in site
    assert (mine["source"], mine["source_id"], mine["license"]) == ("github", "o/own", "MIT")
    full = archive.detail(skill["slug"])
    assert full["name"] == "review-0" and full["sources"][0]["source_id"] == "o/r/skills/review-0" and len(full["alternatives"]) <= 6
    assert archive.detail("nothing--000000000000") is None and archive.detail("plain-slug") is None


def test_plugins_link_to_their_own_repository_or_their_marketplace(tmp_path, monkeypatch):
    archive.write(tmp_path / "p.db", [("plugins", "plugins-atlas", 5, "lint", "o/market#lint", "Ann", "Checks your code.", ("ann/lint",)),
                                      ("plugins", "plugins-atlas", 0, "tidy", "o/market#tidy", "o", "Tidies your code.", ("",))], {})
    monkeypatch.setenv("IAP_ARCHIVE", str(tmp_path / "p.db"))
    archive.reset()
    lint, tidy = archive.page("plugins", "", 0, 5)[1]
    assert lint["website_url"] == "https://github.com/ann/lint" and lint["source_url"] == "https://github.com/o/market"
    assert tidy["repo_url"] == "https://github.com/o/market" and "#" not in tidy["website_url"]


def test_collections_with_pages_of_their_own_link_to_both(tmp_path, monkeypatch):
    archive.write(tmp_path / "c.db", [
        ("agents", "allagents", 0, "Finder", "finder", "finder.dev", "Finds an office near you.", ("https://finder.dev/", None, None, "usage-based")),
        ("rag", "github-index", 40, "pocket", "ann/pocket", "ann", "Retrieval in one file.", (None, "https://github.com/ann/pocket", "mit", None)),
        ("tools", "tooldirectory", 0, "Scribe", "scribe", "scribe.ai", "Writes your notes.", ("https://scribe.ai/", None, None, "paid"))], {})
    monkeypatch.setenv("IAP_ARCHIVE", str(tmp_path / "c.db"))
    archive.reset()
    agent, repo, tool = (archive.page(k, "", 0, 1)[1][0] for k in ("agents", "rag", "tools"))
    assert (agent["website_url"], agent["source_url"], agent["pricing"]) == ("https://finder.dev/", "https://allagents.app/agent/finder", "usage-based")
    assert repo["website_url"] == repo["source_url"] == "https://github.com/ann/pocket" and (repo["attributes"], repo["pricing"]) == ({"github_stars": 40}, "free")
    assert (tool["source_url"], tool["pricing"], tool["repo_url"]) == ("https://tooldirectory.ai/tools/scribe", "paid", None)


def test_the_local_api_leaves_out_what_it_holds(small):
    archive.leave_out_own()
    assert archive.counts() == {"mcp-servers": 2, "skills": 40, "tools": 1} and archive.page("agents", "", 0, 5) == (0, [])


def test_without_the_file_nothing_changes(tmp_path, monkeypatch):
    monkeypatch.setenv("IAP_ARCHIVE", str(tmp_path / "none.db"))
    archive.reset()
    assert archive.counts() == {} and archive.page("skills", "", 0, 5) == (0, []) and archive.get("a--000000000000") is None


@pytest.mark.skipif("IAP_BUILT_ARCHIVE" not in os.environ, reason="only where the archive is built")
def test_the_built_archive_is_whole(monkeypatch):
    monkeypatch.setenv("IAP_ARCHIVE", os.environ["IAP_BUILT_ARCHIVE"])
    archive.reset()
    n = archive.counts()
    assert n["skills"] > 1_000_000 and n["mcp-servers"] > 100_000 and n["tools"] > 50_000 and n["models"] > 300_000 and n["datasets"] > 150_000 and n["research"] > 10_000 and n["plugins"] > 30_000
    assert Path(os.environ["IAP_BUILT_ARCHIVE"]).stat().st_size < 1_500_000_000
    assert archive.page("skills", "pull request", 0, 24)[0] > 1000 and len(list(archive.entries(archive.page("mcp-servers", "", 5000, 24)[1]))) == 24


def test_keys_in_descriptions_are_not_repeated():
    key = "AIza" + "Sy4x" * 9
    assert archive.tidy(f"My flow {key} works") == "My flow … works"
    assert archive.tidy("the task-based sk-learn-compatible-transformers-package") == "the task-based sk-learn-compatible-transformers-package"


def test_papers_and_offers_link_to_where_they_live(tmp_path, monkeypatch):
    rows = [
        ("compute", "united-compute", 0, "H100 at Lium", "lium/h100", "Lium", "Rent the NVIDIA H100 at Lium.", ("https://lium.io", None, None, "usage-based")),
        ("mcp-servers", "mcp-health", 0, "polls", "ac.x/polls", "ac.x", "MCP server at x.ac. It answers with 3 tools.", ()),
        ("research", "arxiv", 7, "A paper", "2411.10010", "Ann B and others", "We show things.", (None, "https://github.com/a/b", "CC BY 4.0", "free")),
        ("research", "paperswithcode", 0, "Another", "another", "Ann B", "We show more.", ("https://aclanthology.org/x", None, None, "free")),
        ("plugins", "pi-plugins", 900, "pi-notes", "@ann/pi-notes", "ann", "Keeps notes in the terminal.", ("https://www.npmjs.com/package/@ann/pi-notes", "https://github.com/ann/pi", None, "free")),
        ("ui", "openalex", 0, "An article", "10.1145/3641289", None, "We review things.", (None, None, None, "free")),
        ("rag", "aclanthology", 0, "A talk", "2023.acl-long.42", "Ann B", "We translate things.", (None, None, None, "free")),
        ("tools", "presentofai", 0, "Palisade", "spotlight/palisade.run", "palisade.run", "Sells things.", ("https://palisade.run", None, None, None)),
    ]
    file = tmp_path / "archive.db"
    archive.write(file, rows, {"built": "today"})
    monkeypatch.setenv("IAP_ARCHIVE", str(file))
    archive.reset()
    paper, other = archive.page("research", "", 0, 5)[1]
    assert (paper["website_url"], paper["repo_url"], paper["popularity"]) == ("https://arxiv.org/abs/2411.10010", "https://github.com/a/b", 7)
    assert "github_stars" not in paper["attributes"]  # likes are not stars
    assert other["website_url"] == "https://aclanthology.org/x" and other["source_url"].startswith("https://huggingface.co/datasets/pwc-archive")
    assert archive.page("mcp-servers", "", 0, 1)[1][0]["website_url"] == "https://registry.modelcontextprotocol.io/?q=ac.x/polls"
    assert archive.page("compute", "", 0, 1)[1][0]["pricing"] == "usage-based"
    assert archive.page("tools", "", 0, 1)[1][0]["source_url"] == "https://presentofai.com/spotlight/palisade.run"
    assert archive.page("ui", "", 0, 1)[1][0]["website_url"] == "https://doi.org/10.1145/3641289"
    assert archive.page("rag", "", 0, 1)[1][0]["website_url"] == "https://aclanthology.org/2023.acl-long.42/"
    pi = archive.page("plugins", "", 0, 1)[1][0]
    assert pi["source_url"] == "https://pi.dev/packages/@ann/pi-notes" and pi["attributes"] == {}  # downloads are no stars
    assert len(list(archive.entries(archive.page("research", "", 0, 5)[1]))) == 2
    archive.reset()


def test_newer_collections_link_to_the_page_of_each_entry():
    from app.catalogue.archive import SEP, SOURCES, _record, pack

    def made(kind, source, ref, *more, count=0):
        return _record((0, 1, SOURCES.index(source), count, pack("A name", ref, "maker", "What it does", *more)), kind)

    assert SEP and SOURCES.index("fastgpu") == 27  # files hold the place in the list, so nothing may move
    package = made("sdks", "pypi-packages", "openai", None, "https://github.com/openai/openai-python", "Apache-2.0", "free", count=9)
    assert package["source_url"] == "https://pypi.org/project/openai/"
    assert package["popularity"] == 9 and not package["attributes"]  # downloads are not stars
    assert made("research", "openreview", "x-1", None, None, None, "free")["website_url"] == "https://openreview.net/forum?id=x-1"
    assert made("skills", "skills-sh", "a/b/c", None, "https://github.com/a/b", None, "free")["source_url"] == "https://skills.sh/a/b/c"
    assert made("mcp-servers", "tanod", "io.a/b")["website_url"].endswith("?q=io.a/b")
