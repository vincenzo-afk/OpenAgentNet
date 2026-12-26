"""Make the archive of ``app/catalogue/archive.py`` from openly licensed collections and our own export.

    pip install duckdb
    python scripts/build_archive.py own.jsonl.gz archive.db        # runs in .github/workflows/archive.yml

fresh.jsonl.gz beside own.jsonl.gz, what the half-hourly runs found, is taken over too. Beside the archive it leaves known.bin.gz
(what is listed) and built.json (up to when), from which those runs go on.

Read here, each named with its listings and in docs/CATALOGUE.md:
  GitSkills (CC BY 4.0)            distinct SKILL.md files of public repositories, with name and description
  Skills-2M (CC BY 4.0, its index) skills GitSkills does not have: name, description and address
  MCP Toplist (CC BY 4.0)          MCP servers of five registries, merged by the people who publish it
  Plugins Atlas (MIT)              plugins for Claude Code, Codex and Cursor from the marketplaces on GitHub
  ecosyste.ms (CC BY-SA 4.0)       repositories and packages for the smaller categories, by topic and keyword
  Hub Stats (Apache-2.0)           apps, models and datasets on Hugging Face
  GitHub metadata (CC BY 4.0)      every public repository with 3 stars, by Mieaz; those about AI, sorted by shelving.py
  HostedMCP (MIT)                  MCP servers, skills and plugins with a line about each
  ALLAGENTS (CC BY 4.0)            agents that answer by A2A or sell by x402
  ToolDirectory.AI (CC BY 4.0)     AI products
  arXiv (CC0, its metadata)        every paper filed under AI, language, vision, learning, neural computing or robotics
  Papers with Code (CC BY-SA 4.0)  the code of papers, and papers with a task that are not on arXiv
  Daily Papers (CC0)               how many people on Hugging Face liked a paper
  AI Plugin Index (CC BY 4.0)      MCP servers, skills and plugins with a line about each
  Reference Source (CC0)           which servers of the official MCP Registry answer
  Present of AI (CC BY 4.0)        AI products and the companies behind them
  United Compute (CC BY 4.0)       which cloud rents out which GPU
  Awesome AI Agent Stack (CC BY)   repositories sorted by hand, above all for the smaller categories
  LISTS (CC0, CC BY, MIT, Apache)  some sixty more lists people keep, about harnesses, voice, gateways, memory, testing and more
  Pi packages (Apache-2.0)         extensions, skills and themes for the Pi coding agent, by kth8
  AIToolBuzz (CC BY-SA 4.0)        AI products
  OSSInsight (ODC-BY)              repositories that are newer than the GitHub metadata
  OpenAlex (CC0), by Lassko        articles about AI in journals and at conferences, which arXiv does not have
  ACL Anthology (CC BY 4.0)        papers about language, by KRLabsOrg
  Intelloro (CC BY 4.0)            AI products and agents
  FastGPU (CC BY 4.0)              which cloud rents out which GPU
"""

from __future__ import annotations

import gzip
import json
import re
import subprocess
import sys
import tempfile
import time
import unicodedata
from array import array
from collections import Counter, defaultdict
from collections.abc import Iterator
from datetime import UTC, datetime
from functools import lru_cache
from pathlib import Path

import duckdb

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.catalogue import archive, ecosystem, shelving  # noqa: E402
from app.catalogue.archive import tidy  # noqa: E402
from app.catalogue.live_registries import image_belongs  # noqa: E402

HUB = "hf://datasets/cfahlgren1/hub-stats/"
SKILLS = "hf://datasets/mvaccargiu/gitskills/data/"
SERVERS = "hf://datasets/BIFF-AI/mcptoplist/servers.parquet"
SKILLS_2M = "https://huggingface.co/datasets/zhangdw/skills-2m/resolve/main/skills.db"
PLUGINS = "https://raw.githubusercontent.com/devohmycode/plugins-atlas/main/data/catalog.json.gz"
GITHUB = "hf://datasets/Mieaz/github-repos-metadata-ge3/data/*.parquet"
HOSTED = "https://huggingface.co/datasets/hostedmcp/mcp-servers-dataset/resolve/main/data/"
AGENTS = "https://huggingface.co/datasets/allagents/agent-directory/resolve/main/agents.jsonl.gz"
TOOLS = "https://huggingface.co/datasets/ToolDirectory/ai-tools-and-ai-graveyard/resolve/main/data/ai-tools.json"
MILLIONS = """SELECT owner_slug, repo_slug, github_url, name, substr(json_extract(metadata_json, '$.description'), 1, 400),
                  CAST(json_extract(metadata_json, '$.stars') AS INTEGER) FROM skills WHERE json_valid(metadata_json)"""
ARXIV = "https://huggingface.co/datasets/labofsahil/arXiv-metadata-Dataset/resolve/main/arxiv-metadata.json"  # copied from arXiv's own file every week
PAPERS = [f"https://huggingface.co/datasets/pwc-archive/papers-with-abstracts/resolve/main/data/train-0000{i}-of-00004.parquet" for i in range(4)]
PAPER_CODE = "hf://datasets/pwc-archive/links-between-paper-and-code/data/*.parquet"
DAILY = "hf://datasets/hysts-bot-data/daily-papers"
INDEX = "https://aipluginindex.com/data/listings.json"
ANSWERS = "https://huggingface.co/datasets/referencesource/mcp-server-registry-health/resolve/main/data/endpoints.jsonl"
COMPANIES = "hf://datasets/presentofai/ai-companies/data/ai-companies.csv"
OFFERS = "hf://datasets/united-compute/gpu-prices/data/offers.parquet"
RAW = "https://raw.githubusercontent.com/"
STACK = RAW + "tayyabimam1/awesome-ai-agent-stack/HEAD/categories/{}.md"
SHELVES = {"agent-frameworks-orchestration": "frameworks", "assistants-copilots-personal-agents": "agents", "chat-uis-application-layer": "ui", "coding-agents-harnesses": "coding-agents",
           "computer-use-gui-agents": "browsers", "data-datasets-synthetic-data": "", "deployment-serving-mlops": "", "developer-tools-utilities": "", "document-processing-data-ingestion": "",
           "domain-agents-finance-healthcare-research-more": "agents", "evaluation-observability-code-review": "", "image-video-creative-generation": "", "interpretability-alignment-research": "",
           "local-models-inference-hardware": "local-inference", "mcp-servers-tool-integration": "mcp-servers", "memory-persistent-context": "memory", "model-gateways-routing": "providers",
           "production-architectures-reference-systems": "", "rag-retrieval": "rag", "sandboxes-browsers-computer-use": "", "skills-plugins-context-engineering": "",
           "structured-output-guardrails-safety": "security", "ui-application-layer": "ui", "vision-multimodal": "", "voice-speech-audio": "voice", "workflow-automation": "workflows"}
