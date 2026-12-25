"""Add-ons for programs people already use, stores of self-hosted apps, benchmark collections, datasets that research cites,
and two long curated lists.

All of them are public files or documented APIs that answer without a key and whose robots.txt allows reading. General stores hold
mostly other things, so only what says it is about AI is kept. Left out: LLM Gateway and Kilo (robots.txt), Greasy Fork (refuses
programs), Blender, Godot, CapRover, Flow Launcher and Kestra's plugins (almost nothing about AI), and lists without a licence.
"""

from __future__ import annotations

import asyncio
import re
from collections.abc import Callable
from typing import Any

import httpx
import yaml

from app.catalogue.live import Feed, SourceUnavailable, _json, _rows
from app.catalogue.live_extra import _moment, _yaml_file
from app.catalogue.live_more import RAW, Row, _curated, _decent, _published, _tags, about_ai, map_curated
from app.catalogue.live_registries import FILE_SECONDS, Rows, _all_at_once, _licence, _link, _plain, _record, _repo, _slice, _text, _walk, _when


# ----------------------------------------------------------------- add-ons --
def slim_zotero(data: Any) -> list[Row]:
    out = []
    for p in _rows(data):
        english = (p.get("aiSummary") or {}).get("en")
        about = p.get("description") or english
        if p.get("repo") and p.get("name") and about_ai(p["name"], f"{about} {english or ''}"):
            latest = (p.get("releases") or [{}])[0]
            out.append({"id": p["repo"], "name": p["name"], "description": _text(about), "repo": f"https://github.com/{p['repo']}", "maker": (p.get("author") or {}).get("name"),
                        "stars": p.get("stars"), "version": latest.get("xpiVersion"), "at": latest.get("releaseDate"), "tags": p.get("tags")})
    return out


def slim_ulauncher(data: Any) -> list[Row]:
    return [{"id": p["ProjectPath"], "name": p["Name"], "description": _text(p.get("Description")), "repo": p.get("GithubUrl"), "maker": p.get("DeveloperName"),
             "stars": p.get("GithubStars"), "at": (p.get("CreatedAt") or {}).get("$date")}
            for p in _rows(data, "data") if p.get("ProjectPath") and p.get("Published") and about_ai(p.get("Name"), p.get("Description"))]


def slim_jenkins(data: Any) -> list[Row]:
    return [{"id": p["name"], "name": p.get("title") or p["name"], "description": _plain(p.get("excerpt")), "repo": p.get("scm"), "site": f"https://plugins.jenkins.io/{p['name']}/",
             "maker": ", ".join(d["name"] for d in (p.get("developers") or [])[:3] if d.get("name")), "version": p.get("version"), "at": p.get("releaseTimestamp"), "tags": p.get("labels")}
            for p in ((data or {}).get("plugins") or {}).values() if p.get("name") and about_ai(p.get("title"), _plain(p.get("excerpt")))]


def slim_grafana(data: Any) -> list[Row]:
    return [{"id": p["slug"], "name": p.get("name"), "description": _text(p.get("description")), "repo": p.get("url"), "site": f"https://grafana.com/grafana/plugins/{p['slug']}/",
             "maker": p.get("orgName"), "stars": p.get("downloads"), "version": p.get("version"), "at": p.get("createdAt"), "tags": p.get("keywords")}
            for p in _rows(data, "items") if p.get("slug") and p.get("status") == "active" and about_ai(p.get("name"), f"{p.get('description')} {' '.join(p.get('keywords') or [])}")]


def slim_sublime(data: Any) -> list[Row]:
    out, seen = [], set()
    for p in (p for rows in ((data or {}).get("packages_cache") or {}).values() for p in rows):
        name, about = p.get("name"), _text(p.get("description"))
        if not name or name in seen or "wordpress codex" in about.lower() or not about_ai(name, f"{about} {' '.join(p.get('labels') or [])}"):
            continue
        seen.add(name)
        latest = (p.get("releases") or [{}])[0]
        out.append({"id": name, "name": name, "description": about, "repo": p.get("homepage"), "site": f"https://packagecontrol.io/packages/{name.replace(' ', '%20')}",
                    "maker": ", ".join((p.get("authors") or [])[:3]), "version": latest.get("version"), "at": str(latest.get("date") or "")[:10], "tags": p.get("labels")})
    return out


