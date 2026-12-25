"""The Model Arena: reading sources, telling models apart, fair rankings, missing data, history and failures."""

from __future__ import annotations

import asyncio
import io
import json
import time
import zipfile
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.v1.arena import get_board, router
from app.arena import identity, sources
from app.arena import registry as reg
from app.arena.board import Board, frontier, percentile, terms_of
from app.arena.store import ArenaFile, due, price, record_id

GPQA, CLAIM, FID = "gpqa-diamond@epoch", "gpqa-diamond@huggingface", "imagenet-256@paperswithcode"


def res(track, name, score, **more):
    r = sources.result(track, name, score, **more)
    assert r is not None
    return r


def board(*records, **more):
    return Board(records, **more)


# -------------------------------------------------------------- registry --
def test_every_track_has_facts_and_every_ranking_is_made_of_real_comparable_tracks():
    facts = reg.benchmarks()
    for t in reg.TRACKS.values():
        assert t["benchmark"] in facts and t["source"] in reg.SOURCES and t["tier"] in reg.TIERS and t["better"] in ("high", "low")
    for c in reg.CATEGORIES.values():
        for t in c["core"]:
            assert reg.TRACKS[t]["ranked"], t
            assert reg.TRACKS[t]["tier"] not in ("official", "estimated"), f"{t}: claims and estimates must not decide a ranking"
            assert c["slug"] in facts[reg.TRACKS[t]["benchmark"]]["categories"]


def test_benchmark_facts_are_complete_or_openly_unknown():
    keys = {"slug", "name", "categories", "about", "size", "site", "paper", "paper_title", "released", "repo", "dataset", "license", "limits", "checked_at"}
    for b in reg.benchmarks().values():
        assert set(b) == keys and b["checked_at"] and b["about"].strip()
        assert all(c in reg.CATEGORIES for c in b["categories"])
        assert b["site"] or b["paper"] or b["repo"] or b["dataset"] or b["slug"] in {"set14-x4", "tvsum", "voicebank-demand", "cora", "fb15k-237"}
        assert all(v != "" for v in b.values()), b["slug"]


# -------------------------------------------------------------- identity --
@pytest.mark.parametrize("a,b", [
    ("gpt-5-2025-08-07_high", "GPT-5 (2025-08-07)"), ("Claude 3.7 Sonnet", "claude-3-7-sonnet"), ("claude-4-5-opus", "Claude Opus 4.5"),
    ("claude-opus-4-5-20251101-thinking-32k", "Claude-Opus-4-5-20251101 (FC)"), ("Claude Opus 4.5 (High, 32K, 20251101)", "claude-opus-4-5-20251101"),
    ("o4-mini-high", "o4-mini"), ("Meta-Llama-3-70B", "llama-3-70b"), ("gpt-4o-20241120", "gpt-4o-2024-11-20")])
def test_the_same_model_under_two_names(a, b):
    assert identity.norm(identity.split_setup(a)[0]) == identity.norm(identity.split_setup(b)[0])


@pytest.mark.parametrize("a,b", [
    ("kimi-k2-thinking", "kimi-k2"), ("devstral-medium", "devstral"), ("Llama-3.1-405B", "Llama-3.1-405B-Instruct"), ("gpt-5.1-codex-max", "gpt-5.1-codex"),
    ("Qwen3-8B", "Qwen3-80B"), ("StarCoder2", "StarCoder"), ("C++Coder", "CCoder")])
def test_different_models_stay_different(a, b):
    assert identity.norm(identity.split_setup(a)[0]) != identity.norm(identity.split_setup(b)[0])


def test_a_dated_name_joins_the_plain_one_only_when_there_is_one_date():
    one = board(res(GPQA, "gpt-5", 80.0), res(GPQA, "gpt-5-2025-08-07_high", 85.0))
    assert list(one.models) == ["gpt-5"]
    two = board(res(GPQA, "gpt-4o", 50.0), res(GPQA, "gpt-4o-2024-05-13", 49.0), res(GPQA, "gpt-4o-2024-08-06", 51.0))
    assert set(two.models) == {"gpt-4o", "gpt-4o-2024-05-13", "gpt-4o-2024-08-06"}