# A list -> the category of what it holds, or none when it holds all sorts. Each says its licence in its LICENSE file.
LISTS = {"0xsline/awesome-deepseek-harness": "", "weiwei966/awesome-ai-harness": "harness", "backblaze-labs/awesome-agent-infrastructure": "", "fhiltscher/awesome-ai-coding-sandboxes": "",
         "whobot-ai/awesome-voice-agents": "voice", "tugkanboz/awesome-ai-testing": "evaluation", "vonzosten/awesome-LangGraph": "", "taishi-i/awesome-ChatGPT-repositories": "",
         "taishi-i/awesome-japanese-nlp-resources": "", "hanlulong/awesome-ai-for-economists": "",  # CC0
         "0xNyk/awesome-hermes-agent": "", "narrowin/awesome-generative-ui": "ui", "DasterProkio/awesome-ai-companion": "",  # CC BY 4.0
         "sandbaseai/awesome-agent-runtime": "", "ALLBOTSIO/awesome-voice-ai": "voice", "Awesome-llms-labs/awesome-llm-observability": "observability",  # MIT
         "steven2358/awesome-generative-ai": "", "georgezouq/awesome-ai-in-finance": "", "tensorchord/Awesome-LLMOps": "", "Danielskry/Awesome-RAG": "rag",
         "LLMQuant/awesome-trading-agents": "", "Sagargupta16/awesome-mcp-servers": "mcp-servers", "Puliczek/awesome-mcp-security": "security",
         "JackyST0/awesome-agent-skills": "", "jqueryscript/awesome-claude-code": "", "dangkhoasdc/awesome-vector-database": "vector-databases",
         "glincker/awesome-selfhosted-ai": "", "xpaysh/awesome-x402": "", "Yigtwxx/awesome-rag-production": "", "0xNyk/awesome-agent-cortex": "",
         "yzfly/awesome-context-engineering": "", "zackchewa/awesome-china-mcp": "mcp-servers", "Agenta-AI/awesome-ai-agent-platforms": "",
         "cuihuan/awesome-ai-gateway": "providers", "AmanPriyanshu/Awesome-AI-For-Security": "security", "Vvkmnn/awesome-ai-eval": "evaluation",
         "Sami-Uysal/awesome-open-ai-developer-tools": "", "mnemoverse/awesome-agent-memory": "memory", "anhermon/awesome-agent-observability": "observability",
         "yenanjing/awesome-model-routing": "providers", "ai-gateways/awesome-ai-gateways": "providers", "cckuailong/awesome-gpt-security": "security",
         "lobehub/awesome-rsi": "",  # CC0
         "punkpeye/awesome-mcp-servers": "mcp-servers", "wong2/awesome-mcp-servers": "mcp-servers", "soxoj/awesome-osint-mcp-servers": "mcp-servers",
         "punkpeye/awesome-mcp-devtools": "", "rafska/awesome-local-llm": "", "ottosulin/awesome-ai-security": "security", "TalEliyahu/Awesome-AI-Security": "security",
         "RiccardoBiosas/awesome-MLSecOps": "security", "ZeroPointRepo/awesome-hermes-skills": "", "sihyeong/Awesome-LLM-Inference-Engine": "local-inference",
         "NeuraLiying/Awesome-Agent-Harnesses": "harness",  # MIT
         "hashgraph-online/awesome-ai-plugins": "", "rohitg00/awesome-claude-code-toolkit": "", "ccplugins/awesome-claude-code-plugins": "",
         "InftyAI/Awesome-LLMOps": "", "Sri-Krishna-V/awesome-adk-agents": "", "spring-ai-community/awesome-spring-ai": ""}  # Apache-2.0
ATLAS = RAW + "erson/orchestration-atlas/HEAD/data/projects.csv"  # MIT
PI = "https://huggingface.co/datasets/kth8/pi-dev-plugins/resolve/main/dataset.jsonl"
BUZZ = "https://huggingface.co/datasets/aitoolbuzz/ai-tools-database-25k-aitoolbuzz/resolve/main/ai_tools_database_25k_aitoolbuzz.csv"
NEWER = "hf://datasets/ossinsight/github-repos/github_repos/github_repos-{}.parquet"  # the last of 29 hold what was made after the GitHub metadata
ARTICLES = "hf://datasets/Lassko/openalex-ai-articles/data/works/*.parquet"
OTHER_FIELDS = "(?i)quantum|solar|photovolt|cryptograph|wireless|chaos"  # OpenAlex files these under AI
ACL = "hf://datasets/KRLabsOrg/acl-anthology-md/metadata/*.parquet"
INTELLORO = "https://huggingface.co/datasets/sultan57/ai-tools-and-agents/resolve/main/intelloro-data.jsonl"
FASTGPU = "hf://datasets/fastgpu/cloud-gpu-prices/gpu-prices-current.csv"
PYPI = "hf://datasets/semvec/pypi-packages/packages_data/*.parquet"
REVIEWED = "hf://datasets/creativityschapiro/openreview_raw/data/*.parquet"
SKILLS_SH = "https://huggingface.co/datasets/tickleliu/all-skills-from-skills-sh/resolve/main/skills.sh.jsonl"
TANOD = "https://huggingface.co/datasets/tanod/mcp-registry-servers/resolve/main/mcp-registry-servers.csv"
ABOUT_AI = r"(^| )(cs\.(AI|CL|CV|LG|MA|NE|RO)|stat\.ML)( |$)"
PRODUCTS = {"agents", "browsers", "coding-agents", "compute", "evaluation", "low-code", "memory", "observability", "orchestration", "providers", "rag", "security",
            "tooling", "ui", "vector-databases", "voice", "workflows"}
PER_REPOSITORY = 60  # a repository with thousands of entries is a copy machine or a flood
Out = tuple[str, str, int, str, str, str | None, str, tuple[str | None, ...]]

db = duckdb.connect()
db.sql("INSTALL httpfs; LOAD httpfs; SET http_retries=8; SET http_timeout=120000; SET preserve_insertion_order=false")


def log(*what: object) -> None:
    print(time.strftime("%H:%M:%S"), *what, flush=True)


def rows(query: str) -> Iterator[tuple]:
    cursor = db.cursor().execute(query)
    while part := cursor.fetchmany(20_000):
        yield from part


