"""Reading each source. Every reader returns plain records and changes no score: the only conversion is showing a
fraction such as 0.874 as 87.4 %, which is the same number.

Record kinds: ``result`` (a score inside a track), ``meta`` (what a source says about a model) and ``speed``.
"""

from __future__ import annotations

import asyncio
import csv
import gzip
import io
import json
import logging
import math
import re
import zipfile
from collections import defaultdict
from collections.abc import Awaitable, Callable, Iterable
from datetime import UTC, datetime
from typing import Any
from urllib.parse import quote

import httpx

from app.arena import registry as reg
from app.arena.identity import hf_id, maker

log = logging.getLogger(__name__)
Record = dict[str, Any]
AGENT = {"User-Agent": "InterAgentProtocol-catalogue"}
MAX_BYTES = 60_000_000


class Unavailable(Exception):
    """The source did not answer, or its answer looks wrong. What was known before stays."""


async def get(client: httpx.AsyncClient, url: str, tries: int = 4) -> bytes:
    for attempt in range(tries):
        try:
            async with client.stream("GET", url) as resp:
                if resp.status_code == 200:
                    body = bytearray()
                    async for chunk in resp.aiter_bytes():
                        body += chunk
                        if len(body) > MAX_BYTES:
                            raise Unavailable(f"{url}: larger than expected")
                    return bytes(body)
                if resp.status_code < 500 and resp.status_code != 429:
                    raise Unavailable(f"{url}: HTTP {resp.status_code}")
                error = f"HTTP {resp.status_code}"
        except httpx.HTTPError as exc:
            error = exc.__class__.__name__
        if attempt + 1 < tries:
            await asyncio.sleep(3 * 2**attempt)
    raise Unavailable(f"{url}: {error}")


# ---------------------------------------------------------------- values --
def num(value: Any) -> float | None:
    """A number, or None for anything that is not one. Never zero for a missing value."""
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, str):
        value = value.strip().rstrip("%").replace(",", "")
    try:
        x = float(value)
    except (TypeError, ValueError):
        return None
    return x if math.isfinite(x) else None


def tidy(x: float | None, unit: str = "") -> float | None:
    return None if x is None else float(f"{x * 100 if unit == 'f' else x:.6g}")


def day(value: Any) -> str | None:
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return datetime.fromtimestamp(value / 1000, UTC).date().isoformat()
    m = re.match(r"(20\d\d|19\d\d)[-/](\d\d)[-/](\d\d)", str(value or ""))
    return "-".join(m.groups()) if m else None


def link(value: Any) -> str | None:
    text = str(value or "").strip()
    return text if re.match(r"https?://[^\s<>\"']+$", text) else None


def result(track: str, name: Any, score: float | None, **more: Any) -> Record | None:
    name = str(name or "").strip()
    if not name or score is None or (reg.TRACKS[track]["unit"] == "%" and not 0 <= score <= 100):
        return None
    if more.get("setup"):
        more["setup"] = {k: v for k, v in more["setup"].items() if v not in (None, "", "None")}
    return {"kind": "result", "track": track, "name": name[:200], "score": score, **{k: v for k, v in more.items() if v not in (None, "", {})}}


def parts(track: str, r: dict[str, Any], unit: str = "p") -> dict[str, float] | None:
    """The scores of a test's parts. A part without a number is left out, and fewer than three say too little."""
    found = {label: tidy(num(r.get(column)), unit) for column, label in reg.PARTS.get(track, {}).items()}
    out = {k: v for k, v in found.items() if v is not None and 0 <= v <= 100}
    return out if len(out) > 2 else None


def meta(name: Any, **more: Any) -> Record:
    return {"kind": "meta", "name": str(name).strip()[:200], **{k: v for k, v in more.items() if v not in (None, "")}}


def table(text: str) -> list[dict[str, str]]:
    return list(csv.DictReader(io.StringIO(text)))