def _addon(source: str, host: str, *words: str) -> Callable[[Row, str], Row | None]:
    """The listing of an add-on. ``host`` names the program it plugs into."""
    def make(p: Row, category: str) -> Row | None:
        page = p.get("site") or _link(p.get("repo"))
        if not page or len(p.get("description") or "") < 20:
            return None
        return _record(source, str(p["id"]), p["name"], category, page, website_url=page, repo_url=_repo(p.get("repo")), summary=p["description"],
                       publisher=_text(p.get("maker"), 100) or None, version=p.get("version"), popularity=int(p.get("stars") or 0), released_at=_when(p.get("at")),
                       pricing="free", attributes={"host": ["other"]}, tags=_tags(host, *words, *(p.get("tags") or [])))
    return make


# ---------------------------------------------------------- apps to install --
def slim_dokploy(data: Any) -> list[Row]:
    return [{"id": a["id"], "name": a.get("name"), "description": _text(a.get("description")), "links": a.get("links") or {}, "tags": a.get("tags")}
            for a in _rows(data) if a.get("id") and ("ai" in (a.get("tags") or []) or about_ai(a.get("name"), a.get("description")))]


def map_dokploy(a: Row, category: str) -> Row | None:
    links = a["links"]
    page = _link(links.get("website")) or _link(links.get("github"))
    if not page or len(a["description"]) < 25:
        return None
    return _record("dokploy", a["id"], a["name"], category, "https://templates.dokploy.com", website_url=page, repo_url=_repo(links.get("github")), docs_url=_link(links.get("docs")),
                   summary=a["description"], attributes={"self_hostable": True}, tags=_tags("self-hosted", *(a.get("tags") or [])))


def slim_portainer(data: Any) -> list[Row]:
    out, seen = [], set()
    for t in _rows(data, "templates"):
        name, about = str(t.get("title") or ""), _text(_plain(t.get("description")))
        if name and name.lower() not in seen and about_ai(name, about):
            seen.add(name.lower())
            code = re.search(r"https://github\.com/[\w.-]+/[\w.-]+", about)
            out.append({"id": t.get("name") or name, "name": name, "description": re.sub(r"\s*Source: https?://\S+", "", about), "code": code and code[0].rstrip("."),
                        "tags": t.get("categories")})
    return out


def map_portainer(t: Row, category: str) -> Row | None:
    page = t.get("code")
    return _record("portainer-templates", str(t["id"]).lower(), t["name"], category, "https://github.com/Lissy93/portainer-templates", website_url=page, repo_url=_repo(t.get("code")),
                   summary=t["description"], attributes={"self_hostable": True}, tags=_tags("self-hosted", "docker", *(t.get("tags") or []))) if page and len(t["description"]) >= 25 else None


_VARIANT = re.compile(r"-(bin|git|appimage|electron|cuda|rocm|vulkan|cpu|nvidia|openvino|opencl|desktop-bin|cuda-bin|stable|beta|nightly|latest|debug|docs?|patched|system)$")


def _aur(words: list[str], category: str) -> Feed:
    """Arch Linux user packages. One program often has a package per way to build it: only the first of them is kept."""
    async def fetch(client: httpx.AsyncClient, word: str, q: str, page: int) -> Rows:
        data, _ = await _json(client, "AUR", f"https://aur.archlinux.org/rpc/v5/search/{q or word}", {})
        best: dict[str, Row] = {}
        for p in sorted(_rows(data, "results"), key=lambda p: (-(p.get("NumVotes") or 0), len(str(p.get("Name"))))):
            best.setdefault(stem(str(p.get("Name"))), p)
        return [_decent(map_aur)(p, category) for p in best.values()], False
    return _walk("AUR", "aur.archlinux.org", words, fetch)


def stem(name: str) -> str:
    while (short := _VARIANT.sub("", name)) != name:
        name = short
    return name