def whole(url: str) -> str:
    """Fetch a large file with one request and say where it lies. Read piece by piece, some thousand requests, Hugging Face stops answering."""
    target = Path(tempfile.gettempdir()) / url.rpartition("/")[2]
    for turn in range(6):  # goes on where a broken transfer stopped
        if subprocess.run(["curl", "-fsSL", "-C", "-", "--retry", "5", "-A", "InterAgentProtocol-catalogue", "-o", str(target), url], check=False).returncode == 0:  # noqa: S603, S607 - fixed addresses
            log("fetched", target.name, target.stat().st_size // 10**6, "MB")
            return target.as_posix()
        time.sleep(30 * (turn + 1))
    raise RuntimeError(f"{url} cannot be fetched")


def repository(url: object) -> str:
    found = re.match(r"https?://(?:www\.)?github\.com/([\w.-]+/[\w.-]+)", str(url or ""), re.I)
    return found[1].removesuffix(".git") if found else ""


def host_of(url: object) -> str:
    return str(url or "").lower().partition("://")[2].partition("/")[0].removeprefix("www.")


class Known:
    """What our own entries and the database list already."""

    def __init__(self) -> None:
        self.ids: set[str] = set()
        self.repos: defaultdict[str, set[str]] = defaultdict(set)
        self.skills: set[tuple[str, str]] = set()
        self.plugins: set[tuple[str, str]] = set()  # maker's account and name
        self.marks: set[int] = set()
        self.titles: set[int] = set()  # of papers
        self.clouds: set[str] = set()  # "gpu at cloud"
        self.sites: set[str] = set()  # pages of products, without what follows the host

    def mark(self, kind: str, source: str, ref: str, name: str, repo: str | None) -> bool:
        """Remember an entry. False when we had it, seen from what the half-hourly runs compare too."""
        codes = {archive.key_of("mark", m) for m in ecosystem.marks({"kind": kind, "source": source, "id": ref, "name": name, "repo": repo})}
        new = not codes & self.marks
        self.marks |= codes
        return new

    def add(self, r: dict) -> bool:
        """Remember one of ours for every part of the build. False when we had it."""
        repo = repository(r["repo"]) or repository(r["site"])
        self.ids.add(f"{r['source']}|{r['id']}".lower())
        if repo:
            self.repos[r["kind"]].add(repo.lower())
            self.skills.add((repo.lower(), r["name"].lower()))
        self.sites.add(host_of(r["site"]))
        if r["kind"] == "plugins":
            self.plugins.add(((r["id"].strip("@") if r["source"] == "claude-plugins" else repo).split("/")[0].lower(), r["name"].lower()))
        return self.mark(r["kind"], r["source"], r["id"], r["name"], r["repo"] or (f"https://github.com/{repo}" if repo else None))


def own(file: Path, known: Known) -> list[Out]:
    out: list[Out] = []
    with gzip.open(file, "rt", encoding="utf-8") as lines:
        for line in lines:
            r = json.loads(line)
            known.add(r)
            if r["source"] == "docker-hub" and not image_belongs(r["name"], r["summary"] or ""):
                continue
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
    log("after the two million", len(known.skills))
    for ref, name, about in rows(f"SELECT name, skill_name, left(description, 400) FROM read_json('{whole(SKILLS_SH)}', format='newline_delimited', maximum_object_size=50000000, "
                                 "columns={name: 'VARCHAR', skill_name: 'VARCHAR', description: 'VARCHAR'})"):
        if str(ref).count("/") == 2 and (found := take("skills-sh", ref.rpartition("/")[0], ref.rpartition("/")[2], name, about)):
            rank, (kind, source, n, label, _, owner, text, _) = found
            yield rank, (kind, source, n, label, ref, owner, text, (None, f"https://github.com/{ref.rpartition('/')[0]}", None, "free"))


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
    for ref, downloads, tag, library, tags in rows(f"SELECT id, downloads, pipeline_tag, library_name, tags FROM '{HUB}models.parquet' WHERE (downloads >= 10 OR likes >= 1)"):
        if f"huggingface|{ref}".lower() in known.ids or "/" not in ref:
            continue
        marks = dict(t.split(":", 1) for t in reversed(tags or []) if ":" in t)
        base = next((t.rpartition(":")[2] for t in tags or [] if t.startswith("base_model:") and t.count(":") >= 1), "")
        what = str(tag or "").replace("-", " ").capitalize() or "Model"
        text = f"{what}{' model' if tag else ''}{f' made from {base}' if base else ''}{f', for {library}' if library else ''}."
        yield downloads or 0, ("models", "huggingface", downloads or 0, ref.partition("/")[2], ref, ref.partition("/")[0], tidy(text), (tidy(marks.get("license"), 40),))
    log("models done")
    for ref, downloads, about, tags in rows(f"SELECT id, downloads, left(description, 500), tags FROM '{HUB}datasets.parquet' WHERE (downloads >= 50 OR likes >= 1 OR (downloads >= 20 AND length(description) > 60)) AND NOT coalesce(disabled, false)"):
        if {f"huggingface-datasets|{ref}".lower(), f"huggingface|{ref}".lower()} & known.ids or "/" not in ref:
            continue
        marks = dict(t.split(":", 1) for t in reversed(tags or []) if ":" in t)
        org, _, short = ref.partition("/")
        text = tidy(re.sub(r"See the full description.*", "", str(about or ""), flags=re.S))
        yield downloads or 0, ("datasets", "huggingface-datasets", downloads or 0, short, ref, org, text if len(text) > 25 else f"Dataset published by {org} on Hugging Face.", (tidy(marks.get("license"), 40),))


def _get(url: str) -> bytes:
    """Fetch a small file. A server that is busy for a moment is asked again; a missing file is an error at once."""
    import urllib.request
    from urllib.error import HTTPError

    for turn in range(5):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "InterAgentProtocol-catalogue"}), timeout=120) as answer:  # noqa: S310 - fixed https addresses
                return answer.read()
        except OSError as exc:  # HTTPError is one too
            if turn == 4 or (isinstance(exc, HTTPError) and exc.code < 500 and exc.code != 429):
                raise
            time.sleep(10 * (turn + 1))
    raise AssertionError


def _lines(url: str) -> list[dict]:
    """A file of JSON lines of one of the smaller collections, or one document with a list of tools."""
    data = _get(url)
    text = (gzip.decompress(data) if url.endswith(".gz") else data).decode("utf-8")
    return next(v for v in json.loads(text).values() if isinstance(v, list)) if url.endswith(".json") else [json.loads(line) for line in text.split("\n") if line.strip()]