# ----------------------------------------------------------------- Epoch --
def read_epoch(body: bytes) -> tuple[list[Record], list[Record]]:
    """(run by Epoch AI, collected by Epoch AI)"""
    own: list[Record] = []
    others: list[Record] = []
    try:
        pack = zipfile.ZipFile(io.BytesIO(body))
    except zipfile.BadZipFile as exc:
        raise Unavailable("epoch: not a zip file") from exc
    if sum(i.file_size for i in pack.infolist()) > MAX_BYTES * 4:
        raise Unavailable("epoch: larger than expected")
    files = {i.filename.rsplit("/", 1)[-1]: i for i in pack.infolist()}

    def rows(name: str) -> list[dict[str, str]]:
        return table(pack.read(files[name]).decode("utf-8", "replace")) if name in files else []

    for r in rows("model_metadata.csv"):
        if r.get("model_version"):
            own.append(meta(r["model_version"], maker=maker(r.get("organization")), released=day(r.get("date")), access=r.get("accessibility")))
    for file, spec in reg.EPOCH_FILES.items():
        track, unit = spec["track"], spec["unit"]
        collected = file.endswith("_external")
        page = "https://epoch.ai/benchmarks/" + reg.TRACKS[track]["benchmark"]
        for r in rows(file + ".csv"):
            score = tidy(num(r.get(spec["score"])), unit)
            lo, hi = tidy(num(r.get(spec["lo"])), unit), tidy(num(r.get(spec["hi"])), unit)
            spread = num(r.get(spec["se"].lstrip("*"))) if spec["se"] else None
            if score is not None and spread:  # a standard error gives a 95% interval; "*" marks a column that already is half of one
                half = spread * (1 if spec["se"][0] == "*" else 1.96) * (100 if unit == "f" else 1)
                lo, hi = tidy(score - half), tidy(score + half)
            shots = r.get("Shots")
            row = result(track, r.get("Model version"), score, lo=lo, hi=hi, maker=maker(r.get("Organization")),
                         date=day(r.get("Started at") or r.get("Run date") or r.get("Date of evaluation") or r.get("Evaluation date")
                                  or r.get("Date added") or r.get("Last updated") or r.get("Date")),
                         url=link(r.get("Log viewer")) or link(r.get("Source link")) or link(r.get("Source Link"))
                         or link(r.get("Source link (site from table)")) or link(r.get("Source")) or page,
                         origin=(r.get("Source") if collected and not link(r.get("Source")) else None),
                         setup={"agent": next((r[c] for c in ("Agent", "Harness", "Scaffold") if r.get(c) and r[c] != "True"), None),
                                "effort": (r.get("Reasoning effort") or r.get("Reasoning level") or r.get("Reasoning") or "").lower() or None,
                                "shots": shots, "tools": r.get("Tools"), "prompt": r.get("Prompt")},
                         notes=(r.get("Notes") or "").strip()[:300] or None, cost=num(r.get(spec["cost"])) if spec["cost"] else None,
                         parts=parts(track, r, unit))
            if row:
                (others if collected else own).append(row)
    for r in rows("eci_scores.csv"):
        row = result("epoch-capabilities-index@epoch", r.get("Display name") or r.get("Model"), tidy(num(r.get("eci"))), lo=tidy(num(r.get("eci_ci_low"))),
                     hi=tidy(num(r.get("eci_ci_high"))), maker=maker(r.get("Organization")), url="https://epoch.ai/benchmarks/eci")
        if row:
            own.append(row)
    return own, others


# ----------------------------------------------------------- the readers --
async def epoch(client: httpx.AsyncClient) -> dict[str, list[Record]]:
    own, others = await asyncio.to_thread(read_epoch, await get(client, "https://epoch.ai/data/benchmark_data.zip"))
    return {"epoch": own, "epoch-collected": others}