def test_a_copy_by_somebody_else_is_not_the_makers_model():
    b = board(res(CLAIM, "Qwen3-8B", 60.0, hf="Qwen/Qwen3-8B"), res(CLAIM, "Qwen3-8B", 99.0, hf="somebody/Qwen3-8B"), res(GPQA, "Qwen3-8B", 58.0))
    assert set(b.models) == {"qwen3-8b", "somebody-qwen3-8b"}
    assert b.models["qwen3-8b"]["tracks"] == 2


def test_methods_from_papers_are_kept_apart_by_paper():
    b = board(res(FID, "Baseline", 3.0, paper="https://arxiv.org/abs/2001.00001v2"), res(FID, "Baseline", 2.0, paper="https://arxiv.org/abs/2002.00002"))
    assert set(b.models) == {"baseline-2001-00001", "baseline-2002-00002"}


# --------------------------------------------------------------- ranking --
def test_scores_are_ranked_only_inside_one_track():
    b = board(res(GPQA, "A", 70.0), res(GPQA, "B", 60.0), res(CLAIM, "B", 99.0))
    page = b.benchmark("gpqa-diamond")
    assert page["track"] == GPQA  # the independent one is shown first, not the one with the higher scores
    assert [(r["model"]["slug"], r["rank"]) for r in page["items"]] == [("a", 1), ("b", 2)]
    assert [t["id"] for t in page["tracks"]] == [GPQA, CLAIM]
    assert b.benchmark("gpqa-diamond", track=CLAIM)["items"][0]["tier"] == "official"


def test_lower_is_better_where_it_is():
    b = board(res(FID, "far", 9.0, paper="p1"), res(FID, "near", 1.5, paper="p2"))
    assert [r["name"] for r in b.benchmark("imagenet-256")["items"]] == ["near", "far"]


def test_equal_scores_share_a_place_and_each_model_counts_once():
    b = board(res(GPQA, "A_low", 50.0), res(GPQA, "A_high", 70.0), res(GPQA, "B", 70.0), res(GPQA, "C", 60.0))
    rows = b.benchmark("gpqa-diamond")["items"]
    assert [(r["model"]["slug"], r["rank"]) for r in rows] == [("a", 1), ("b", 1), ("c", 3)]
    assert rows[0]["setup"] == {"effort": "high"}  # the setting behind the score is named
    assert b.benchmark("gpqa-diamond", every=True)["total"] == 4


def test_a_category_of_several_tests_needs_enough_results_and_never_mixes_scores():
    core = reg.CATEGORIES["math"]["core"]
    assert len(core) == 3
    rows = [res(t, n, s) for t, scores in zip(core, ({"A": 10, "B": 5, "C": 1}, {"A": 9, "B": 3}, {"A": 90, "B": 80, "D": 100})) for n, s in scores.items()]
    out = board(*rows).ranking("math")
    assert [(x["model"]["slug"], x["score"], x["unit"]) for x in out["items"]] == [("a", 83.3, "percentile"), ("b", 16.7, "percentile")]
    assert "at least 2" in out["method"]  # C and D have one result each: they are left out, not given a zero


def test_claims_never_decide_a_ranking():
    b = board(*(res(CLAIM, f"M{i}", 90.0 + i) for i in range(9)))
    out = b.ranking("science")
    assert out["items"] == [] and out["status"] == "results"
    assert b.model("m1")["standing"][0]["percentile"] is None and b.model("m1")["strengths"] == []


def test_a_model_that_trained_on_the_test_is_shown_without_a_place():
    t = "nfcorpus@mteb"
    b = board(res(t, "clean", 40.0), res(t, "leaky", 99.0, trained_on_test=True))
    rows = b.benchmark("nfcorpus")["items"]
    assert [(r["name"], r["rank"]) for r in rows] == [("clean", 1), ("leaky", None)] and rows[1]["trained_on_test"]