def hosted(known: Known) -> Iterator[tuple[float, Out]]:
    """Servers, skills and plugins with a line their editors wrote, so before the collections that only know the name."""
    page, per = "https://hostedmcp.org/", Counter()
    ours = set(known.repos["mcp-servers"])
    for kind, file in (("mcp-servers", "servers"), ("skills", "skills"), ("plugins", "plugins")):
        for r in sorted(_lines(f"{HOSTED}{file}.jsonl"), key=lambda r: -(r.get("stars") or 0)):
            repo, name, text = repository(r.get("repo") or r.get("marketplace_repo")), tidy(r["name"], 90), tidy(r.get("summary"))
            low, maker = repo.lower(), repo.split("/")[0]
            if not repo or len(text) < 15 or not str(r["url"]).startswith(page):
                continue
            site = f"https://github.com/{repo}"
            if kind == "mcp-servers":
                listed = f"mcp-registry|{r.get('registry_name')}".lower()
                if low in ours or listed in known.ids:
                    continue
                known.ids.add(listed)
                known.repos[kind].add(low)
            elif kind == "skills":
                name = name.rpartition(":")[2] or name
                if (low, name.lower()) in known.skills:
                    continue
                known.skills.add((low, name.lower()))
                site = archive.TREE.format(*repo.split("/"), str(r.get("path") or "").strip("/")).rstrip("/")
            else:
                if (maker.lower(), name.lower()) in known.plugins:
                    continue
                known.plugins.add((maker.lower(), name.lower()))
            per[kind, low] += 1
            if per[kind, low] <= PER_REPOSITORY:
                n, licence = r.get("stars") or 0, r.get("license")
                yield n / per[kind, low], (kind, "hostedmcp", n, name, r["url"].removeprefix(page), maker, text, (site, f"https://github.com/{repo}", None if licence == "Other" else licence, "free" if kind != "mcp-servers" else None))


def directories(known: Known) -> Iterator[tuple[float, Out]]:
    """Agents and products with a site of their own."""
    seen, per = set(), Counter()
    for r in _lines(AGENTS):
        is_ = r.get("is_known") or {}
        doors = [str(e.get("url") or "") for e in r.get("endpoints") or []]
        name, text = tidy(r["name"], 90), tidy(r.get("description"))
        # What only speaks MCP is a server, and those come from their registries.
        if (is_.get("mcp") and not (is_.get("a2a") or is_.get("x402"))) or len(text) < 25 or not doors or name.lower() in seen:
            continue
        seen.add(name.lower())
        host = next((re.match(r"https://[^/?#]+", d)[0] for d in doors if d.startswith("https://")), None)
        per[host and ".".join(host.split(".")[-2:])] += 1  # one of them has hundreds of machine-made agents
        if host and per[".".join(host.split(".")[-2:])] <= PER_REPOSITORY:
            maker = host.removeprefix("https://").removeprefix("www.")
            yield 2 * bool((r.get("is_answering") or {}).get("a2a")), ("agents", "allagents", 0, name, r["slug"], maker, text, (f"https://{host.removeprefix('https://')}/", None, None, "usage-based" if is_.get("x402") else None))
    for r in _lines(TOOLS):
        site, text = str(r.get("visitURL") or ""), tidy(r.get("description"))
        if site.startswith("https://") and len(text) > 20:
            known.sites.add(host_of(site))
            price = {"free": "free", "freemium": "freemium", "free trial": "freemium", "paid": "paid"}.get(str(r.get("pricingModel") or "").lower())
            yield 50 + 10 * (r.get("editorScore") or 0), ("tools", "tooldirectory", 0, tidy(r["name"], 90), r["url"].rpartition("/")[2], site.split("/")[2].removeprefix("www."), text, (site, None, None, price))


def plugin_index(known: Known) -> Iterator[tuple[float, Out]]:
    """Servers, skills and plugins of the AI Plugin Index that nobody else had, with the line its editors wrote."""
    page, per = "https://aipluginindex.com/", Counter()
    ours = set(known.repos["mcp-servers"])
    for r in sorted(_lines(INDEX), key=lambda r: -(r.get("stars") or 0)):
        kind = {"mcp": "mcp-servers", "skill": "skills", "plugin": "plugins"}.get(r["type"])
        repo, name, text = repository(r.get("repository")), tidy(r["name"], 90), tidy(r.get("description"))
        low, maker = repo.lower(), repo.split("/")[0]
        if not kind or not repo or len(text) < 15 or not str(r["url"]).startswith(page):
            continue
        if kind == "mcp-servers":
            if low in ours:
                continue
            known.repos[kind].add(low)
        else:
            had, one = (known.skills, (low, name.lower())) if kind == "skills" else (known.plugins, (maker.lower(), name.lower()))
            if one in had:
                continue
            had.add(one)
        per[kind, low] += 1
        if per[kind, low] <= PER_REPOSITORY:
            n, licence = r.get("stars") or 0, r.get("licence")
            site = f"https://github.com/{repo}"
            yield n / per[kind, low], (kind, "pluginindex", n, name, r["url"].removeprefix(page), maker, text, (site, site, None if licence == "NOASSERTION" else licence, "free" if kind != "mcp-servers" else None))


def answering(known: Known) -> Iterator[tuple[float, Out]]:
    """Servers of the official registry that answered when Reference Source last called, and that no other list has."""
    per: Counter[str] = Counter()
    for r in _lines(ANSWERS):
        name, host, n = str(r["name"]), str(r["host"]), r.get("tools") or 0
        if r["verdict"] not in ("healthy", "gated") or f"mcp-registry|{name}".lower() in known.ids:
            continue
        maker, _, short = name.rpartition("/")
        per[host] += 1
        if per[host] > PER_REPOSITORY or not known.mark("mcp-servers", "mcp-registry", name, name, None):
            continue
        how = f"answers with {n} tool{'s' if n != 1 else ''}" if r["verdict"] == "healthy" else "answers, and asks you to sign in"
        yield n - 10**9, ("mcp-servers", "mcp-health", 0, tidy(short, 90), name, maker, f"MCP server at {host}. It {how} (called on {r['last_probe']}).", ())


def companies(known: Known) -> Iterator[tuple[float, Out]]:
    """AI products by the companies that make them. What the text says decides about the category, else it is a tool."""
    for ref, name, site, text, listed in rows(f"SELECT presentofai_url, name, website, one_liner, listing_type FROM read_csv('{COMPANIES}', header=true, all_varchar=true)"):
        host, text = host_of(site), tidy(text).lstrip(",. ")
        if not str(site).startswith("https://") or len(text) < 25 or host in known.sites:
            continue
        known.sites.add(host)
        kind = shelving.shelf(name, text, [])
        yield 10 * (listed == "spotlight"), (kind if kind in PRODUCTS else "tools", "presentofai", 0, tidy(name, 90), ref.removeprefix("https://presentofai.com/"), host, text, (site, None, None, None))