async def hf_rows(client: httpx.AsyncClient, dataset: str, config: str, split: str, where: str = "") -> list[dict[str, Any]]:
    """All rows of a public dataset that match, a hundred at a time."""
    rows: list[dict[str, Any]] = []
    while len(rows) < 5000:
        url = (f"https://datasets-server.huggingface.co/{'filter' if where else 'rows'}?dataset={quote(dataset, safe='')}&config={quote(config)}"
               f"&split={quote(split)}&offset={len(rows)}&length=100" + (f"&where={quote(where)}" if where else ""))
        page = json.loads(await get(client, url, tries=5))
        rows += [x["row"] for x in page["rows"]]
        if not page["rows"] or len(rows) >= page["num_rows_total"]:
            break
    return rows


async def lmarena(client: httpx.AsyncClient) -> list[Record]:
    out: list[Record] = []
    known: dict[str, Record] = {}
    for benchmark, config, category in reg.ARENA:
        rows = await hf_rows(client, "lmarena-ai/leaderboard-dataset", config, "latest", f"\"category\"='{category}'")
        if not rows:
            raise Unavailable(f"lmarena: no rows for {config} / {category}")
        for r in rows:
            who, terms = maker(r.get("organization")), str(r.get("license") or "").strip()
            row = result(f"{benchmark}@lmarena", r["model_name"], tidy(num(r["rating"])), lo=tidy(num(r.get("rating_lower"))), hi=tidy(num(r.get("rating_upper"))),
                         maker=who, date=day(r.get("leaderboard_publish_date")), url="https://arena.ai/leaderboard", votes=int(num(r.get("vote_count")) or 0) or None)
            if row:
                out.append(row)
                known[r["model_name"]] = meta(r["model_name"], maker=who, license=terms or None, open=None if not terms else terms.lower() != "proprietary")
    return out + list(known.values())


async def huggingface(client: httpx.AsyncClient) -> list[Record]:
    out: list[Record] = []
    for benchmark, dataset, _ in reg.CLAIMS:
        answer = json.loads(await get(client, f"https://huggingface.co/api/datasets/{dataset}/leaderboard"))
        for r in answer if isinstance(answer, list) else answer.get("leaderboard") or []:
            model, source = r["modelId"], r.get("source") or {}
            row = result(f"{benchmark}@huggingface", model.split("/")[-1], tidy(num(r.get("value"))), hf=model, maker=maker(None, model),
                         url=link(source.get("url")) or f"https://huggingface.co/{model}", origin=source.get("name"),
                         notes=str(r.get("notes") or "").strip()[:300] or None)
            if row:
                out.append(row)
    return out


def read_swebench(data: dict[str, Any]) -> list[Record]:
    out = []
    for board in data["leaderboards"]:
        benchmark = reg.SWEBENCH.get(board["name"])
        for r in board["results"] if benchmark else []:
            models = [t.split(":", 1)[1].strip() for t in r.get("tags") or [] if t.startswith("Model:")]
            if len(models) != 1:
                continue
            hf = hf_id(models[0]) or (models[0] if re.fullmatch(r"[\w.-]+/[\w.-]+", models[0]) else None)
            row = result(f"{benchmark}@swebench", (hf or models[0]).split("/")[-1], tidy(num(r.get("resolved"))), hf=hf, date=day(r.get("date")),
                         url=link(r.get("site")) or "https://www.swebench.com", checked=bool(r.get("checked")),
                         setup={"agent": r.get("name"), "effort": r.get("reasoning_effort")}, cost=num(r.get("instance_cost")))
            if row:
                out.append(row)
    return out


async def swebench(client: httpx.AsyncClient) -> list[Record]:
    return read_swebench(json.loads(await get(client, "https://raw.githubusercontent.com/SWE-bench/swe-bench.github.io/master/data/leaderboards.json")))


def read_evalplus(data: dict[str, Any]) -> list[Record]:
    out = []
    for name, r in data.items():
        for column, benchmark in reg.EVALPLUS.items():
            out.append(result(f"{benchmark}@evalplus", name, tidy(num((r.get("pass@1") or {}).get(column))), hf=hf_id(r.get("link")), url=link(r.get("link"))))
        out.append(meta(name, hf=hf_id(r.get("link")), params_b=num(r.get("size"))))
    return [x for x in out if x]


