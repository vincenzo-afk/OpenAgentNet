"""Make the archive of ``app/catalogue/archive.py`` from openly licensed collections and our own export.

    pip install duckdb
    python scripts/build_archive.py own.jsonl.gz archive.db        # runs in .github/workflows/archive.yml

Read here, each named with its listings and in docs/CATALOGUE.md:
  GitSkills (CC BY 4.0)            distinct SKILL.md files of public repositories, with name and description
  Skills-2M (CC BY 4.0, its index) skills GitSkills does not have: name, description and address
  MCP Toplist (CC BY 4.0)          MCP servers of five registries, merged by the people who publish it
  Plugins Atlas (MIT)              plugins for Claude Code, Codex and Cursor from the marketplaces on GitHub
  Hub Stats (Apache-2.0)           apps, models and datasets on Hugging Face
"""

from __future__ import annotations

import gzip
import json
import re
import sys
import time
from collections import Counter, defaultdict
from collections.abc import Iterator
from datetime import UTC, datetime
from functools import lru_cache
from pathlib import Path

import duckdb

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.catalogue import archive  # noqa: E402

HUB = "hf://datasets/cfahlgren1/hub-stats/"
SKILLS = "hf://datasets/mvaccargiu/gitskills/data/"
SERVERS = "hf://datasets/BIFF-AI/mcptoplist/servers.parquet"
SKILLS_2M = "https://huggingface.co/datasets/zhangdw/skills-2m/resolve/main/skills.db"
PLUGINS = "https://raw.githubusercontent.com/devohmycode/plugins-atlas/main/data/catalog.json.gz"
MILLIONS = """SELECT owner_slug, repo_slug, github_url, name, substr(json_extract(metadata_json, '$.description'), 1, 400),
                  CAST(json_extract(metadata_json, '$.stars') AS INTEGER) FROM skills WHERE json_valid(metadata_json)"""
PER_REPOSITORY = 60  # a repository with thousands of entries is a copy machine or a flood
Out = tuple[str, str, int, str, str, str | None, str, tuple[str | None, ...]]

db = duckdb.connect()
db.sql("INSTALL httpfs; LOAD httpfs; SET http_retries=8; SET http_timeout=120000; SET preserve_insertion_order=false")


def log(*what: object) -> None:
    print(time.strftime("%H:%M:%S"), *what, flush=True)


def tidy(text: object, most: int = 160) -> str:
    line = re.sub(r"\s+", " ", re.sub(r"<[^>]{1,80}>|[\x00-\x1f]", " ", str(text or ""))).strip(" |>-\"'")
    return line if len(line) <= most else line[:most].rsplit(" ", 1)[0].rstrip(",;:.") + "…"


def rows(query: str) -> Iterator[tuple]:
    cursor = db.cursor().execute(query)
    while part := cursor.fetchmany(20_000):
        yield from part


def repository(url: object) -> str:
    found = re.match(r"https?://(?:www\.)?github\.com/([\w.-]+/[\w.-]+)", str(url or ""), re.I)
    return found[1].removesuffix(".git") if found else ""


class Known:
    """What our own entries and the database list already."""

    def __init__(self) -> None:
        self.ids: set[str] = set()
        self.repos: defaultdict[str, set[str]] = defaultdict(set)
        self.skills: set[tuple[str, str]] = set()
        self.plugins: set[tuple[str, str]] = set()  # maker's account and name


def own(file: Path, known: Known) -> list[Out]:
    out: list[Out] = []
    with gzip.open(file, "rt", encoding="utf-8") as lines:
        for line in lines:
            r = json.loads(line)
            repo = repository(r["repo"]) or repository(r["site"])
            known.ids.add(f"{r['source']}|{r['id']}".lower())
            if repo:
                known.repos[r["kind"]].add(repo.lower())
                known.skills.add((repo.lower(), r["name"].lower()))
            if r["kind"] == "plugins":
                known.plugins.add(((r["id"].strip("@") if r["source"] == "claude-plugins" else repo).split("/")[0].lower(), r["name"].lower()))
            if not r.get("online"):
                out.append((r["kind"], archive.OWN, r["count"], r["name"], f"{r['source']}|{r['id']}", r["publisher"], tidy(r["summary"], 220),
                            (r["site"], r["repo"], r["source"], r["id"], r["license"], r["pricing"])))
    return out


