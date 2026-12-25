"""The arena in memory: every current result, sorted into tracks and models, and the questions asked of it.

Rules that hold everywhere here:

* scores are ranked and compared only inside one track (one benchmark, one source, one metric);
* a missing result stays missing: it is never a zero and never guessed;
* nothing is averaged across tracks except places (percentiles), and only for models with enough results;
* results that makers claim about themselves never decide a ranking.
"""

from __future__ import annotations

import re
from collections import Counter, defaultdict
from collections.abc import Iterable
from datetime import UTC, datetime
from statistics import median
from typing import Any

from app.arena import registry as reg
from app.arena.identity import first_key, maker, norm, resolve

Doc = dict[str, Any]
MIN_FIELD = 10  # a place among fewer models than this says too little to call something a strength
ROW = ("name", "score", "lo", "hi", "date", "url", "origin", "setup", "cost", "latency", "notes", "checked", "votes", "trained_on_test", "seen_at")


def percentile(rank: int, of: int) -> float | None:
    """100 for the best, 0 for the last."""
    return round(100 * (of - rank) / (of - 1), 1) if of > 1 else None


def _paged(items: list[Doc], page: int, per_page: int) -> Doc:
    return {"total": len(items), "page": page, "per_page": per_page, "pages": (len(items) + per_page - 1) // per_page,
            "items": items[(page - 1) * per_page: page * per_page]}


def frontier(points: list[Doc], better: str = "high") -> None:
    """Mark the points that no other point beats on both price and score."""
    sign = 1 if better == "high" else -1
    best = None
    for p in sorted(points, key=lambda p: (p["cost"], -sign * p["score"])):
        p["frontier"] = best is None or sign * p["score"] > best
        if p["frontier"]:
            best = sign * p["score"]


_FREE_TERMS = re.compile(r"^(apache|mit\b|bsd|isc\b|unlicense|cc0|cc-by-[234]|cc by [234]|cc-by-sa|openmdw|mpl|artistic)", re.I)


def terms_of(license_: str | None) -> str:
    """"free" for well-known licences that allow any use, "limits" for any other that is stated, "" when none is."""
    name = (license_ or "").strip()
    if not name or name.lower() in ("other", "unknown", "none", "noassertion"):
        return ""
    return "free" if _FREE_TERMS.match(name) else "limits"