async def evalplus(client: httpx.AsyncClient) -> list[Record]:
    return read_evalplus(json.loads(await get(client, "https://evalplus.github.io/results.json")))


def read_bigcode(data: dict[str, Any]) -> list[Record]:
    out = []
    for name, r in data.items():
        for column in ("complete", "instruct"):
            out.append(result(f"bigcodebench-{column}@bigcodebench", name, tidy(num((r.get("pass@1") or {}).get(column))), hf=hf_id(r.get("link")), url=link(r.get("link"))))
        out.append(meta(name, hf=hf_id(r.get("link")), params_b=num(r.get("size")), released=day(r.get("date"))))
    return [x for x in out if x]


async def bigcodebench(client: httpx.AsyncClient) -> list[Record]:
    return read_bigcode(json.loads(await get(client, "https://bigcode-bench.github.io/results.json")))


def read_livecode(data: dict[str, Any]) -> list[Record]:
    scores: dict[str, list[float]] = defaultdict(list)
    for p in data["performances"]:
        if (x := num(p.get("pass@1"))) is not None:
            scores[p["model"]].append(x)
    links = {m["model_repr"]: m.get("link") for m in data["models"]}
    most = max(map(len, scores.values()), default=0)
    out = [result("livecodebench@livecodebench", name, tidy(sum(v) / len(v)), hf=hf_id(links.get(name)), url=link(links.get(name)), setup={"problems": len(v)})
           for name, v in scores.items() if len(v) == most]  # an average over fewer problems is a different test
    return [x for x in out if x]


async def livecodebench(client: httpx.AsyncClient) -> list[Record]:
    return read_livecode(json.loads(await get(client, "https://livecodebench.github.io/performances_generation.json")))


TIMM = "https://raw.githubusercontent.com/huggingface/pytorch-image-models/main/results/"
TIMM_SPEED = {"benchmark-infer-amp-nchw-pt291-cu130-5090.csv": "RTX 5090", "benchmark-infer-amp-nchw-pt291-cu128-4090.csv": "RTX 4090",
              "benchmark-infer-amp-nchw-pt291-cu130-pro6000maxq.csv": "RTX PRO 6000 Max-Q"}


async def timm(client: httpx.AsyncClient) -> list[Record]:
    out: list[Record | None] = []
    for file, benchmark in reg.IMAGENET.items():
        for r in table((await get(client, f"{TIMM}results-{file}.csv")).decode("utf-8", "replace")):
            out.append(result(f"{benchmark}@timm", r["model"], tidy(num(r.get("top1"))), url=f"{TIMM_PAGE}results-{file}.csv", setup={"image size": r.get("img_size")}))
            if file == "imagenet":
                out.append(meta(r["model"], params_b=tidy((num(r.get("param_count")) or 0) / 1000) or None, open=True))
    for file, hardware in TIMM_SPEED.items():
        for r in table((await get(client, TIMM + file)).decode("utf-8", "replace")):
            if (speed := num(r.get("infer_samples_per_sec"))) and not r["model"].startswith("test_"):
                out.append({"kind": "speed", "name": r["model"], "hardware": hardware, "unit": "images/s", "rate": tidy(speed), "url": TIMM_PAGE + file,
                            "setup": {"image size": r.get("infer_img_size"), "batch": r.get("infer_batch_size"), "precision": "amp"}})
    return [x for x in out if x]


TIMM_PAGE = "https://github.com/huggingface/pytorch-image-models/blob/main/results/"