def test_what_nobody_measured_says_so():
    b = board(res(GPQA, "A", 70.0))
    assert b.ranking("text-to-speech")["status"] == "not-evaluated"
    assert b.benchmark("scicode")["benchmark"]["status"] == "not-evaluated"
    assert b.benchmark("no-such-thing") is None and b.model("no-such-thing") is None
    assert Board().overview()["counts"]["results"] == 0  # an empty arena still answers


def test_checked_submissions_are_told_apart():
    b = board(res("swe-bench-verified@swebench", "A", 70.0, checked=True), res("swe-bench-verified@swebench", "B", 60.0, checked=False))
    assert [r["tier"] for r in b.benchmark("swe-bench-verified")["items"]] == ["independent", "community"]


# ------------------------------------------------------------ comparison --
def test_comparison_has_a_row_per_track_and_leaves_gaps_empty():
    b = board(res(GPQA, "A", 70.0), res(GPQA, "B", 60.0), res(CLAIM, "B", 99.0), res(FID, "z", 1.0, paper="p"))
    out = b.compare(["a", "b", "ghost", "a"])
    assert [m["slug"] for m in out["models"]] == ["a", "b"]
    rows = {r["track"]["id"]: r for r in out["rows"]}
    assert set(rows) == {GPQA, CLAIM}
    assert rows[GPQA]["leader"] == "a" and "a" not in rows[CLAIM]["results"] and rows[CLAIM]["leader"] is None
    assert out["shared"] == 1 and out["profile"] == [] and out["models"][0]["leads"] == 1


def test_a_lead_inside_the_margin_of_error_is_not_counted():
    b = board(res(GPQA, "A", 70.0, lo=65.0, hi=75.0), res(GPQA, "B", 68.0, lo=63.0, hi=73.0))
    out = b.compare(["a", "b"])
    assert out["rows"][0]["close"] and [m["leads"] for m in out["models"]] == [0, 0]
    low = board(res("btf-3@epoch-collected", "A", 0.10, lo=0.09, hi=0.11), res("btf-3@epoch-collected", "B", 0.20, lo=0.19, hi=0.21)).compare(["a", "b"])
    assert low["rows"][0]["leader"] == "a" and not low["rows"][0]["close"]


def test_cost_frontier_and_models_without_a_price():
    points = [{"cost": 1, "score": 50}, {"cost": 2, "score": 40}, {"cost": 3, "score": 90}, {"cost": 1, "score": 30}]
    frontier(points)
    assert [p["frontier"] for p in points] == [True, False, True, False]
    b = board(res(GPQA, "A", 70.0), res(GPQA, "B", 60.0), prices=[{"model_id": "x/a", "name": "X: A", "hf": None, "prompt": 1.0, "completion": 4.0, "context": 8000, "at": None},
                                                                  {"model_id": "x/b:free", "name": "X: B (free)", "hf": None, "prompt": 0.0, "completion": 0.0, "context": 1, "at": None}])
    out = b.costs(GPQA)
    assert [p["slug"] for p in out["points"]] == ["a"] and out["left_out"] == 1 and not out["measured"]
    assert b.costs("nothing@nowhere") is None


def test_the_cost_of_another_run_is_used_with_that_runs_own_score():
    t = "arc-agi-2@epoch-collected"
    rows = [res(t, f"M{i}", 10.0 + i, cost=1.0 + i) for i in range(5)] + [res(t, "M9_max", 90.0), res(t, "M9_low", 50.0, cost=2.0)]
    out = board(*rows).costs(t)
    assert out["measured"] and next(p for p in out["points"] if p["slug"] == "m9")["score"] == 50.0