def offers(known: Known) -> Iterator[tuple[float, Out]]:
    """One entry for every GPU at every cloud. No prices: they change within the hour."""
    for gpu, ref, vendor, memory, cloud, cloud_id, site, most, spot, here in rows(
            f"SELECT gpu_name, gpu_id, any_value(vendor), max(vram_gb), provider_name, provider_id, any_value(provider_url), max(gpu_count), bool_or(pricing = 'spot'), bool_or(in_stock) "
            f"FROM '{OFFERS}' WHERE fresh GROUP BY gpu_name, gpu_id, provider_name, provider_id ORDER BY ALL"):
        if str(site).startswith("https://"):
            text = f"Rent the {vendor} {gpu} {f'with {float(memory):g} GB ' if memory else ''}at {cloud}, {f'up to {most} in one machine' if most > 1 else 'one in a machine'}{', also as cheaper spot machines' if spot else ''}."
            known.clouds.add(_same(f"{gpu} at {cloud}"))
            yield int(here), ("compute", "united-compute", 0, f"{gpu} at {cloud}", f"{cloud_id}/{ref}", cloud, text, (site, None, None, "usage-based"))


def _same(text: str) -> str:
    return re.sub(r"(?i)nvidia|amd|geforce|[^a-z0-9]+", "", text.lower())


def more_offers(known: Known) -> Iterator[tuple[float, Out]]:
    for gpu, ref, memory, cloud, cloud_id, site, here in rows(
            f"SELECT any_value(gpu_model), gpu_slug, max(TRY_CAST(vram_gb AS DOUBLE)), any_value(provider_label), provider, min(source_url), sum(TRY_CAST(available_count AS INTEGER)) "
            f"FROM read_csv('{FASTGPU}', header=true, all_varchar=true) WHERE source_url LIKE 'https://%' GROUP BY gpu_slug, provider ORDER BY ALL"):
        if gpu and cloud and _same(f"{gpu} at {cloud}") not in known.clouds:
            text = f"Rent the {gpu} {f'with {memory:g} GB ' if memory and 'GB' not in gpu else ''}at {cloud}."
            yield int(bool(here)), ("compute", "fastgpu", 0, tidy(f"{gpu} at {cloud}", 90), f"{cloud_id}/{ref}", cloud, text, (site, None, None, "usage-based"))


def intelloro(known: Known) -> Iterator[tuple[float, Out]]:
    price = {"FREE": "free", "FREEMIUM": "freemium", "PAID": "paid", "USAGE_BASED": "usage-based"}
    for r in _lines(INTELLORO):
        site, text, page = str(r.get("website_url") or ""), tidy(r.get("tagline")), str(r.get("url") or "")
        host = host_of(site)
        if not site.startswith("https://") or len(text) < 20 or host in known.sites or not page.startswith("https://intelloro.com/"):
            continue
        known.sites.add(host)
        kind = shelving.shelf(r["name"], f"AI. {text}", [])
        yield 1, ("agents" if r.get("type") == "agent" else kind if kind in PRODUCTS else "tools", "intelloro", 0, tidy(r["name"], 90), page.removeprefix("https://intelloro.com/"),
                  tidy(r.get("companyName"), 60) or host, text, (site, None, None, price.get(str(r.get("pricing_type")))))


def packages(known: Known) -> Iterator[tuple[float, Out]]:
    """AI packages for Python that people download. Most of the half million have nothing to do with AI."""
    copied = Copies()
    for name, about, words, links, home, licence, weekly in rows(
            f"SELECT name, left(summary, 400), left(keywords, 300), project_urls, home_page, coalesce(license_expression, left(license, 60)), recent_7d_downloads FROM '{PYPI}' "
            "WHERE length(summary) >= 20 AND recent_7d_downloads >= 20 ORDER BY recent_7d_downloads DESC, name"):
        kind = shelving.shelf(name, about, [w.strip().lower().replace(" ", "-") for w in re.split(r"[,;]", words or "")])
        places = [str(link).partition(",")[2].strip() for link in links or []] + [str(home or "")]
        repo = next((r for place in places if (r := repository(place)) and not r.lower().startswith("sponsors/")), "")
        if not kind or f"pypi|{name}".lower() in known.ids or ecosystem.generated(repo.partition("/")[0], weekly) or copied(about):
            continue
        link = f"https://github.com/{repo}" if repo else None
        if known.mark(kind, ecosystem.SOURCE, f"pypi/{name}", name, link):
            yield weekly / 1000, (kind, "pypi-packages", weekly, tidy(name, 90), name, repo.partition("/")[0], tidy(about), (None, link, tidy(licence, 40) or None, "free"))


def reviewed(known: Known) -> Iterator[tuple[float, Out]]:
    """Papers discussed in the open before a conference, with their reviews."""
    for ref, name, about, authors, venue, year in rows(
            f"SELECT forum_id, any_value(forum_title), left(any_value(forum_abstract), 500), any_value(forum_authors), any_value(venue), TRY_CAST(any_value(year) AS INTEGER) FROM '{REVIEWED}' GROUP BY forum_id ORDER BY forum_id"):
        name, text = tidy(_plain(name), 200), tidy(_plain(about), 200)
        if len(name) > 12 and len(text) > 40 and year and re.fullmatch(r"[\w-]+", ref) and _title(name) not in known.titles:
            known.titles.add(_title(name))
            yield (year - 2000) * 12, ("research", "openreview", 0, name, ref, tidy(", ".join(authors or []), 60) or None, text, (None, None, None, "free"))


def tanod(known: Known) -> Iterator[tuple[float, Out]]:
    """Servers of the official MCP Registry that no other part of the build has."""
    for name, title, about, repo in rows(f"SELECT name, title, left(description, 400), repository_url FROM read_csv('{TANOD}', header=true, all_varchar=true) WHERE status = 'active' AND length(description) >= 20 ORDER BY name"):
        maker, _, short = name.rpartition("/")
        repo = repository(repo)
        link = f"https://github.com/{repo}" if repo else None
        if f"mcp-registry|{name}".lower() not in known.ids and repo.lower() not in known.repos["mcp-servers"] and known.mark("mcp-servers", "mcp-registry", name, title or short, link):
            yield 0, ("mcp-servers", "tanod", 0, tidy(title or short, 90), name, repo.partition("/")[0] or maker, tidy(about), (None, link, None, None))