def map_aur(p: Row, category: str) -> Row | None:
    name, about, site = str(p.get("Name") or ""), _text(p.get("Description")), _link(p.get("URL"))
    if not name or not site or p.get("OutOfDate") or len(about) < 25 or not about_ai(name, about):
        return None
    short = stem(name)
    return _record("aur", short, short, category, f"https://aur.archlinux.org/packages/{name}", website_url=site, repo_url=_repo(site), summary=about,
                   version=str(p.get("Version") or "")[:60] or None, popularity=int(p.get("NumVotes") or 0), pricing="free", released_at=_moment(p.get("FirstSubmitted")),
                   install=f"yay -S {name}", tags=_tags("linux", "arch linux"))


# ------------------------------------------------- libraries and components --
def slim_shadcn(data: Any) -> list[Row]:
    return [{"id": r["name"], "name": str(r["name"]).lstrip("@"), "description": _text(r.get("description")), "site": r.get("homepage")}
            for r in _rows(data) if r.get("name") and about_ai(str(r["name"]).lstrip("@"), r.get("description"))]


def map_shadcn(r: Row, category: str) -> Row | None:
    page = _link(r.get("site"))
    return _record("shadcn-registries", r["id"], r["name"], category, "https://ui.shadcn.com/docs/directory", website_url=page, summary=r["description"],
                   repo_url=_repo(page), install=f"npx shadcn add {r['id']}/<component>", attributes={"languages": ["typescript"]},
                   tags=_tags("react", "components", "shadcn")) if page and len(r["description"]) >= 25 else None


def _pubdev(words: list[str], category: str) -> Feed:
    """Dart and Flutter packages. The search gives names, so each package is asked for its description."""
    async def fetch(client: httpx.AsyncClient, word: str, q: str, page: int) -> Rows:
        data, _ = await _json(client, "pub.dev", "https://pub.dev/api/search", {"q": f"{word} {q}".strip(), "page": page + 1})
        names = [str(p["package"]) for p in _rows(data, "packages") if p.get("package")]

        async def one(name: str) -> Row | None:
            try:
                return (await _json(client, "pub.dev", f"https://pub.dev/api/packages/{name}", {}))[0]
            except SourceUnavailable:
                return None
        got = await asyncio.gather(*(one(n) for n in names))
        return [_decent(map_pubdev)(p, category) for p in got if p], bool(data.get("next")) and page < 14
    return _walk("pub.dev", "pub.dev", words, fetch)


def map_pubdev(p: Row, category: str) -> Row | None:
    latest = p.get("latest") or {}
    spec = latest.get("pubspec") or {}
    name, about = p.get("name"), _text(spec.get("description"))
    if not name or p.get("isDiscontinued") or len(about) < 25 or not about_ai(name, f"{about} {' '.join(map(str, spec.get('topics') or []))}"):
        return None
    page, code = f"https://pub.dev/packages/{name}", str(spec.get("repository") or spec.get("homepage") or "")
    return _record("pub-dev", name, name, category, page, website_url=page, summary=about, version=latest.get("version"), released_at=_when(latest.get("published")),
                   repo_url=_repo(code) if re.fullmatch(r"https://github\.com/[^/]+/[^/]+/?", code) else None, pricing="free", install=f"dart pub add {name}",
                   attributes={"registry": ["other"], "languages": ["other"]}, tags=_tags("dart", "flutter", *(spec.get("topics") or [])))


def slim_windmill(data: Any) -> list[Row]:
    return [{**{k: a.get(k) for k in ("ask_id", "app", "kind", "views")}, "name": _text(a.get("summary"), 150), "description": _text(_plain(a.get("description")))}
            for a in _rows(data, "asks") if a.get("approved") and a.get("ask_id") and about_ai(f"{a.get('app')} {a.get('summary')}", a.get("description"))]


def map_windmill(a: Row, category: str) -> Row | None:
    about, app = a["description"], str(a.get("app") or "")
    if len(about) < 25 or not a["name"]:
        return None
    page = f"https://hub.windmill.dev/{a.get('kind') or 'script'}s/{app}/{a['ask_id']}" if a.get("kind") != "flow" else f"https://hub.windmill.dev/flows/{a['ask_id']}"
    title = a["name"] if app.lower() in a["name"].lower() or not app else f"{app.replace('_', ' ').capitalize()}: {a['name']}"
    return _record("windmill", str(a["ask_id"]), title, category, page, website_url=page, summary=re.sub(r"\s*\[?See the d(ocs|ocumentation).*$", "", about, flags=re.I) or about,
                   popularity=int(a.get("views") or 0), pricing="free", tags=_tags("windmill", app.replace("_", " ")))