def test_filters_leave_out_what_is_unknown():
    b = board(res(GPQA, "A", 70.0, maker="One"), res(GPQA, "B", 60.0, maker="Two"), {"kind": "meta", "name": "A", "open": True, "released": "2026-01-02", "params_b": 7.0})
    names = lambda **f: [r["model"]["slug"] for r in b.benchmark("gpqa-diamond", **f)["items"]]  # noqa: E731
    assert names(access="open") == ["a"] and names(access="closed") == [] and names(since="2026") == ["a"] and names(max_params=8) == ["a"]
    assert names(maker="two") == ["b"] and names(q="b") == ["b"] and names(max_price=100) == []
    assert b.benchmark("gpqa-diamond", maker="two")["items"][0]["rank"] == 2  # the place in the whole field, not in the filtered list


def test_filters_on_memory_context_licence_and_abilities():
    facts = [{"slug": "r-a", "name": "A", "hf": None, "license": "Apache-2.0", "vram_gb": 6.0, "context": 200_000, "modalities": ["image", "text"], "tools": True, "formats": ["gguf"]},
             {"slug": "r-b", "name": "B", "hf": None, "license": "Llama 4 Community", "vram_gb": 90.0, "context": 8_000}]
    b = board(res(GPQA, "A", 70.0), res(GPQA, "B", 60.0), res(GPQA, "C", 50.0), facts=facts)
    names = lambda **f: [r["model"]["slug"] for r in b.benchmark("gpqa-diamond", **f)["items"]]  # noqa: E731
    assert names(max_vram=8) == ["a"] and names(max_vram=100) == ["a", "b"] and names(min_context=128_000) == ["a"]
    assert names(terms="free") == ["a"] and names(terms="limits") == ["b"] and names(takes="image") == names(takes="tools") == ["a"] and names(takes="audio") == []
    assert b.benchmark("gpqa-diamond")["counts"]["max_vram"] == {"8": 1, "16": 1, "24": 1, "48": 1}
    assert b.model("a")["formats"] == ["gguf"] and b.model("c")["tools"] is None  # unknown stays unknown


@pytest.mark.parametrize(("name", "kind"), [("MIT", "free"), ("mit license", "free"), ("CC-BY-4.0", "free"), ("cc-by-nc-4.0", "limits"), ("Proprietary", "limits"), ("other", ""), (None, "")])
def test_licences_are_sorted_by_what_they_allow(name, kind):
    assert terms_of(name) == kind


def test_best_value_leaves_only_models_that_nothing_cheaper_beats():
    text = "arena-text@lmarena"
    price = lambda n, usd: {"model_id": f"x/{n}", "name": n, "hf": None, "prompt": 1.0, "completion": usd, "context": 1, "at": None}  # noqa: E731
    b = board(*[res(text, n, s) for n, s in (("A", 90.0), ("B", 80.0), ("C", 70.0), ("D", 60.0))], prices=[price("a", 20.0), price("b", 30.0), price("c", 2.0)])
    out = b.ranking("chat", value=True)
    assert [(x["model"]["slug"], x["rank"]) for x in out["items"]] == [("a", 1), ("c", 3)]  # b costs more than a, and nobody knows what d costs


def test_speed_is_shown_for_one_machine_at_a_time():
    speed = lambda name, hw, rate: {"kind": "speed", "name": name, "hardware": hw, "unit": "tokens/s", "rate": rate, "setup": {"precision": "awq"}}  # noqa: E731
    b = board(speed("A", "T4", 10.0), speed("A", "A100", 90.0), speed("B", "A100", 95.0))
    out = b.speed(hardware="A100")
    assert [r["model"]["slug"] for r in out["items"]] == ["b", "a"] and out["choices"] == ["A100", "T4"]
    assert b.speed(hardware="nonsense")["hardware"] == "A100" and "a" in b.models


def test_percentiles():
    assert percentile(1, 11) == 100 and percentile(11, 11) == 0 and percentile(1, 1) is None