@lru_cache
def all_stars() -> dict[str, int]:
    return {name.lower(): n or 0 for name, n in rows(f"SELECT full_name, stars FROM '{SKILLS}repos/*.parquet'")}


def plugins(known: Known) -> Iterator[tuple[float, Out]]:
    import urllib.request

    stars, per, texts = all_stars(), Counter(), set()
    with urllib.request.urlopen(PLUGINS, timeout=120) as answer:  # noqa: S310 - a fixed https address
        every = json.loads(gzip.decompress(answer.read()))["plugins"]
    for p in sorted(every, key=lambda p: not p.get("official")):
        shelf = str((p["marketplace"].get("source") or {}).get("repo") or "")
        home = str((p.get("source") or {}).get("repo") or "") or repository(p.get("repository"))
        name, about = tidy(p["name"], 90), tidy(p.get("description"))
        makers = {r.split("/")[0].lower() for r in (shelf, home) if r}
        if not re.fullmatch(r"[\w.-]+/[\w.-]+", shelf) or len(about) < 10 or (name.lower(), about) in texts or any((m, name.lower()) in known.plugins for m in makers):
            continue
        texts.add((name.lower(), about))
        known.plugins |= {(m, name.lower()) for m in makers}
        per[shelf] += 1
        n = stars.get((home or shelf).lower(), 0)
        maker = tidy((p.get("author") or {}).get("name"), 60) or shelf.split("/")[0]
        yield (n + 1) * (100 if p.get("official") else 1) / per[shelf], ("plugins", "plugins-atlas", n, name, f"{shelf}#{p['name']}", maker, about,
                                                                         (home if re.fullmatch(r"[\w.-]+/[\w.-]+", home) and home.lower() != shelf.lower() else "",))


def skills(known: Known) -> Iterator[tuple[float, Out]]:
    stars = all_stars()
    log("repositories", len(stars))
    per: Counter[str] = Counter()

    def take(source: str, repo: str, folder: str, name: object, about: object) -> tuple[float, Out] | None:
        label, text = tidy(name, 90), tidy(about)
        same = (repo.lower(), label.lower())
        if not re.search(r"\w", label) or len(text) < 15 or same in known.skills:
            return None
        known.skills.add(same)
        per[repo] += 1
        n = stars.get(repo.lower(), 0)
        # The second skill of a repository counts half its stars and so on: a page shows many makers, not one.
        return n / per[repo], ("skills", source, n, label, f"{repo}/{folder}".rstrip("/"), repo.split("/")[0], text, ())

    for repo, file, name, about in rows(f"SELECT repo_full_name, path, name, left(description, 400) FROM '{SKILLS}artifacts/*.parquet' WHERE dedup_primary = 1 AND frontmatter_valid = 1"):
        if found := take("gitskills", repo, file.rpartition("/")[0], name, about):
            yield found
    log("after GitSkills", len(known.skills))
    copy = Path("skills-2m.db")
    if not copy.exists():
        import urllib.request

        urllib.request.urlretrieve(SKILLS_2M, copy)  # noqa: S310 - a fixed https address
    import sqlite3

    texts: set[int] = set()
    for owner, repo, url, name, about, n in sqlite3.connect(copy).execute(MILLIONS):
        where = f"{owner}/{repo}"
        text = hash((str(name).lower(), str(about)))
        if text in texts:  # the same skill copied into another repository
            continue
        texts.add(text)
        if where.lower() not in stars:
            stars[where.lower()] = int(n or 0)
        folder = str(url).partition("/tree/")[2].partition("/")[2]
        if found := take("skills-2m", where, folder, name, about):
            yield found