def slim_ovos(data: Any) -> list[Row]:
    return [{"id": s["skill_id"], "name": s.get("name"), "description": _text(s.get("description")), "repo": s.get("source"), "package": s.get("package_name"),
             "say": s.get("examples"), "tags": s.get("tags")} for s in _rows(data, "items") if s.get("skill_id")]


def map_ovos(s: Row, category: str) -> Row | None:
    page = _link(s.get("repo"))
    if not page or len(s["description"]) < 25:
        return None
    say = next((str(x) for x in s.get("say") or [] if x), "")
    return _record("open-voice-os", s["id"], s["name"], category, "https://openvoiceos.github.io/OVOS-skills-store/", website_url=page, repo_url=_repo(page), publisher="OpenVoiceOS",
                   summary=f"{s['description'].rstrip('.')}. A skill for the Open Voice OS assistant." + (f" Say: “{_text(say, 80)}”" if say else ""),
                   install=f"pip install {s['package']}" if s.get("package") else None, pricing="free", tags=_tags("voice assistant", *(s.get("tags") or [])))


# ------------------------------------------------------------------- models --
def slim_onnx(data: Any) -> list[Row]:
    """One entry per model: the file has one for every version of the format."""
    out: dict[str, Row] = {}
    for m in _rows(data):
        path = str(m.get("model_path") or "")
        folder = path.split("/model/")[0]
        if m.get("model") and "/model/" in path:
            out.setdefault(folder, {"id": folder, "name": m["model"], "description": "", "tags": (m.get("metadata") or {}).get("tags") or []})
    return list(out.values())


ONNX_KINDS = {"vision": ("vision", ["image"]), "text": (None, ["text"]), "audio": (None, ["audio"]), "speech": ("stt", ["speech"]), "generative ai": (None, ["text"])}


def map_onnx(m: Row, category: str) -> Row | None:
    parts = m["id"].split("/")
    kind, job = parts[1].replace("_", " ") if len(parts) > 2 else "", parts[2].replace("_", " ") if len(parts) > 3 else ""
    task, modes = ONNX_KINDS.get(kind, (None, ["text"]))
    page = f"https://github.com/onnx/models/tree/main/{m['id']}"
    return _record("onnx-models", m["id"], m["name"], category, page, website_url=page, publisher="ONNX Model Zoo", license="apache-2.0", pricing="free",
                   summary=f"Ready-to-run ONNX model for {job or kind or 'machine learning'}, from the ONNX Model Zoo.",
                   subcategories=["Domain-specific"], attributes={"availability": ["open-weight"], "modalities": modes, **({"tasks": [task]} if task else {})},
                   tags=_tags("onnx", kind, job, *m["tags"]))


def slim_monai(data: Any) -> list[Row]:
    """One entry per model, with the newest of its versions."""
    out: dict[str, Row] = {}
    for key in (data or {}):
        name, _, version = str(key).rpartition("_v")
        if name and not name.endswith("template"):
            out[name] = {"id": name, "name": name.replace("_", " "), "description": "", "version": version}
    return list(out.values())


def map_monai(m: Row, category: str) -> Row | None:
    page = f"https://github.com/Project-MONAI/model-zoo/tree/dev/models/{m['id']}"
    return _record("monai", m["id"], m["name"][:1].upper() + m["name"][1:], category, page, website_url=page, publisher="Project MONAI", version=m["version"], pricing="free",
                   summary=f"Medical imaging model for {m['name']}, from the MONAI Model Zoo. For research, not for diagnosis.", subcategories=["Domain-specific"],
                   attributes={"availability": ["open-weight"], "modalities": ["image"], "tasks": ["vision"]}, tags=_tags("medical imaging", "health", "pytorch"))