# ---------------------------------------------------------------- charts --
BFCL = "bfcl@bfcl"


def test_the_wheel_shows_the_parts_of_a_test_with_gaps_left_open():
    a, b_ = {"Simple": 80.0, "Multiple": 90.0, "Parallel": 70.0}, {"Simple": 60.0, "Parallel": 0.0, "Memory": 5.0}
    b = board(res(BFCL, "A", 80.0, parts=a), res(BFCL, "B", 60.0, parts=b_), res(BFCL, "C", 50.0))
    wheel = b.benchmark("bfcl")["wheel"]
    assert [s["name"] for s in wheel["spokes"]] == ["Simple", "Multiple", "Parallel", "Memory"]
    assert [(s["slug"], s["values"]) for s in wheel["series"]] == [("a", [80.0, 90.0, 70.0, None]), ("b", [60.0, None, 0.0, 5.0])]  # zero is a score, a gap is not
    assert [w["id"] for w in b.model("a")["wheels"]] == [BFCL] and b.model("c")["wheels"] == []
    assert b.compare(["a", "c"])["wheels"] == [] and len(b.compare(["a", "b"])["wheels"]) == 1


def test_a_model_has_a_wheel_of_tests_next_to_the_middle_model():
    tracks = [GPQA, "math-level-5@epoch", "simpleqa-verified@epoch"]
    rows = [res(t, f"M{i}", 10.0 * i) for t in tracks for i in range(11)]
    b = board(*rows, *(res(CLAIM, f"M{i}", 99.0) for i in range(11)))
    tests, kinds = b.model("m10")["wheels"][:2]
    assert (tests["id"], kinds["id"]) == ("tests", "kinds") and len(tests["spokes"]) == 3  # one spoke per test, and never a claim
    assert [(s["slug"], s["values"]) for s in tests["series"]] == [("m10", [100.0] * 3), (None, [50.0] * 3)]
    assert kinds["series"] == [{"slug": "m10", "name": "M10", "values": [100.0] * len(kinds["spokes"])}]
    pair = b.compare(["m1", "m10"])["wheels"][0]
    assert [s["slug"] for s in pair["series"]] == ["m1", "m10"]


def test_progress_only_has_steps_that_beat_everything_before():
    when = lambda i, d: {"kind": "meta", "name": f"M{i}", "released": d}  # noqa: E731
    scores = [20, 10, 40, 40, 30, 60, 50, 55, 70, 65, 99]
    hella = "hellaswag@epoch-collected"
    b = board(*(res(hella, f"M{i}", float(s)) for i, s in enumerate(scores)), *(when(i, f"2024-{i + 1:02}-01") for i in range(10)), *(res(CLAIM, f"M{i}", float(i)) for i in range(10)))
    (line,) = b.progress()  # M10 has no known day, and claims are no progress
    assert [(p["date"], p["score"]) for p in line["points"]] == [("2024-01-01", 20.0), ("2024-03-01", 40.0), ("2024-06-01", 60.0), ("2024-09-01", 70.0)]
    assert line["human"]["score"] == 95 and line["until"] == "2024-10-01" and b.benchmark("hellaswag")["climb"] == line


def test_every_part_and_human_score_belongs_to_a_known_test():
    assert set(reg.PARTS) <= set(reg.TRACKS) and all(len(set(p.values())) == len(p) > 2 and reg.TRACKS[t]["unit"] == "%" for t, p in reg.PARTS.items())
    assert set(reg.HUMANS) <= set(reg.benchmarks()) and all(0 < h["score"] <= 100 and h["url"].startswith("https://arxiv.org/abs/") for h in reg.HUMANS.values())


def test_parts_are_read_as_published_and_nonsense_is_dropped():
    row = {"Non-Live Simple AST": "76.83%", "Live Acc": "79.79%", "Memory Acc": "N/A", "Multi Turn Acc": "0.0%", "Web Search Acc": "140"}
    assert sources.parts(BFCL, row) == {"Simple": 76.83, "Real requests": 79.79, "Conversation": 0.0}
    assert sources.parts(BFCL, {"Live Acc": "1"}) is None and sources.parts(GPQA, row) is None