class Board:
    def __init__(self, records: Iterable[Doc] = (), *, facts: Iterable[Doc] = (), prices: Iterable[Doc] = (), runs: Doc | None = None,
                 gone: Iterable[Doc] = ()):
        rows, old = [dict(r) for r in records], [dict(r) for r in gone]
        resolve([*rows, *old])
        self.runs = runs or {}
        self.models: dict[str, Doc] = {}
        self.tracks: dict[str, list[Doc]] = defaultdict(list)  # best row of each model, best first, with "rank"
        self.extra: dict[str, list[Doc]] = defaultdict(list)  # rows shown but not ranked
        self.by_model: dict[str, list[Doc]] = defaultdict(list)
        self.all_rows: dict[str, list[Doc]] = defaultdict(list)
        self.speeds: list[Doc] = []
        self.speed_by_model: dict[str, list[Doc]] = defaultdict(list)
        self.history: dict[str, list[Doc]] = defaultdict(list)
        self.count = 0
        self._orders: dict[str, list[Doc]] = {}
        self._overview: Doc | None = None
        self._progress: list[Doc] | None = None
        labels: dict[str, Counter[str]] = defaultdict(Counter)
        makers: dict[str, Counter[str]] = defaultdict(Counter)
        for r in rows:
            m = self.models.setdefault(r["key"], {"slug": r["key"], "hf": None, "released": None, "access": None, "license": None, "open": None, "params_b": None,
                                                  "context": None, "vram_gb": None, "catalogue": None, "price": None, "paper": None,
                                                  "modalities": None, "tools": None, "hardware": None, "formats": None})
            labels[r["key"]][r["label"]] += 1
            if r.get("maker"):
                makers[r["key"]][r["maker"]] += 1
            m["hf"] = m["hf"] or r.get("hf")
            if r["kind"] == "meta":
                for k in ("released", "access", "license", "open", "params_b"):
                    if m[k] is None:
                        m[k] = r.get(k)
            elif r["kind"] == "speed":
                self.speeds.append(r)
                self.speed_by_model[r["key"]].append(r)
            elif r["track"] in reg.TRACKS:
                self.count += 1
                self.all_rows[r["track"]].append(r)
                if r.get("paper"):
                    m["paper"] = m["paper"] or {"title": r.get("origin"), "url": r.get("url")}
                    m["released"] = m["released"] or r.get("date")
        for r in old:
            if r["kind"] == "result" and r["key"] in self.models:
                self.history[r["key"]].append(r)
        for track, found in self.all_rows.items():
            self._rank(track, found)
        with_data = self.by_model.keys() | self.speed_by_model.keys()
        self.models = {k: m for k, m in self.models.items() if k in with_data}  # names that only appear in a list of names are left out
        for key, m in self.models.items():
            # a written-out name such as "Claude Opus 4.5" reads better than "claude-opus-4-5"
            m["name"] = max(labels[key].items(), key=lambda x: (any(c.isupper() for c in x[0]), " " in x[0], x[1], x[0]))[0]
            m["maker"] = makers[key].most_common(1)[0][0] if makers[key] else maker(None, m["hf"]) if m["hf"] else None
            if m["open"] is None and m["access"]:
                m["open"] = m["access"].startswith("Open")
            m["results"], m["tracks"] = len(self.by_model[key]), len({r["track"] for r in self.by_model[key]})
            m["categories"] = list(dict.fromkeys(c for r in self.by_model[key] for c in self.facts_of(r["track"])["categories"]))
        self._add_facts(facts, prices)
        self.speeds.sort(key=lambda r: (r["unit"], r["hardware"], -r["rate"]))

    # ---------------------------------------------------------- building --
    def _rank(self, track: str, found: list[Doc]) -> None:
        low = reg.TRACKS[track]["better"] == "low"
        found.sort(key=lambda r: (r["score"] if low else -r["score"], r["label"].lower()))
        taken: set[str] = set()
        board = self.tracks[track]
        for r in found:
            self.by_model[r["key"]].append(r)
            if r.get("trained_on_test"):
                self.extra[track].append(r)
            elif r["key"] not in taken:
                taken.add(r["key"])
                r["rank"] = board[-1]["rank"] if board and board[-1]["score"] == r["score"] else len(board) + 1
                board.append(r)

    def _add_facts(self, facts: Iterable[Doc], prices: Iterable[Doc]) -> None:
        by_hf = {m["hf"].lower(): m for m in self.models.values() if m["hf"]}

        def find(hf: str | None, name: str | None) -> Doc | None:
            if hf and (m := by_hf.get(hf.lower())):
                return m
            m = self.models.get(first_key(hf.split("/")[-1], hf)) if hf else self.models.get(norm(name or ""))
            return None if m is None or m["paper"] else m

        for f in facts:
            if m := find(f.get("hf"), f.get("name")):
                m["catalogue"] = m["catalogue"] or f.get("slug")
                m["hf"] = m["hf"] or f.get("hf")
                for k in ("released", "license", "params_b", "context", "vram_gb", "modalities", "tools", "hardware", "formats"):
                    if m[k] is None:
                        m[k] = f.get(k)
                if m["open"] is None and f.get("hf"):
                    m["open"] = True  # its weights can be downloaded
        for p in prices:
            org, _, short = str(p.get("model_id") or "").partition("/")
            if not short or ":" in short or p.get("prompt") is None or p.get("completion") is None:
                continue  # ":free" and the like are other offers for the same model
            if m := (find(p["hf"], None) if p.get("hf") else None) or self.models.get(norm(short)) or self.models.get(norm(str(p.get("name") or "").split(": ")[-1])):
                if m["price"] is None and not m["paper"]:
                    m["price"] = {"input": p["prompt"], "output": p["completion"], "source": "OpenRouter", "url": f"https://openrouter.ai/{org}/{short}", "at": p.get("at")}
                    m["context"] = m["context"] or p.get("context")

    # ------------------------------------------------------------ pieces --
    @staticmethod
    def facts_of(track: str) -> Doc:
        return reg.benchmarks()[reg.TRACKS[track]["benchmark"]]

    def track_card(self, track: str) -> Doc:
        t, b = reg.TRACKS[track], self.facts_of(track)
        src = reg.SOURCES[t["source"]]
        return {**t, "name": b["name"], "source_name": src["name"], "source_url": src["url"], "license": src["license"], "tier_name": reg.TIERS[t["tier"]][0],
                "models": len(self.tracks.get(track, ())), "results": len(self.all_rows.get(track, ())), "read_at": (self.runs.get(t["source"]) or {}).get("ok_at")}

    def model_card(self, key: str) -> Doc:
        m = self.models[key]
        return {k: m[k] for k in ("slug", "name", "maker", "open", "released", "params_b", "price", "tracks", "results", "license", "context", "vram_gb")}

    def row(self, r: Doc, with_model: bool = True) -> Doc:
        out = {k: r[k] for k in ROW if r.get(k) is not None}
        out["rank"] = r.get("rank")
        # the SWE-bench team checked some of the entries itself; everything else has the level of its track
        out["tier"] = "independent" if r.get("checked") else reg.TRACKS[r["track"]]["tier"]
        if with_model:
            out["model"] = self.model_card(r["key"])
        return out

    def _wanted(self, key: str, *, q: str = "", maker: str = "", access: str = "", max_price: float | None = None, since: str = "", max_params: float | None = None,
                max_vram: float | None = None, min_context: float | None = None, terms: str = "", takes: str = "") -> bool:
        """Whether a model passes the filters. A model whose detail is unknown does not pass a filter on that detail."""
        m = self.models[key]
        return not ((q and not all(w in f"{m['name']} {m['maker'] or ''} {key}".lower() for w in q.lower().split()))
                    or (maker and (m["maker"] or "").lower() != maker.lower())
                    or (access and m["open"] is not (access == "open"))
                    or (max_price is not None and (m["price"] is None or m["price"]["output"] > max_price))
                    or (since and (m["released"] or "") < since)
                    or (max_params is not None and (m["params_b"] is None or m["params_b"] > max_params))
                    or (max_vram is not None and (m["vram_gb"] is None or m["vram_gb"] > max_vram))
                    or (min_context is not None and (m["context"] or 0) < min_context)
                    or (terms and terms_of(m["license"]) != terms)
                    or (takes and not (m["tools"] if takes == "tools" else takes in (m["modalities"] or ()))))

    def _option_counts(self, keys: Iterable[str], filters: Doc) -> dict[str, dict[str, int]]:
        """How many of these models each filter option would leave, given the other filters."""
        year = datetime.now(UTC).year
        steps: dict[str, list[Any]] = {"access": ["open", "closed"], "since": [str(year), str(year - 1), str(year - 2)], "max_price": [1, 5, 15],
                                       "max_params": [4, 10, 35, 100], "max_vram": [8, 16, 24, 48],
                                       "min_context": [128_000, 1_000_000], "terms": ["free", "limits"], "takes": ["image", "audio", "video", "tools"]}
        keys, out = list(dict.fromkeys(keys)), {}
        for name in (*steps, "maker"):
            rest = {k: v for k, v in filters.items() if k != name}
            left = [k for k in keys if self._wanted(k, **rest)] if rest else keys
            out[name] = ({str(o): sum(self._wanted(k, **{name: o}) for k in left) for o in steps[name]} if name in steps
                         else dict(Counter(self.models[k]["maker"] for k in left if self.models[k]["maker"])))
        return out

    def _makers(self, keys: Iterable[str]) -> list[str]:
        return [n for n, _ in Counter(self.models[k]["maker"] for k in keys if self.models[k]["maker"]).most_common(40)]

    # --------------------------------------------------------- questions --
    def overview(self) -> Doc:
        """Worked out once: a board never changes."""
        if self._overview is None:
            self._overview = self._count_up()
        return self._overview

    def _count_up(self) -> Doc:
        cats = []
        for c in reg.CATEGORIES.values():
            tracks = [t for t in self.tracks if c["slug"] in self.facts_of(t)["categories"]]
            top = self.ranking(c["slug"], per_page=3)
            cats.append({"slug": c["slug"], "name": c["name"], "family": c["family"], "about": c["about"], "benchmarks": len({reg.TRACKS[t]["benchmark"] for t in tracks}),
                         "models": len({r["key"] for t in tracks for r in self.tracks[t]}), "status": top["status"],
                         "top": [{"slug": x["model"]["slug"], "name": x["model"]["name"], "maker": x["model"]["maker"], "score": x["score"], "unit": x["unit"]} for x in top["items"]]})
        return {"counts": {"models": len(self.models), "results": self.count, "benchmarks": len({reg.TRACKS[t]["benchmark"] for t in self.tracks}), "speeds": len(self.speeds),
                           "sources": len([s for s in reg.SOURCES if any(reg.TRACKS[t]["source"] == s for t in self.tracks) or s == "llmperf" and self.speeds]), "categories": len(reg.CATEGORIES),
                           "tiers": {tier: sum(len(v) for t, v in self.all_rows.items() if reg.TRACKS[t]["tier"] == tier) for tier in reg.TIERS}},
                "categories": cats, "tiers": [{"slug": k, "name": n, "about": a} for k, (n, a) in reg.TIERS.items()], "sources": self.sources()}

    def sources(self) -> list[Doc]:
        n = Counter(reg.TRACKS[t]["source"] for t, v in self.all_rows.items() for _ in v)
        n["llmperf"] = sum(1 for r in self.speeds if r["unit"] == "tokens/s")
        return [{"slug": k, **{x: s[x] for x in ("name", "url", "license", "about")}, "results": n[k], "read_at": (self.runs.get(k) or {}).get("ok_at"),
                 "error": bool((self.runs.get(k) or {}).get("error"))} for k, s in reg.SOURCES.items()]

    def _order(self, c: Doc, core: list[str], need: int) -> list[Doc]:
        items: list[Doc] = []
        if not core or len(core) < need:
            return items
        places: dict[str, list[Doc]] = defaultdict(list)
        for t in core:
            for r in self.tracks[t]:
                places[r["key"]].append(r)
        single = len(c["core"]) == 1
        for key, rows in places.items():
            if len(rows) < need:
                continue
            spots = [percentile(r["rank"], len(self.tracks[r["track"]])) or 0.0 for r in rows]
            mean = round(sum(spots) / len(spots), 1)
            items.append({"key": key, "score": rows[0]["score"] if single else mean, "unit": reg.TRACKS[core[0]]["unit"] if single else "percentile",
                          "rows": rows, "order": rows[0]["rank"] if single else -mean})
        items.sort(key=lambda x: (x["order"], self.models[x["key"]]["name"].lower()))
        for i, x in enumerate(items):
            x["rank"] = items[i - 1]["rank"] if i and items[i - 1]["order"] == x["order"] else i + 1
        return items

    def _worth_it(self, items: list[Doc]) -> list[Doc]:
        priced = [x for x in items if self.models[x["key"]]["price"]]
        points = [{"cost": self.models[x["key"]]["price"]["output"], "score": -x["rank"]} for x in priced]
        frontier(points)
        return [x for x, p in zip(priced, points, strict=True) if p["frontier"]]

    def ranking(self, category: str, *, page: int = 1, per_page: int = 50, value: bool = False, **filters: Any) -> Doc:
        """``value`` leaves only models that no cheaper model beats, by the price of their answers."""
        c = reg.CATEGORIES[category]
        core = [t for t in c["core"] if len(self.tracks.get(t, ())) > 1]
        need = len(c["core"]) // 2 + 1 if c["core"] else 0
        tracks = sorted((t for t in self.tracks if category in self.facts_of(t)["categories"]), key=lambda t: (not reg.TRACKS[t]["ranked"], -len(self.tracks[t])))
        if category not in self._orders:
            self._orders[category] = self._order(c, core, need)
        items = self._orders[category]
        makers, counts = self._makers(x["key"] for x in items), self._option_counts((x["key"] for x in items), filters)
        shown = [x for x in items if self._wanted(x["key"], **filters)] if filters else items
        if value:
            shown = self._worth_it(shown)
        out = _paged(shown, page, per_page)
        out["items"] = [{"rank": x["rank"], "score": x["score"], "unit": x["unit"], "model": self.model_card(x["key"]),
                         "results": {r["track"]: self.row(r, False) for r in x["rows"]}} for x in out["items"]]
        if not c["core"] or not items:
            method = ("No trustworthy source runs the same test on many models of this kind, so there is no ranking." if tracks else "We found no source of results that we trust and may use.")
        elif len(c["core"]) == 1:
            method = "Ordered by the score of one test. Each model counts once, with its best setting."
        else:
            method = (f"The average place in {len(c['core'])} tests, from 0 (last) to 100 (first). Scores of different tests are never mixed. "
                      f"A model needs results in at least {need} of them. Each model counts once per test, with its best setting.")
        return {**out, "category": {k: c[k] for k in ("slug", "name", "family", "about")}, "status": "ranked" if items else "results" if tracks else "not-evaluated", "method": method,
                "core": [self.track_card(t) for t in c["core"]], "makers": makers, "counts": counts,
                "tracks": [{**self.track_card(t), "top": [self.row(r) for r in self.tracks[t][:3]]} for t in tracks]}

    def benchmark_card(self, slug: str) -> Doc:
        tracks = [t for t in self.tracks if reg.TRACKS[t]["benchmark"] == slug]
        return {**{k: reg.benchmarks()[slug][k] for k in ("slug", "name", "categories", "about", "size", "released", "license")},
                "tracks": len(tracks), "models": len({r["key"] for t in tracks for r in self.tracks[t]}), "results": sum(len(self.all_rows[t]) for t in tracks),
                "tiers": sorted({reg.TRACKS[t]["tier"] for t in tracks}, key=list(reg.TIERS).index), "metric": next((reg.TRACKS[t]["metric"] for t in tracks), None),
                "status": "evaluated" if tracks else "not-evaluated"}

    def benchmarks(self, *, q: str = "", category: str = "", tier: str = "", sort: str = "models", page: int = 1, per_page: int = 60) -> Doc:
        cards = [self.benchmark_card(s) for s, b in reg.benchmarks().items()
                 if (not category or category in b["categories"]) and all(w in f"{b['name']} {b['about']} {' '.join(b['categories'])}".lower() for w in q.lower().split())]
        cards = [c for c in cards if not tier or tier in c["tiers"]]
        cards.sort(key=lambda c: c["name"].lower())
        if sort != "name":
            cards.sort(key=lambda c: (c["released"] or "") if sort == "new" else c["models"], reverse=True)
        return _paged(cards, page, per_page)

    def benchmark(self, slug: str, *, track: str = "", every: bool = False, page: int = 1, per_page: int = 50, **filters: Any) -> Doc | None:
        if slug not in reg.benchmarks():
            return None
        order = list(reg.TIERS)
        tracks = sorted((t for t in self.tracks if reg.TRACKS[t]["benchmark"] == slug), key=lambda t: (not reg.TRACKS[t]["ranked"], order.index(reg.TRACKS[t]["tier"]), -len(self.tracks[t])))
        chosen = track if track in tracks else tracks[0] if tracks else None
        rows = (self.all_rows[chosen] if every else self.tracks[chosen] + self.extra[chosen]) if chosen else []
        makers, counts = self._makers(r["key"] for r in rows), self._option_counts((r["key"] for r in rows), filters)
        rows = [r for r in rows if self._wanted(r["key"], **filters)] if filters else rows
        out = _paged(rows, page, per_page)
        out["items"] = [self.row(r) for r in out["items"]]
        leaders = [r["key"] for r in rows if r.get("rank") and r.get("parts")][:10] if chosen and not every else []
        climb = next((p for p in self.progress() if p["track"] == chosen), None)
        return {**out, "wheel": self._parts_wheel(chosen, leaders) if leaders else None, "climb": climb, "benchmark": {**reg.benchmarks()[slug], "status": "evaluated" if tracks else "not-evaluated"}, "tracks": [self.track_card(t) for t in tracks], "track": chosen,
                "makers": makers, "counts": counts, "has_costs": bool(chosen and len(self._points(chosen)) >= 5)}

    def model_list(self, *, category: str = "", sort: str = "results", page: int = 1, per_page: int = 50, **filters: Any) -> Doc:
        keys = [k for k, m in self.models.items() if (not category or category in m["categories"]) and self._wanted(k, **filters)]
        by_name = sorted(keys, key=lambda k: self.models[k]["name"].lower())
        key = {"new": lambda k: self.models[k]["released"] or "", "results": lambda k: self.models[k]["tracks"]}.get(sort)
        if key:
            by_name.sort(key=key, reverse=True)
        elif sort == "price":
            by_name.sort(key=lambda k: self.models[k]["price"]["output"] if self.models[k]["price"] else float("inf"))
        elif sort == "size":
            by_name.sort(key=lambda k: self.models[k]["params_b"] or float("inf"))
        out = _paged(by_name, page, per_page)
        out["items"] = [{**self.model_card(k), "categories": self.models[k]["categories"][:4]} for k in out["items"]]
        pool = [k for k, m in self.models.items() if not category or category in m["categories"]]
        kinds = Counter(c for k, m in self.models.items() if self._wanted(k, **filters) for c in m["categories"])
        return {**out, "makers": self._makers(self.models), "counts": {**self._option_counts(pool, filters), "category": dict(kinds)}}

    def standing(self, key: str) -> list[Doc]:
        """The model's place in every track, with the best row of each."""
        out = []
        for track in dict.fromkeys(r["track"] for r in self.by_model.get(key, ())):
            mine = [r for r in self.by_model[key] if r["track"] == track]
            best = next((r for r in mine if r.get("rank")), mine[0])
            of = len(self.tracks[track])
            card = self.track_card(track)
            out.append({"track": card, "categories": self.facts_of(track)["categories"], "best": self.row(best, False), "of": of, "others": [self.row(r, False) for r in mine if r is not best][:30],
                        "percentile": percentile(best["rank"], of) if best.get("rank") and card["ranked"] else None})
        return sorted(out, key=lambda x: (x["percentile"] is None, -(x["percentile"] or 0), x["track"]["name"]))

    def model(self, key: str) -> Doc | None:
        if key not in self.models:
            return None
        places = self.standing(key)
        solid = [p for p in places if p["percentile"] is not None and p["of"] >= MIN_FIELD]
        low = [p for p in reversed(solid) if p["percentile"] < 35]
        return {**self.models[key], "standing": places, "strengths": [p["track"]["id"] for p in solid if p["percentile"] >= 80][:5], "weaknesses": [p["track"]["id"] for p in low[:5]],
                "missing": self._not_tested(key), "wheels": self.wheels([key]),
                "speeds": [self.speed_row(r, False) for r in self.speed_by_model.get(key, ())][:40],
                "history": [{**self.row(r, False), "benchmark": self.facts_of(r["track"])["name"], "unit": reg.TRACKS[r["track"]]["unit"], "gone_at": r.get("gone_at")}
                            for r in sorted(self.history.get(key, ()), key=lambda r: str(r.get("gone_at")), reverse=True) if r["track"] in reg.TRACKS][:50]}

    def _not_tested(self, key: str) -> list[str]:
        """Kinds of tests with a ranking that this model is not in, for general models only: nobody expects a music model to write code."""
        have = set(self.models[key]["categories"])
        if not have & {"chat", "reasoning", "language"}:
            return []
        return [c["name"] for c in reg.CATEGORIES.values() if c["core"] and c["family"] in ("Language", "Code", "Agents") and c["slug"] not in have]

    # ----------------------------------------------------------- charts --
    @staticmethod
    def _wheel(ident: str, name: str, note: str, spokes: list[Doc], series: list[Doc]) -> Doc:
        return {"id": ident, "name": name, "note": note, "spokes": spokes, "series": series}

    def _middle(self, columns: list[list[float]]) -> Doc:
        return {"slug": None, "name": "The middle model", "values": [round(median(c), 1) if c else None for c in columns]}

    def _parts_wheel(self, track: str, keys: Iterable[str], middle: bool = False) -> Doc | None:
        """The parts of one test, for models whose best result comes with them."""
        have = {r["key"]: r["parts"] for r in self.tracks.get(track, ()) if r.get("parts")}
        mine = [k for k in keys if k in have]
        if not mine:
            return None
        # a part that none of them was tested on is no spoke
        names = [n for n in reg.PARTS.get(track, {}).values() if any(n in have[k] for k in mine)]
        if len(names) < 3:
            return None
        series = [{"slug": k, "name": self.models[k]["name"], "values": [have[k].get(n) for n in names]} for k in mine]
        if middle and len(have) >= MIN_FIELD:
            series.append(self._middle([[p[n] for p in have.values() if n in p] for n in names]))
        card = self.track_card(track)
        return self._wheel(track, card["name"], f"The parts of {card['name']}, in per cent. Source: {card['source_name']}.", [{"name": n} for n in names], series)

    def _tests_wheel(self, keys: list[str], middle: bool = False) -> Doc | None:
        """Scores in the biggest tests that all of these models took."""
        best = {t: {r["key"]: r["score"] for r in rows} for t, rows in self.tracks.items()
                if reg.TRACKS[t]["ranked"] and reg.TRACKS[t]["unit"] == "%" and reg.TRACKS[t]["better"] == "high" and reg.TRACKS[t]["tier"] != "estimated" and len(rows) >= MIN_FIELD}
        chosen: dict[str, str] = {}  # one source per benchmark
        for t in sorted((t for t in best if all(k in best[t] for k in keys)), key=lambda t: -len(best[t])):
            chosen.setdefault(reg.TRACKS[t]["benchmark"], t)
        tests = sorted(list(chosen.values())[:12], key=lambda t: (self.facts_of(t)["categories"][0], self.facts_of(t)["name"]))
        if len(tests) < 3:
            return None
        series = [{"slug": k, "name": self.models[k]["name"], "values": [best[t][k] for t in tests]} for k in keys]
        if middle:
            series.append(self._middle([list(best[t].values()) for t in tests]))
        return self._wheel("tests", "Tests", "Scores in per cent. Each line of the wheel is a test of its own, so compare models along one line, not one line with another.",
                           [{"name": self.facts_of(t)["name"], "href": f"/benchmarks/{reg.TRACKS[t]['benchmark']}?track={t}"} for t in tests], series)

    def _kinds_wheel(self, keys: list[str]) -> Doc | None:
        """The average place per kind of test, in the tests that all of these models took."""
        places: dict[str, dict[str, list[float]]] = defaultdict(lambda: defaultdict(list))
        for t, rows in self.tracks.items():
            spots = {r["key"]: r["rank"] for r in rows} if reg.TRACKS[t]["ranked"] and len(rows) >= MIN_FIELD else {}
            if all(k in spots for k in keys):
                for c in self.facts_of(t)["categories"]:
                    for k in keys:
                        places[c][k].append(percentile(spots[k], len(rows)) or 0.0)
        kinds = sorted((c for c in reg.CATEGORIES if c in places), key=lambda c: -len(places[c][keys[0]]))[:12]
        kinds = [c for c in reg.CATEGORIES if c in kinds]
        if len(kinds) < 3:
            return None
        series = [{"slug": k, "name": self.models[k]["name"], "values": [round(sum(places[c][k]) / len(places[c][k]), 1) for c in kinds]} for k in keys]
        return self._wheel("kinds", "Places", "The average place among all tested models: 100 is first, 0 is last, 50 is the middle.",
                           [{"name": reg.CATEGORIES[c]["name"], "href": f"/arena/{c}"} for c in kinds], series)

    def wheels(self, keys: list[str]) -> list[Doc]:
        alone = len(keys) == 1
        parts = [w for t in sorted(reg.PARTS, key=lambda t: -len(self.tracks.get(t, ()))) if (w := self._parts_wheel(t, keys, alone)) and (alone or len(w["series"]) > 1)]
        return [w for w in ((self._tests_wheel(keys, alone), self._kinds_wheel(keys), *parts) if keys else ()) if w]

    def _climb(self, track: str) -> list[Doc]:
        """Each result that was the best so far, by the day its model came out."""
        out: list[Doc] = []
        dated = sorted((self.models[r["key"]]["released"], -r["score"], r["key"]) for r in self.tracks.get(track, ()) if self.models[r["key"]]["released"])
        for day, minus, key in dated:
            if not out or -minus > out[-1]["score"]:
                if out and out[-1]["date"] == day:
                    out.pop()
                out.append({"date": day, "score": -minus, "slug": key, "name": self.models[key]["name"]})
        return out

    def progress(self) -> list[Doc]:
        """The best published score over time, one line per benchmark. Worked out once."""
        if self._progress is None:
            lines: dict[str, Doc] = {}
            for t, rows in sorted(self.tracks.items(), key=lambda x: -sum(1 for r in x[1] if self.models[r["key"]]["released"])):
                card = reg.TRACKS[t]
                if card["unit"] != "%" or card["better"] != "high" or card["tier"] in ("official", "estimated") or card["benchmark"] in lines:
                    continue
                steps, dates = self._climb(t), [d for r in rows if (d := self.models[r["key"]]["released"])]
                if len(dates) < MIN_FIELD or len(steps) < 3:
                    continue
                facts = self.facts_of(t)
                lines[card["benchmark"]] = {"benchmark": card["benchmark"], "track": t, "name": facts["name"], "source": reg.SOURCES[card["source"]]["name"], "models": len(dates), "until": max(dates),
                                            "family": reg.CATEGORIES[facts["categories"][0]]["family"], "human": reg.HUMANS.get(card["benchmark"]), "points": steps}
            self._progress = list(lines.values())
        return self._progress

    def compare(self, keys: list[str]) -> Doc:
        keys = [k for k in dict.fromkeys(keys) if k in self.models]
        rows: list[Doc] = []
        profile: dict[str, dict[str, list[float]]] = defaultdict(lambda: defaultdict(list))
        lead: Counter[str] = Counter()
        for track, board in self.tracks.items():
            mine = {r["key"]: r for r in board if r["key"] in keys}
            shown = {**{r["key"]: r for r in reversed(self.extra[track]) if r["key"] in keys}, **mine}
            if not shown:
                continue
            card, leader, close = self.track_card(track), None, False
            if len(mine) > 1 and card["ranked"]:
                first, second = sorted(mine.values(), key=lambda r: r["rank"])[:2]
                if first["score"] != second["score"]:
                    leader = first["key"]
                    good, bad = (first, second) if card["better"] == "high" else (second, first)
                    close = good.get("lo") is not None and bad.get("hi") is not None and good["lo"] <= bad["hi"]
                    lead[leader] += not close
            if len(mine) == len(keys) and card["ranked"] and len(board) >= MIN_FIELD:
                for c in self.facts_of(track)["categories"]:
                    for k, r in mine.items():
                        profile[c][k].append(percentile(r["rank"], len(board)) or 0.0)
            rows.append({"track": card, "categories": self.facts_of(track)["categories"], "shared": len(mine), "leader": leader, "close": close,
                         "results": {k: {**self.row(r, False), "percentile": percentile(r["rank"], len(board)) if r.get("rank") and card["ranked"] else None} for k, r in shown.items()}})
        rows.sort(key=lambda x: (-x["shared"], not x["track"]["ranked"], x["track"]["name"]))
        both = sum(1 for x in rows if x["shared"] > 1 and x["track"]["ranked"])
        shape = [{"category": reg.CATEGORIES[c]["name"], "tests": len(next(iter(v.values()))), "places": {k: round(sum(x) / len(x), 1) for k, x in v.items()}} for c, v in profile.items()]
        speeds = defaultdict(dict)
        for k in keys:
            for r in self.speed_by_model.get(k, ()):
                name = f"{r['hardware']} · {r['setup'].get('precision', '')}"
                if k not in speeds[name] or speeds[name][k]["rate"] < r["rate"]:
                    speeds[name][k] = self.speed_row(r, False)
        return {"models": [{**self.models[k], "leads": lead[k]} for k in keys], "rows": rows, "shared": both,
                "profile": shape if len(keys) > 1 and len(shape) >= 3 else [], "wheels": self.wheels(keys) if len(keys) > 1 else [], "speeds": [{"setup": n, "results": v} for n, v in sorted(speeds.items()) if len(v) > 1]}

    def _points(self, track: str) -> list[Doc]:
        rows = self.tracks.get(track, [])
        paid: list[Doc] = []
        for r in self.all_rows.get(track, []):  # best first; the best run may have no cost while another run has one
            if (r.get("cost") or 0) > 0 and not r.get("trained_on_test") and all(p["key"] != r["key"] for p in paid):
                paid.append(r)
        measured = len(paid) >= 5
        out = []
        for r in paid if measured else rows:
            price = r["cost"] if measured else (self.models[r["key"]]["price"] or {}).get("output")
            if price:
                out.append({"slug": r["key"], "name": self.models[r["key"]]["name"], "maker": self.models[r["key"]]["maker"], "score": r["score"], "cost": price,
                            "setup": r.get("setup"), "measured": measured})
        return out

    def costs(self, track: str) -> Doc | None:
        if track not in reg.TRACKS:
            return None
        points, card = self._points(track), self.track_card(track)
        frontier(points, card["better"])
        measured = bool(points and points[0]["measured"])
        return {"track": card, "points": sorted(points, key=lambda p: p["cost"]), "measured": measured, "left_out": card["models"] - len(points),
                "axis": "US$ as reported with the result" if measured else "US$ per million output tokens (OpenRouter list price)"}

    def speed_row(self, r: Doc, with_model: bool = True) -> Doc:
        out = {k: r.get(k) for k in ("hardware", "unit", "rate", "first_ms", "memory_gb", "setup", "url")}
        return {**out, "model": self.model_card(r["key"])} if with_model else out

    def speed(self, *, unit: str = "tokens/s", hardware: str = "", precision: str = "", q: str = "", page: int = 1, per_page: int = 50) -> Doc:
        rows = [r for r in self.speeds if r["unit"] == unit]
        places = list(dict.fromkeys(r["hardware"] for r in rows))
        chosen = hardware if hardware in places else places[0] if places else None
        rows = [r for r in rows if r["hardware"] == chosen]
        kinds = sorted({r["setup"].get("precision") or "" for r in rows} - {""})
        rows = [r for r in rows if (not precision or r["setup"].get("precision") == precision) and self._wanted(r["key"], q=q)]
        out = _paged(rows, page, per_page)
        out["items"] = [self.speed_row(r) for r in out["items"]]
        return {**out, "hardware": chosen, "choices": places, "precisions": kinds, "unit": unit}

    def slugs(self) -> Doc:
        """Addresses for the sitemap: methods that appear in a single paper are left out."""
        return {"models": [k for k, m in self.models.items() if not m["paper"] and m["tracks"]], "benchmarks": list(reg.benchmarks()), "categories": list(reg.CATEGORIES)}

    def lookup(self, hf: str = "", name: str = "") -> str | None:
        key = first_key(hf.split("/")[-1], hf) if hf else norm(name)
        return key if key in self.models and self.models[key]["tracks"] else None