# --------------------------------------------------------------- benchmarks --
def slim_harbor(data: Any) -> list[Row]:
    out: dict[str, Row] = {}
    for d in _rows(data):
        if d.get("name") and d["name"] != "hello-world":
            out[d["name"]] = {"id": d["name"], "name": d["name"], "description": _text(d.get("description")), "version": d.get("version"), "tasks": len(d.get("tasks") or [])}
    return list(out.values())


def map_harbor(d: Row, category: str) -> Row | None:
    if len(d["description"]) < 25:
        return None
    page = "https://github.com/laude-institute/harbor/blob/main/registry.json"
    return _record("harbor", d["id"], d["name"].replace("_", " "), category, page, website_url="https://harborframework.com", summary=d["description"], version=str(d.get("version") or "") or None,
                   subcategories=["Agent evaluations"], pricing="free", tags=_tags("benchmark", "agents", f"{d['tasks']} tasks" if d["tasks"] else None))


def slim_opencompass(text: str) -> list[Row]:
    out = []
    for entry in yaml.safe_load(text) or []:
        for key, d in (entry or {}).items():
            if isinstance(d, dict) and d.get("name"):
                out.append({"id": key, "name": str(d["name"]), "description": "", "group": _text(d.get("category"), 60), "paper": _link(d.get("paper"))})
    return out


def map_opencompass(d: Row, category: str) -> Row | None:
    page = "https://github.com/open-compass/opencompass/blob/main/dataset-index.yml"
    group = d["group"]
    shelf = "Coding benchmarks" if re.search(r"code|coding|program", group, re.I) else "Reasoning" if re.search(r"reason|math", group, re.I) else "Model benchmarks"
    return _record("opencompass", d["id"], d["name"], category, page, website_url=d.get("paper") or page, docs_url=d.get("paper"), subcategories=[shelf], pricing="free",
                   summary=f"Benchmark for language models{f': {group.lower()}' if group else ''}. OpenCompass can run it.", tags=_tags("benchmark", group))


# ----------------------------------------------------------------- datasets --
CITED = {"10.34740": ("Kaggle", "kaggle"), "10.24432": ("the UCI Machine Learning Repository", "uci"), "10.18112": ("OpenNeuro", "openneuro"),
         "10.7937": ("The Cancer Imaging Archive", "cancer-imaging")}


def _cited(prefixes: list[str], category: str) -> Feed:
    """Datasets that research papers cite, most cited first. The full lists are ten thousands of entries without a word about them."""
    async def fetch(client: httpx.AsyncClient, prefix: str, q: str, page: int) -> Rows:
        data, _ = await _json(client, "DataCite", "https://api.datacite.org/dois", {
            "prefix": prefix, "resource-type-id": "dataset", "sort": "-citation-count", "page[size]": 100, "page[number]": page + 1,
            "query": " AND ".join(["citationCount:[1 TO *]", *([f"titles.title:({q})"] if re.fullmatch(r"[\w -]+", q) else [])]),
            "fields[dois]": "doi,titles,url,creators,subjects,rightsList,descriptions,citationCount,created"})
        return [map_cited(x, category) for x in _rows(data, "data")], page + 1 < min(20, int((data.get("meta") or {}).get("totalPages") or 0))
    return _walk("Cited datasets", "api.datacite.org", prefixes, fetch)


def map_cited(x: Row, category: str) -> Row | None:
    a = x.get("attributes") or {}
    doi, title = str(a.get("doi") or "").lower(), _text(next((t.get("title") for t in a.get("titles") or [] if t.get("title")), ""), 200)
    where, source = CITED.get(doi.split("/")[0], (None, None))
    page, times = _link(a.get("url")), int(a.get("citationCount") or 0)
    if not where or not title or not page or not times:
        return None
    about = _text(next((d.get("description") for d in a.get("descriptions") or [] if d.get("description")), ""))
    people = [c["name"] for c in a.get("creators") or [] if isinstance(c, dict) and c.get("name")]
    return _record(source, re.sub(r"\.v\d+(\.\d+)*$", "", doi), title, category, f"https://doi.org/{doi}", website_url=page, publisher="; ".join(people[:3])[:200] or None,
                   summary=about if len(about) >= 40 else f"{title}: a dataset on {where}, cited by {times} research {'work' if times == 1 else 'works'}.",
                   license=_licence(next((r.get("rightsIdentifier") for r in a.get("rightsList") or [] if r.get("rightsIdentifier")), None)), popularity=times,
                   released_at=_when(a.get("created")), pricing="free", tags=_tags("cited in research", *(["health"] if source in ("openneuro", "cancer-imaging") else []),
                                                                                   *(s.get("subject") for s in a.get("subjects") or [])))