def read_openvlm(data: dict[str, Any]) -> list[Record]:
    out: list[Record | None] = []
    when = re.match(r"(\d{4})(\d\d)(\d\d)", str(data.get("time") or ""))
    date = "-".join(when.groups()) if when else None
    for name, r in data["results"].items():
        about = r.get("META") or {}
        page = (about.get("Method") or [None, None])[1]
        for column, benchmark in reg.VLM.items():
            part = r.get(column) or {}
            score = part.get("Final Score") if column == "OCRBench" else part.get("aAcc") if column == "HallusionBench" else part.get("Overall")
            out.append(result(f"{benchmark}@openvlm", name, tidy(num(score)), hf=hf_id(page), maker=maker(about.get("Org")), date=date, url=link(page),
                              parts=parts(f"{benchmark}@openvlm", part)))
        size = re.fullmatch(r"([\d.]+)\s*B", str(about.get("Parameters") or "").strip())
        out.append(meta(name, hf=hf_id(page), maker=maker(about.get("Org")), released=day(about.get("Time")), params_b=num(size[1]) if size else None,
                        open={"Yes": True, "No": False}.get(about.get("OpenSource"))))
    return [x for x in out if x]


async def openvlm(client: httpx.AsyncClient) -> list[Record]:
    return read_openvlm(json.loads(await get(client, "http://opencompass.openxlab.space/assets/OpenVLM.json")))


def read_bfcl(text: str) -> list[Record]:
    out = []
    for r in table(text):
        out.append(result("bfcl@bfcl", r.get("Model"), tidy(num(r.get("Overall Acc"))), hf=hf_id(r.get("Model Link")), maker=maker(r.get("Organization")),
                          url=link(r.get("Model Link")), cost=num(r.get("Total Cost ($)")), latency=num(r.get("Latency Mean (s)")),
                          parts=parts("bfcl@bfcl", r)))
        terms = (r.get("License") or "").strip()
        out.append(meta(r.get("Model"), hf=hf_id(r.get("Model Link")), maker=maker(r.get("Organization")), license=terms or None,
                        open=terms.lower() != "proprietary" if terms else None))
    return [x for x in out if x]


async def bfcl(client: httpx.AsyncClient) -> list[Record]:
    return read_bfcl((await get(client, "https://raw.githubusercontent.com/ShishirPatil/gorilla/gh-pages/data_overall.csv")).decode("utf-8", "replace"))


async def mteb(client: httpx.AsyncClient) -> list[Record]:
    out: list[Record] = []
    for task, (benchmark, _) in reg.MTEB.items():
        rows = await hf_rows(client, "mteb/results", "default", "train", f"\"task_name\"='{task}' AND \"split\"='test'")
        for r in rows:
            model = r["model_name"]
            hf = model if "/" in model else None
            row = result(f"{benchmark}@mteb", model.split("/")[-1], tidy(num(r.get("score")), "f"), hf=hf, maker=maker(None, hf),
                         url=f"https://huggingface.co/{hf}" if hf else "https://huggingface.co/datasets/mteb/results",
                         setup={"revision": str(r.get("model_revision") or "")[:8] or None}, trained_on_test=True if r.get("trained_on") else None)
            if row:
                out.append(row)
    return out


async def openllm(client: httpx.AsyncClient) -> list[Record]:
    out: list[Record | None] = []
    for r in await hf_rows(client, "open-llm-leaderboard/contents", "default", "train", "\"Official Providers\"=true"):
        model = r["fullname"]
        for column, benchmark in reg.OPENLLM.items():
            out.append(result(f"{benchmark}@openllm", model.split("/")[-1], tidy(num(r.get(column))), hf=model, maker=maker(None, model),
                              date=day(r.get("Submission Date")), url=f"https://huggingface.co/{model}", setup={"precision": r.get("Precision")}))
        out.append(meta(model.split("/")[-1], hf=model, license=r.get("Hub License"), params_b=num(r.get("#Params (B)")) or None, open=True))
    return [x for x in out if x]


async def paperswithcode(_: httpx.AsyncClient) -> list[Record]:
    pack = json.loads(gzip.decompress((reg.DATA / "paperswithcode.json.gz").read_bytes()))
    out = [result(f"{b}@paperswithcode", name, tidy(score), date=day(date), paper=link(url) or f"title:{paper}", url=link(url), origin=paper,
                  setup={"extra data": "yes" if extra else None}) for b, name, score, date, paper, url, extra in pack["rows"]]
    return [x for x in out if x]