def test_a_reader_that_learned_something_reads_again():
    old, new = ({"bfcl": {"at": d, "error": None}} for d in ("2026-12-25T10:00:00+00:00", "2026-12-26T10:00:00+00:00"))
    now = datetime(2026, 12, 26, 12, tzinfo=UTC)
    assert due(old, "bfcl", now) and not due(new, "bfcl", now)


# --------------------------------------------------------------- readers --
def _zip(**files):
    body = io.BytesIO()
    with zipfile.ZipFile(body, "w") as z:
        for name, text in files.items():
            z.writestr(name + ".csv", text)
    return body.getvalue()


def test_epoch_files():
    own, others = sources.read_epoch(_zip(
        model_metadata="model_version,date,organization,accessibility\ngpt-9_high,2026-01-01,OpenAI,API access\n",
        gpqa_diamond="Model version,mean_score,Best score (across scorers),stderr,Log viewer,Started at\ngpt-9_high,0.8,0.875,0.01,https://logs.example/x,2026-02-03T00:00:00Z\nempty,,,,,\n",
        os_world_external="Model version,Score,Source,Source link\ngpt-9,65.4,OS World,https://os-world.example\n",
        deepswe_external="Model version,Pass@1,95% CI half-width,Harness,Mean cost (USD)\ngpt-9,0.5,0.04,mini,2.5\n",
        btf3_external="Model version,Pooled score\ngpt-9,0.135\n"))
    first = next(r for r in own if r["kind"] == "result")
    assert (first["score"], first["lo"], first["hi"], first["date"], first["url"]) == (87.5, 85.54, 89.46, "2026-02-03", "https://logs.example/x")
    assert sum(r["kind"] == "result" for r in own) == 1  # the empty row is missing, not zero
    found = {r["track"].split("@")[0]: r for r in others}
    assert found["osworld"]["score"] == 65.4 and found["osworld"]["origin"] == "OS World"
    assert (found["deepswe"]["lo"], found["deepswe"]["hi"], found["deepswe"]["cost"], found["deepswe"]["setup"]) == (46.0, 54.0, 2.5, {"agent": "mini"})
    assert found["btf-3"]["score"] == 0.135
    with pytest.raises(sources.Unavailable):
        sources.read_epoch(b"<html>sorry</html>")


def test_other_readers():
    bfcl = sources.read_bfcl('Rank,Overall Acc,Model,Model Link,Total Cost ($),Latency Mean (s),Organization,License\n1,77.47%,Claude-X (FC),https://a.example/x,"1,086.55",4.38,Anthropic,Proprietary\n')
    assert (bfcl[0]["score"], bfcl[0]["cost"], bfcl[0]["latency"], bfcl[1]["open"]) == (77.47, 1086.55, 4.38, False)
    swe = sources.read_swebench({"leaderboards": [{"name": "Verified", "results": [
        {"name": "Agent + M", "resolved": 50.0, "tags": ["Model: https://huggingface.co/Qwen/Qwen3-8B"], "checked": True, "site": "javascript:alert(1)"},
        {"name": "Team", "resolved": 60.0, "tags": ["Model: a", "Model: b"]}, {"name": "None", "resolved": None, "tags": ["Model: a"]}]}, {"name": "Other", "results": [{}]}]})
    assert [(r["name"], r["hf"], r["url"]) for r in swe] == [("Qwen3-8B", "Qwen/Qwen3-8B", "https://www.swebench.com")]
    live = sources.read_livecode({"models": [], "performances": [{"model": "A", "pass@1": 100}, {"model": "A", "pass@1": 50}, {"model": "B", "pass@1": 100}]})
    assert [(r["name"], r["score"]) for r in live] == [("A", 75.0)]  # B answered fewer problems, which is another test
    vlm = sources.read_openvlm({"time": "20250917", "results": {"V": {"META": {"Method": ["V", ""], "Parameters": "7B", "OpenSource": "Yes"}, "OCRBench": {"Final Score": 700}, "MathVista": {"Overall": "N/A"}}}})
    assert [(r["kind"], r.get("score"), r.get("params_b")) for r in vlm] == [("result", 700.0, None), ("meta", None, 7.0)]