def _title(text: str) -> int:
    return hash(re.sub(r"\W+", "", text.lower()))


def articles(known: Known) -> Iterator[tuple[float, Out]]:
    """Papers that are not on arXiv: at the conferences about language, then in journals. The more a paper is cited, the further up."""
    for ref, name, about, authors, venue, year in rows(f"SELECT anthology_id, title, left(abstract_raw, 500), author_string, venue, TRY_CAST(year AS INTEGER) FROM '{ACL}' WHERE bibtype IN ('article', 'inproceedings') AND anthology_id NOT LIKE '%.pdf'"):
        name, text = tidy(_plain(name), 200), tidy(_plain(about), 200)
        if len(name) > 12 and year and _title(name) not in known.titles:
            known.titles.add(_title(name))
            venue = ", ".join(venue) if isinstance(venue, list) else venue
            yield (year - 2000) * 12, ("research", "aclanthology", 0, name, ref, tidy(authors, 60) or None, text if len(text) > 40 else f"Paper of {year}{f' at {venue.upper()}' if venue else ''}.", (None, None, None, "free"))
    for doi, name, about, cited, year, open_ in rows(f"SELECT doi, title, left(abstract, 500), cited_by_count, publication_year, is_oa FROM '{ARTICLES}' WHERE doi LIKE 'https://doi.org/%' "
                                                     f"AND NOT regexp_matches(coalesce(topic_name, ''), '{OTHER_FIELDS}') AND length(abstract) > 80"):
        name = tidy(_plain(name), 200)
        if len(name) > 12 and "arxiv" not in doi.lower() and _title(name) not in known.titles:
            known.titles.add(_title(name))
            yield (year - 2000) * 12 + min(cited or 0, 600) / 4, ("research", "openalex", 0, name, doi.removeprefix("https://doi.org/"), None, tidy(_plain(about), 200), (None, None, None, "free" if open_ else None))


def _plain(text: object) -> str:
    """Without the TeX of accents, braces and mathematics: Bal\\'azs is Balázs."""
    marks = {"`": "\u0300", "'": "\u0301", "^": "\u0302", "~": "\u0303", '"': "\u0308", "c": "\u0327", "v": "\u030c", "H": "\u030b", "u": "\u0306", "=": "\u0304", ".": "\u0307", "k": "\u0328"}
    said = re.sub(r"\\([`'^~\"=.])\s*\{?\\?([A-Za-z])\}?|\\([cvHuk])\{([A-Za-z])\}", lambda m: unicodedata.normalize("NFC", (m[2] or m[4]) + marks[m[1] or m[3]]), str(text or ""))
    said = re.sub(r"\\(?:text|math|emph|bf|it|rm|tt|sc)[a-z]*\b", "", said)
    return re.sub(r"[{}$]", "", re.sub(r"\\([oOlL])\b\s?", lambda m: dict(zip("oOlL", "øØłŁ", strict=True))[m[1]], said)).replace("\\ss", "ß")


def _maker(authors: object) -> str:
    first, *others = re.split(r",\s*|\s+and\s+", re.sub(r"\s*\([^)]*\)?", "", tidy(_plain(authors), 400)))
    return tidy(first, 60) + (" and others" if others else "")


def papers(known: Known) -> Iterator[tuple[float, Out]]:
    """Papers about AI: those people liked or built upon first, then the newest."""
    code: dict[str, tuple[str, int]] = {}
    for paper, repo, n in rows(f"SELECT paper_arxiv_id, first(repo_url ORDER BY is_official DESC, mentioned_in_paper DESC, repo_url), count(DISTINCT repo_url) FROM '{PAPER_CODE}' "
                               "WHERE paper_arxiv_id IS NOT NULL AND repo_url LIKE 'https://%' GROUP BY 1"):
        code[paper] = (repo, n)
    liked: dict[str, int] = {}
    for paper, repo, n in rows(f"SELECT p.arxiv_id, p.github, coalesce(s.upvotes, 0) FROM read_json('{DAILY}/data.json') p LEFT JOIN read_json('{DAILY}-stats/data.json') s USING (arxiv_id)"):
        liked[paper] = n
        if repository(repo):
            code[paper] = (repo, code.get(paper, ("", 1))[1])
    log("papers with code", len(code), "liked", len(liked))

    seen: set[str] = set()
    file = whole(ARXIV)
    for ref, title, about, authors, licence in rows(
            f"SELECT id, title, left(abstract, 500), authors, license FROM read_json('{file}', format='newline_delimited', columns={{id: 'VARCHAR', title: 'VARCHAR', "
            f"abstract: 'VARCHAR', authors: 'VARCHAR', license: 'VARCHAR', categories: 'VARCHAR'}}) WHERE regexp_matches(categories, '{ABOUT_AI}')"):
        if ref in seen or not tidy(title):
            continue
        seen.add(ref)
        known.titles.add(_title(tidy(_plain(title), 200)))
        month = int(ref[:2]) * 12 + int(ref[2:4]) if re.match(r"\d{4}\.", ref) else 0
        repo, copies = code.get(ref, ("", 0))
        cc = re.match(r"https?://creativecommons\.org/(?:licenses|publicdomain)/([a-z-]+)/([\d.]+)", licence or "")
        yield (12 * liked.get(ref, 0) + 12 * min(copies, 200) + month,
               ("research", "arxiv", liked.get(ref, 0), tidy(_plain(title), 200), ref, _maker(authors), tidy(_plain(about), 200),
                (None, repo or None, f"CC {'0' if cc[1] == 'zero' else cc[1].upper()} {cc[2]}" if cc else None, "free")))
    Path(file).unlink()
    log("arXiv done", len(seen))
    parts = [whole(p) for p in PAPERS]
    titles: set[str] = set()
    for ref, title, about, authors, site in rows(f"SELECT paper_url, title, left(abstract, 500), authors, url_abs FROM read_parquet({parts}) WHERE arxiv_id IS NULL AND len(tasks) > 0"):
        name, text = tidy(_plain(title), 200), tidy(_plain(about), 200)
        if len(name) > 8 and len(text) > 40 and str(site).startswith("https://") and name.lower() not in titles:
            titles.add(name.lower())
            known.titles.add(_title(name))
            yield 0, ("research", "paperswithcode", 0, name, ref.rpartition("/")[2], _maker(", ".join(authors or [])), text, (site, None, None, "free"))