LLMPERF = {"unquantized-1xA100": "A100 80 GB", "awq-1xA100": "A100 80 GB", "gptq-1xA100": "A100 80 GB", "unquantized-1xA10": "A10 24 GB",
           "awq-1xA10": "A10 24 GB", "unquantized-1xT4": "T4 16 GB", "awq-1xT4": "T4 16 GB"}


def read_llmperf(text: str, hardware: str, url: str) -> list[Record]:
    csv.field_size_limit(10**8)
    best: dict[str, Record] = {}
    for r in table(text):
        rate, hf = num(r.get("report.decode.throughput.value")), r.get("config.backend.model") or ""
        if not rate or "/" not in hf or hf.startswith("trl-internal-testing/") or "tiny-random" in hf:  # toy models that only exist for tests
            continue
        first, memory = num(r.get("report.prefill.latency.mean")), num(r.get("report.decode.memory.max_process_vram"))
        row = {"kind": "speed", "name": hf.split("/")[-1], "hf": hf, "maker": maker(None, hf), "hardware": hardware, "unit": "tokens/s", "rate": tidy(rate),
               "first_ms": tidy(first * 1000) if first else None, "memory_gb": tidy(memory / 1024) if memory else None, "url": url,
               "setup": {k: v for k, v in {"precision": r.get("config.backend.quantization_scheme") or r.get("config.backend.torch_dtype"),
                                           "attention": r.get("config.backend.attn_implementation"), "batch": "1", "prompt": "256 tokens"}.items() if v}}
        key = f"{hf}|{row['setup'].get('precision')}"
        if key not in best or best[key]["rate"] < row["rate"]:
            best[key] = {k: v for k, v in row.items() if v is not None}
    return list(best.values())


async def llmperf(client: httpx.AsyncClient) -> list[Record]:
    out: list[Record] = []
    base = "https://huggingface.co/datasets/optimum-benchmark/llm-perf-leaderboard/resolve/main/data/"
    listing = json.loads(await get(client, "https://huggingface.co/api/datasets/optimum-benchmark/llm-perf-leaderboard/tree/main/data"))
    there = {x["path"].rsplit("/", 1)[-1] for x in listing}
    for part, hardware in LLMPERF.items():
        for file in (f"perf-df-pytorch-cuda-{part}.csv", f"perf-df-{part}.csv"):
            if file in there:
                body = (await get(client, base + file)).decode("utf-8", "replace")
                out += await asyncio.to_thread(read_llmperf, body, hardware, base.replace("resolve", "blob") + file)
                break
    return out


Reader = Callable[[httpx.AsyncClient], Awaitable["list[Record] | dict[str, list[Record]]"]]
READERS: dict[str, Reader] = {"epoch": epoch, "lmarena": lmarena, "huggingface": huggingface, "swebench": swebench, "evalplus": evalplus, "bigcodebench": bigcodebench,
                              "livecodebench": livecodebench, "timm": timm, "openvlm": openvlm, "bfcl": bfcl, "mteb": mteb, "openllm": openllm,
                              "paperswithcode": paperswithcode, "llmperf": llmperf}
COVERS = {"epoch": ("epoch", "epoch-collected")}  # readers that fill more than one source


async def read(name: str) -> dict[str, list[Record]]:
    """Records per source. Raises Unavailable when anything about the answer is not as expected."""
    async with httpx.AsyncClient(timeout=60, headers=AGENT, follow_redirects=True) as client:
        try:
            found = await READERS[name](client)
        except (KeyError, IndexError, TypeError, ValueError, AttributeError, csv.Error) as exc:
            raise Unavailable(f"{name}: the answer has a new shape ({exc.__class__.__name__}: {exc})") from exc
    out = found if isinstance(found, dict) else {name: found}
    if not all(out.values()):
        raise Unavailable(f"{name}: nothing readable")
    return out


def covers(names: Iterable[str]) -> list[str]:
    return [s for n in names for s in COVERS.get(n, (n,))]