def test_values():
    assert sources.num("1,014.45") == 1014.45 and sources.num("N/A") is None and sources.num(float("nan")) is None and sources.num("") is None and sources.num(True) is None
    assert sources.result(GPQA, "A", 140.0) is None  # no percentage above a hundred
    assert sources.link("https://ok.example/x") and sources.link("javascript:x") is None


def test_the_packaged_archive_reads():
    rows = asyncio.run(sources.paperswithcode(None))
    assert len(rows) > 3000 and {r["track"] for r in rows} == {t for t in reg.TRACKS if t.endswith("@paperswithcode")}
    assert all(r.get("paper") for r in rows)


def test_downloads_try_again_then_give_up(monkeypatch):
    seen = []

    async def go(codes):
        seen.clear()

        def answer(_):
            seen.append(1)
            return httpx.Response(codes[min(len(seen), len(codes)) - 1], content=b"ok")
        async with httpx.AsyncClient(transport=httpx.MockTransport(answer)) as c:
            return await sources.get(c, "https://x.example")

    async def no_wait(_):
        return None
    monkeypatch.setattr(sources.asyncio, "sleep", no_wait)
    assert asyncio.run(go([503, 429, 200])) == b"ok" and len(seen) == 3
    for codes, tries in (([500], 4), ([404], 1)):
        with pytest.raises(sources.Unavailable):
            asyncio.run(go(codes))
        assert len(seen) == tries


# --------------------------------------------------------------- history --
def test_history_is_kept_and_failures_change_nothing(tmp_path, monkeypatch):
    answers = [[res(GPQA, "A", 70.0), res(GPQA, "B", 60.0)], [res(GPQA, "A", 75.0), res(GPQA, "B", 60.0)], sources.Unavailable("down"), [], [res(GPQA, "A", 70.0), res(GPQA, "B", 60.0)]]

    async def read(_):
        a = answers.pop(0)
        if isinstance(a, Exception):
            raise a
        return {"epoch": a, "epoch-collected": a}
    monkeypatch.setattr(sources, "read", read)
    f = ArenaFile(tmp_path / "arena.json")
    run = lambda: asyncio.run(f.refresh(["epoch"]))  # noqa: E731
    run()
    run()
    f = ArenaFile(tmp_path / "arena.json")  # from disk
    got = asyncio.run(f.board(list, list)).model("a")
    assert got["standing"][0]["best"]["score"] == 75.0 and [h["score"] for h in got["history"]] == [70.0, 70.0] and got["history"][0]["gone_at"]
    run()  # the source is down
    assert f.runs["epoch"]["error"] == "down" and f.runs["epoch"]["ok_at"]
    run()  # an answer that is suddenly empty is not believed either
    assert "incomplete" in f.runs["epoch"]["error"]
    assert asyncio.run(f.board(list, list)).model("a")["standing"][0]["best"]["score"] == 75.0
    run()  # an old score that comes back is current again
    assert asyncio.run(f.board(list, list)).model("a")["standing"][0]["best"]["score"] == 70.0


def test_when_a_source_is_read_again():
    at = datetime(2026, 1, 10, tzinfo=UTC)
    ago = lambda **k: (at - timedelta(**k)).isoformat()  # noqa: E731
    assert due({}, "bfcl", at)
    assert not due({"bfcl": {"at": ago(days=6)}}, "bfcl", at) and due({"bfcl": {"at": ago(days=7)}}, "bfcl", at)
    assert due({"bfcl": {"at": ago(hours=7), "error": "x"}}, "bfcl", at) and not due({"bfcl": {"at": ago(hours=1), "error": "x"}}, "bfcl", at)