def github(known: Known) -> Iterator[tuple[float, Out]]:
    copied = Copies()
    for full, about, topics, stars, licence in rows(f"SELECT full_name, left(description, 600), topics, stars, license FROM '{GITHUB}' WHERE length(description) >= 20 ORDER BY stars DESC"):
        owner, _, name = str(full).partition("/")
        kind = shelving.shelf(name, about, topics)
        if kind and not ecosystem.generated(owner, stars or 0) and not copied(about) and known.mark(kind, "github-index", full, name, f"https://github.com/{full}"):
            yield stars or 0, (kind, "github-index", stars or 0, name, full, owner, tidy(about), (None, f"https://github.com/{full}", tidy(licence, 40) or None, None))


ENTRY = re.compile(r"^\s*(?:[-*+]|\|)[^\[]*\[([^\]]+)\]\((https://github\.com/[\w.-]+/[\w.-]+)/?\)(.*)$", re.M)


def entries(page: str) -> Iterator[tuple[str, str]]:
    """Repository and the line about it, from a list in Markdown: points or table rows."""
    for _, url, rest in ENTRY.findall(page):
        rest = re.sub(r"!\[[^\]]*\]\([^)]*\)|<[^>]+>|\bby \[[^\]]+\]\([^)]*\)", " ", rest)  # badges and makers
        rest = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", rest)
        said = max((c for c in rest.split("|") if not c.strip().startswith("`")), key=len, default="") if "|" in rest else rest  # the longest cell says what it is
        said = re.sub(r"\(?~?[\d.,]+k?\+? ?⭐\)?|⭐ ?~?[\d.,]*k?\+?", "", re.sub(r"[*`]", "", said))
        yield repository(url), tidy(re.sub(r"^[^\w(\"']+", "", said).strip(" -–—:|.·"))


def _page(url: str) -> str:
    return _get(url).decode("utf-8", "replace")


def lists(known: Known) -> Iterator[tuple[float, Out]]:
    """What people sorted by hand. It comes before the large indexes, because a person's category beats a guessed one."""
    import csv

    found: dict[str, tuple[str, str, str, str]] = {}

    def keep(source: str, kind: str, repo: str, text: str, topics: list[str]) -> None:
        guess = shelving.shelf(repo.partition("/")[2], text, topics)
        if len(text) > 19 and repo.count("/") == 1 and (kind or guess) and not re.search(r"(?i)awesome|course|tutorial", repo):
            found.setdefault(repo.lower(), (source, kind or guess or "", repo, text))

    for name, kind in SHELVES.items():
        for repo, text in entries(_page(STACK.format(name))):
            keep("agentstack", kind, repo, text, [])
    for name, kind in LISTS.items():
        try:
            page = _page(f"{RAW}{name}/HEAD/README.md")
        except OSError as exc:  # taken down or renamed: the others go on
            log("no list", name, exc)
            continue
        for repo, text in entries(page):
            keep("curated", kind, repo, text, [])
    for r in csv.DictReader(_page(ATLAS).splitlines()):
        if r["status"] not in ("Unavailable", "Archived"):
            keep("curated", "orchestration" if r["category"] in ("swarms", "tasks") else "", r["repo"], tidy(r["description"]), r["topics"].split(";"))
    db.execute("CREATE OR REPLACE TEMP TABLE wanted (name TEXT)")
    db.executemany("INSERT INTO wanted VALUES (?)", [(n,) for n in found])
    stars = {n: s or 0 for n, s in db.execute(f"SELECT lower(full_name), max(stars) FROM '{GITHUB}' WHERE lower(full_name) IN (SELECT name FROM wanted) GROUP BY 1").fetchall()}
    for low, (source, kind, repo, text) in found.items():
        owner, _, name = repo.partition("/")
        if known.mark(kind, source, repo, name, f"https://github.com/{repo}"):
            n = stars.get(low, 0)
            yield max(n, 20), (kind, source, n, name, repo, owner, text, (None, f"https://github.com/{repo}", None, None))


def pi(known: Known) -> Iterator[tuple[float, Out]]:
    for r in _lines(PI):
        name, text, repo = str(r["name"]), tidy(r.get("description")), repository(r.get("repo_url"))
        low = (repo.split("/")[0].lower(), name.lower())
        if len(text) < 20 or low in known.plugins:
            continue
        known.plugins.add(low)
        site = f"https://github.com/{repo}" if repo else None
        yield (r.get("downloads_monthly") or 0) / 100, ("plugins", "pi-plugins", r.get("downloads_monthly") or 0, tidy(name, 90), name, tidy(r.get("author"), 60), text, (r.get("npm_url"), site, None, "free"))


def buzz(known: Known) -> Iterator[tuple[float, Out]]:
    """Products no other directory has. The text decides about the category, else it is a tool."""
    file = whole(BUZZ)
    for name, page, site, text in rows(f"SELECT Name, Link, Website, \"Short Description\" FROM read_csv('{file}', header=true, all_varchar=true, ignore_errors=true) WHERE Status = 'OK'"):
        host, text = host_of(site), tidy(text)
        if not str(site).startswith("https://") or len(text) < 40 or "." not in host or host in known.sites or shelving._ADULT.search(f"{name} {text}") or not str(page).startswith("https://aitoolbuzz.com/"):
            continue
        known.sites.add(host)
        kind = shelving.shelf(name, f"AI. {text}", [])
        yield 0, (kind if kind in PRODUCTS else "tools", "aitoolbuzz", 0, tidy(name, 90), page.removeprefix("https://aitoolbuzz.com/"), host, text, (site, None, None, None))


def newer(known: Known) -> Iterator[tuple[float, Out]]:
    """Repositories with 3 stars made since the GitHub metadata was collected."""
    copied, files = Copies(), [NEWER.format(n) for n in (26, 27, 28)]
    for full, about, stars, licence in rows(f"SELECT repo_name, left(description, 600), stars, license FROM read_parquet({files}) WHERE stars >= 3 AND length(description) >= 20 "
                                            "AND NOT coalesce(is_fork, false) AND NOT coalesce(is_archived, false) AND NOT coalesce(is_deleted, false) ORDER BY stars DESC"):
        owner, _, name = str(full).partition("/")
        kind = None if "apimart" in f"{full} {about}".lower() else shelving.shelf(name, about, [])  # hundreds of adverts for one shop
        if kind and not ecosystem.generated(owner, stars) and not copied(about) and known.mark(kind, "ossinsight", full, name, f"https://github.com/{full}"):
            yield stars, (kind, "ossinsight", stars, name, full, owner, tidy(about), (None, f"https://github.com/{full}", tidy(licence, 40) or None, None))