# ----------------------------------------------------------- curated lists --
BEST_OF: dict[str, str] = {**dict.fromkeys(("ml-frameworks", "nlp", "image", "graph", "geospatial-data", "financial-data", "time-series-data", "medical-data", "tabular", "distributed-ml",
                                           "hyperopt", "reinforcement-learning", "recommender-systems", "privacy-ml", "ml-experiments", "model-serialisation", "interpretability",
                                           "gpu-utilities", "tensorflow-utils", "jax-utils", "sklearn-utils", "pytorch-utils", "probabilistics", "adversarial"), "tooling"),
                           "audio": "voice", "ocr": "rag", "nn-search": "vector-databases"}


def slim_best_of(text: str) -> list[Row]:
    data = yaml.safe_load(text) or {}
    titles = {c["category"]: (c.get("title"), c.get("subtitle")) for c in data.get("categories") or [] if c.get("category")}
    out = []
    for p in data.get("projects") or []:
        kind = p.get("category")
        if p.get("name") and p.get("github_id") and kind in BEST_OF:
            title, about = titles.get(kind) or (kind, "")
            out.append({"id": p["github_id"], "name": p["name"], "description": "", "place": BEST_OF[kind], "kind": title, "about": about, "pypi": p.get("pypi_id"), "docs": p.get("docs_url")})
    return out


def _best_of(words: list[str], category: str) -> Feed:
    async def fetch(client: httpx.AsyncClient, _: str, q: str, page: int) -> Rows:
        rows = await _all_at_once(client, "Best of ML", f"{RAW}/lukasmasuch/best-of-ml-python/main/projects.yaml", slim_best_of, FILE_SECONDS, text=True)
        rows, more = _slice([r for r in rows if category in ("", r["place"])], q, page)
        return [map_best_of(x, x["place"]) for x in rows], more
    return _walk("Best of ML", "raw.githubusercontent.com", words, fetch)


def map_best_of(p: Row, category: str) -> Row | None:
    url = f"https://github.com/{p['id']}"
    return _record("best-of-ml", str(p["id"]).lower(), p["name"], category, "https://github.com/lukasmasuch/best-of-ml-python", website_url=url, repo_url=url, docs_url=_link(p.get("docs")),
                   summary=f"Open-source Python project, listed under {p['kind']} in the ranked list “best of ML Python”.", publisher=str(p["id"]).split("/")[0], pricing="free",
                   package={"pypi": p["pypi"]} if p.get("pypi") else {}, install=f"pip install {p['pypi']}" if p.get("pypi") else None, tags=_tags("python", "machine learning", p["kind"]))


# "language > field" in the machine learning list; the field decides.
FIELDS = {**dict.fromkeys(("general-purpose machine learning", "natural language processing", "computer vision", "neural networks", "reinforcement learning", "deep learning",
                           "spiking neural networks", "federated learning", "neurosymbolic ai", "gesture detection", "tensor kernel"), "tooling"), "speech recognition": "voice"}
PRODUCTION = {**dict.fromkeys(("deployment and serving", "computation and communication optimisation", "industry strength natural language processing", "industry strength reinforcement learning",
                               "model training and orchestration", "automl", "data annotation and synthesis", "explainability and fairness", "model, data and experiment management",
                               "industry strength computer vision", "model storage optimisation", "industry strength robotics", "industry-strength anomaly detection",
                               "industry strength recommender system", "feature store"), "tooling"),
              "evaluation and monitoring": "evaluation", "privacy and safety": "security", "industry strength information retrieval": "rag"}
LISTS = {"josephmisiti/awesome-machine-learning": "HEAD", "EthicalML/awesome-production-machine-learning": "HEAD"}