def test_votes_and_dates_do_not_make_a_new_record():
    a, b = res("arena-text@lmarena", "A", 1500.0, votes=10, date="2026-01-01"), res("arena-text@lmarena", "A", 1500.0, votes=99, date="2026-02-01")
    assert record_id("lmarena", a) == record_id("lmarena", b) != record_id("lmarena", {**a, "score": 1501.0})


def test_a_new_shape_is_reported_not_guessed(monkeypatch):
    async def odd(_):
        raise KeyError("results")
    monkeypatch.setitem(sources.READERS, "bfcl", odd)
    with pytest.raises(sources.Unavailable, match="new shape"):
        asyncio.run(sources.read("bfcl"))


# ------------------------------------------------------------------- API --
@pytest.fixture
def client():
    b = board(res(GPQA, "A", 70.0, maker="One", hf="Qwen/A"), res(GPQA, "B", 60.0))
    app = FastAPI()
    app.include_router(router, prefix="/v1")
    app.dependency_overrides[get_board] = lambda: b
    return TestClient(app)


def test_api(client):
    for path in ("", "/slugs", "/categories/science", "/benchmarks", "/benchmarks/gpqa-diamond", "/models", "/models/a", "/compare?ids=a,b", f"/costs/{GPQA}", "/speed"):
        assert client.get("/v1/arena" + path).status_code == 200, path
    for path in ("/categories/x", "/benchmarks/x", "/models/x", "/costs/x"):
        assert client.get("/v1/arena" + path).status_code == 404, path
    for path in ("/compare?ids=1,2,3,4,5,6,7", "/models?per_page=5000", "/models?since=yesterday", "/models?access=maybe", "/models?max_price=-1"):
        assert client.get("/v1/arena" + path).status_code == 422, path
    assert client.get("/v1/arena/lookup?hf=Qwen/A").json() == {"slug": "a"} and client.get("/v1/arena/lookup?hf=Qwen/Z").json() == {"slug": None}
    assert client.get("/v1/arena/models?maker=one").json()["total"] == 1


def test_a_large_arena_is_quick():
    rows = [res(t, f"Model {i}", (i * 7 + n) % 100 + 0.5) for n, t in enumerate((GPQA, *reg.CATEGORIES["math"]["core"], "arena-coding@lmarena")) for i in range(6000)]
    began = time.perf_counter()
    b = board(*rows)
    b.overview()
    assert b.count == 30000 and time.perf_counter() - began < 15
    began = time.perf_counter()
    b.ranking("math", q="model 77")
    assert time.perf_counter() - began < 1 and len(json.dumps(b.ranking("math"))) < 200_000


def test_prices_come_from_the_store_as_they_are():
    class P:
        model_id, name, hf_id, prompt_usd_per_mtok, completion_usd_per_mtok, context_length, taken_at = "a/b", "A: B", None, 1.0, 2.0, 10, datetime(2026, 1, 1, tzinfo=UTC)
    assert price(P)["completion"] == 2.0 and price(P)["at"] == "2026-01-01"


def test_filter_counts_match_what_a_click_gives():
    b = board(*(res(GPQA, n, s, maker=m) for n, s, m in (("one", 0.9, "Acme"), ("two", 0.8, "Acme"), ("three", 0.7, "Other"))),
              sources.meta("one", open=True), sources.meta("two", open=False), sources.meta("three", open=True))
    assert b.model_list()["counts"]["maker"] == {"Acme": 2, "Other": 1}
    counts = b.model_list(maker="Acme")["counts"]
    assert counts["maker"] == {"Acme": 2, "Other": 1} and counts["access"] == {"open": 1, "closed": 1}
    assert b.model_list(maker="Acme", access="open")["total"] == 1 and counts["category"] == {"science": 2, "reasoning": 2}