def servers(known: Known) -> Iterator[tuple[float, Out]]:
    per: Counter[str] = Counter()
    places = ("the official MCP Registry", "Glama", "Smithery", "mcp.so", "PulseMCP")
    for name, url, rank, stars, how, *on in rows(f"SELECT name, repo_url, mcptoplist_rank, repo_stars_current, setup_classification, on_official_mcp_registry, on_glama, on_smithery, "
                                                f"on_mcp_so, on_pulsemcp FROM '{SERVERS}' WHERE is_active AND (repo_url IS NOT NULL OR on_official_mcp_registry) ORDER BY mcptoplist_rank NULLS LAST"):
        repo = repository(url)
        per[repo] += 1
        if (url and not repo) or (repo and (per[repo] > PER_REPOSITORY or repo.lower() in known.repos["mcp-servers"])) or f"mcp-registry|{name}".lower() in known.ids:
            continue
        label = re.sub(r"^(glama|mcp\.so|smithery|pulsemcp)/", "", name)
        maker, _, short = label.rpartition("/")
        listed = [p for p, yes in zip(places, on, strict=True) if yes]
        setup = {"runs_out_of_the_box": " Runs without an account.", "needs_credentials": " Needs a key or an account.", "hosted_remote_auth": " Hosted by its maker; you sign in."}.get(how, "")
        text = f"MCP server listed on {' and '.join(filter(None, [', '.join(listed[:-1]), listed[-1] if listed else 'a registry']))}.{setup}"
        yield -(rank or 10**9), ("mcp-servers", "mcptoplist", stars or 0, tidy(short or label, 90), name, (repo or maker).split("/")[0], text, (repo,))


def hub(known: Known) -> Iterator[tuple[float, Out]]:
    for ref, likes, data in rows(f"SELECT id, likes, cardData FROM '{HUB}spaces.parquet' WHERE likes >= 1 AND NOT coalesce(private, false)"):
        if f"huggingface-spaces|{ref}".lower() in known.ids:
            continue
        try:
            card = json.loads(data or "{}")
        except ValueError:
            card = {}
        org, _, short = ref.partition("/")
        yield likes, ("tools", "huggingface-spaces", likes, tidy(card.get("title") or short, 90) or short, ref, org,
                      tidy(card.get("short_description")) or f"App published by {org} on Hugging Face Spaces.", (tidy(card.get("license"), 40),))
    log("spaces done")
    for ref, downloads, tag, library, tags in rows(f"SELECT id, downloads, pipeline_tag, library_name, tags FROM '{HUB}models.parquet' WHERE (downloads >= 500 OR likes >= 3)"):
        if f"huggingface|{ref}".lower() in known.ids or "/" not in ref:
            continue
        marks = dict(t.split(":", 1) for t in reversed(tags or []) if ":" in t)
        base = next((t.rpartition(":")[2] for t in tags or [] if t.startswith("base_model:") and t.count(":") >= 1), "")
        what = str(tag or "").replace("-", " ").capitalize() or "Model"
        text = f"{what}{' model' if tag else ''}{f' made from {base}' if base else ''}{f', for {library}' if library else ''}."
        yield downloads or 0, ("models", "huggingface", downloads or 0, ref.partition("/")[2], ref, ref.partition("/")[0], tidy(text), (tidy(marks.get("license"), 40),))
    log("models done")
    for ref, downloads, about, tags in rows(f"SELECT id, downloads, left(description, 500), tags FROM '{HUB}datasets.parquet' WHERE (downloads >= 500 OR likes >= 3) AND NOT coalesce(disabled, false)"):
        if {f"huggingface-datasets|{ref}".lower(), f"huggingface|{ref}".lower()} & known.ids or "/" not in ref:
            continue
        marks = dict(t.split(":", 1) for t in reversed(tags or []) if ":" in t)
        org, _, short = ref.partition("/")
        text = tidy(re.sub(r"See the full description.*", "", str(about or ""), flags=re.S))
        yield downloads or 0, ("datasets", "huggingface-datasets", downloads or 0, short, ref, org, text if len(text) > 25 else f"Dataset published by {org} on Hugging Face.", (tidy(marks.get("license"), 40),))


def main(export: Path, target: Path) -> None:
    known = Known()
    mine = own(export, known)
    log("own", len(mine))
    found: defaultdict[str, list[tuple[float, Out]]] = defaultdict(list)
    for part in (servers, hub, plugins, skills):
        n = 0
        for rank, row in part(known):
            found[row[0]].append((rank, row))
            n += 1
        log(part.__name__, n)
    ours: defaultdict[str, list[Out]] = defaultdict(list)
    for row in mine:
        ours[row[0]].append(row)

    def ordered() -> Iterator[Out]:
        for kind in archive.KINDS:
            yield from ours[kind]  # exported best known first
            found[kind].sort(key=lambda x: -x[0])
            yield from (row for _, row in found.pop(kind, []))

    print(json.dumps(archive.write(target, ordered(), {"built": datetime.now(UTC).isoformat(timespec="seconds")}), indent=1), target.stat().st_size // 10**6, "MB")


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]))