def place(e: Row) -> str | None:
    if e["list"].startswith("josephmisiti"):
        return FIELDS.get(e["under"]) if "deprecated" not in f"{e['name']} {e['description']}".lower() else None
    return PRODUCTION.get(e["under"])


# ------------------------------------------------------------------- wiring --
MAKERS: dict[str, Callable[[list[str], str], Feed]] = {
    "zotero": _published("Zotero", f"{RAW}/syt2/zotero-addons-scraper/publish/addon_infos.json", slim_zotero, _addon("zotero", "zotero", "research")),
    "ulauncher": _published("Ulauncher", "https://ext-api.ulauncher.io/extensions", slim_ulauncher, _addon("ulauncher", "ulauncher", "linux")),
    "jenkins": _published("Jenkins", "https://updates.jenkins.io/current/update-center.actual.json", slim_jenkins, _addon("jenkins", "jenkins", "ci/cd")),
    "grafana": _published("Grafana", "https://grafana.com/api/plugins", slim_grafana, _addon("grafana", "grafana", "dashboards")),
    "sublime": _published("Package Control", "https://packagecontrol.io/channel_v3.json", slim_sublime, _addon("sublime-text", "sublime text", "editor")),
    "dokploy": _published("Dokploy", "https://templates.dokploy.com/meta.json", slim_dokploy, map_dokploy),
    "portainer": _published("Portainer templates", f"{RAW}/Lissy93/portainer-templates/main/templates.json", slim_portainer, map_portainer),
    "aur": _aur, "pubdev": _pubdev, "cited": _cited, "bestofml": _best_of,
    "shadcn": _published("shadcn registries", "https://ui.shadcn.com/r/registries.json", slim_shadcn, map_shadcn),
    "windmill": _published("Windmill Hub", "https://hub.windmill.dev/searchData?approved=true", slim_windmill, map_windmill),
    "ovos": _published("Open Voice OS", "https://openvoiceos.github.io/OVOS-skills-store/skills.json", slim_ovos, map_ovos),
    "onnx": _published("ONNX Model Zoo", f"{RAW}/onnx/models/main/ONNX_HUB_MANIFEST.json", slim_onnx, map_onnx),
    "monai": _published("MONAI", f"{RAW}/Project-MONAI/model-zoo/dev/models/model_info.json", slim_monai, map_monai),
    "harbor": _published("Harbor", f"{RAW}/laude-institute/harbor/main/registry.json", slim_harbor, map_harbor),
    "opencompass": _yaml_file("OpenCompass", f"{RAW}/open-compass/opencompass/main/dataset-index.yml", slim_opencompass, map_opencompass),
    "mllists": _curated("Machine learning lists", LISTS, place, map_curated),
}
LOOKUPS: dict[str, dict[str, list[str]]] = {
    "plugins": {"zotero": [""], "ulauncher": [""], "jenkins": [""], "grafana": [""], "sublime": [""]},
    "tools": {"dokploy": [""], "portainer": [""], "aur": ["llm", "chatgpt", "openai", "claude", "ollama", "whisper", "gemini", "mcp", "stable-diffusion", "text-to-speech", "ai-"]},
    "ui": {"shadcn": [""]},
    "sdks": {"pubdev": ["openai", "llm", "chatgpt", "gemini", "mcp", "ollama", "claude", "tflite", "machine learning", "speech recognition"]},
    "integrations": {"windmill": [""]},
    "voice": {"ovos": [""]},
    "models": {"onnx": [""], "monai": [""]},
    "evaluation": {"harbor": [""], "opencompass": [""]},
    "datasets": {"cited": list(CITED)},
}
MIXED = {"mllists": sorted({*FIELDS.values(), *PRODUCTION.values()}), "bestofml": sorted(set(BEST_OF.values()))}
for _key, _categories in MIXED.items():
    for _category in _categories:
        LOOKUPS.setdefault(_category, {})[_key] = [""]
# Files of several megabytes, and an index that takes half a minute to answer: read in the background only.
BACKGROUND = {"jenkins", "sublime", "harbor", "windmill", "cited"}