def _ask(url: str) -> dict:
    """One answer of ecosyste.ms. It allows 5,000 questions an hour and says how many are left."""
    import urllib.error
    import urllib.request

    for turn in range(6):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "InterAgentProtocol-catalogue"}), timeout=60) as answer:  # noqa: S310 - fixed https addresses
                left, reset = int(answer.headers.get("x-ratelimit-remaining") or 999), int(answer.headers.get("x-ratelimit-reset") or 0)
                data = json.load(answer)
            if left < 20:
                time.sleep(min(3700, max(0, reset - time.time()) + 5))
            return data
        except urllib.error.HTTPError as exc:
            if exc.code == 404:
                return {}
            time.sleep(min(3700, max(60, int(exc.headers.get("x-ratelimit-reset") or 0) - time.time() + 5)) if exc.code == 429 else 5 * (turn + 1))
        except (OSError, ValueError):
            time.sleep(5 * (turn + 1))
    return {}


def _projects(read: set[str]) -> Iterator[dict]:
    """The repositories, the best first, and packages of every word not read yet: 6,000 of each at most, by four at a time.
    Of the broad words the newest 3,000 repositories, because the better known ones are in the GitHub index.

    A line {"word": …} follows the entries of each."""
    from concurrent.futures import ThreadPoolExecutor

    def word_(job: tuple[str, str, str]) -> list[dict]:
        kind, category, word = job
        out: list[dict] = []
        newest = not category and kind == "repositories"
        for page in range(1, 31 if newest else 61):
            data = _ask(ecosystem.address(kind, word, page, newest=newest))
            rows, n = ecosystem.read(kind, category, data) if category else shelving.read(kind, data)
            out += rows
            if n < ecosystem.PER_PAGE:
                break
        return [*out, {"word": f"{kind}:{word}" if category else f"wide {kind}:{word}"}]

    with ThreadPoolExecutor(4) as four:
        jobs = [(kind, category, w) for kind in ecosystem.MAKERS for category, w in ecosystem.places() if f"{kind}:{w}" not in read]
        jobs += [(kind, "", w) for kind, w in shelving.wide() if f"wide {kind}:{w}" not in read]
        for i, some in enumerate(four.map(word_, jobs)):  # in this order, so that the narrowest category gets an entry
            if i % 40 == 0:
                log("words", i, "of", len(jobs))
            yield from some


class Copies:
    """The same text under many accounts is copying. Two of them stay, the best known, because those come first."""

    def __init__(self) -> None:
        self.seen: Counter[int] = Counter()

    def __call__(self, text: str) -> bool:
        code = hash(re.sub(r"\W+", " ", text.lower())[:120])
        self.seen[code] += 1
        return self.seen[code] > 2


def projects(known: Known) -> Iterator[tuple[float, Out]]:
    kept, every = Path("projects.jsonl.gz"), []
    if kept.exists():  # read a few days ago: there is no need to ask for all of it again
        with gzip.open(kept, "rt", encoding="utf-8") as lines:
            every = [json.loads(line) for line in lines]
    read = {r["word"] for r in every if "word" in r}
    if every and not read:  # the first build did not say which words it had read
        more = {w for some in ecosystem.MORE.values() for w in some.split()}
        read = {f"{kind}:{w}" for kind in ecosystem.MAKERS for _, w in ecosystem.places() if w not in more}
        every += [{"word": w} for w in sorted(read)]
    every += _projects(read)
    with gzip.open(kept, "wt", encoding="utf-8") as out:
        out.writelines(json.dumps(r, ensure_ascii=False) + "\n" for r in every)
    log("projects read", len(every))
    copied = Copies()
    for r in sorted((r for r in every if "word" not in r), key=lambda r: -max(r["count"], r.get("rank", 0))):
        if ecosystem.generated(str(r["publisher"] or ""), r["count"]) or copied(r["summary"]):
            continue
        if known.mark(r["kind"], r["source"], r["id"], r["name"], r["repo"]):
            yield max(r["count"], r.get("rank", 0)), row_of(r)


def row_of(r: dict) -> Out:
    return r["kind"], ecosystem.SOURCE, r["count"], r["name"], r["id"], r["publisher"] or "", tidy(r["summary"]), (r["site"], r["repo"], r["license"])


def lately(file: Path, known: Known) -> tuple[list[tuple[float, Out]], str]:
    """What the half-hourly runs found, and when the last of it was found."""
    out, last = [], ""
    if file.exists():
        with gzip.open(file, "rt", encoding="utf-8") as lines:
            for r in map(json.loads, lines):
                last = max(last, r["at"])
                if known.add(r):
                    out.append((r["count"], row_of(r) if r["source"] == ecosystem.SOURCE else (
                        r["kind"], archive.OWN, r["count"], r["name"], f"{r['source']}|{r['id']}", r["publisher"], r["summary"],
                        (r["site"], r["repo"], r["source"], r["id"], r["license"], r["pricing"]))))
    return out, last


def remember(known: Known, row: Out) -> None:
    kind, source, _, name, ref, _, _, more = row
    repo = "/".join(ref.split("/")[:2]) if source in ("gitskills", "skills-2m", "skills-sh") else more[0] if source == "mcptoplist" else (more[0] or ref.partition("#")[0]) if source == "plugins-atlas" else repository(more[1]) if source in ("hostedmcp", "pluginindex") else ""
    known.mark(kind, "mcp-registry" if source == "mcptoplist" else source, ref, name, f"https://github.com/{repo}" if repo else None)


def main(export: Path, target: Path) -> None:
    known = Known()
    mine = own(export, known)
    log("own", len(mine))
    begun = datetime.now(UTC).isoformat(timespec="seconds")
    found: defaultdict[str, list[tuple[float, Out]]] = defaultdict(list)
    late, folded = lately(export.with_name("fresh.jsonl.gz"), known)
    mine += [row for _, row in late if row[1] == archive.OWN]
    for rank, row in late:
        if row[1] != archive.OWN:
            found[row[0]].append((rank, row))
    log("found lately", len(late), folded)
    for part in (hosted, plugin_index, servers, answering, hub, plugins, lists, projects, github, newer, packages, tanod, pi, directories, companies, intelloro, buzz, offers, more_offers, papers, articles, reviewed, skills):
        n = 0
        for rank, row in part(known):
            found[row[0]].append((rank, row))
            if part not in (lists, projects, github, newer, packages, tanod, answering):
                remember(known, row)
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

    said = {"built": begun, "folded": folded}
    print(json.dumps(archive.write(target, ordered(), said), indent=1), target.stat().st_size // 10**6, "MB")
    target.with_name("known.bin.gz").write_bytes(gzip.compress(array("Q", sorted(known.marks)).tobytes(), 1))
    target.with_name("built.json").write_text(json.dumps(said), "utf-8")


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]))
