"""Conference deadlines read from two open lists."""

import io
import tarfile
from datetime import UTC, date, datetime

import httpx
import pytest

from app.catalogue.connectors import SourceUnavailable
from app.intel import conferences as conf
from app.intel.hackathons import track_changes

HF = """
- title: ICML
  year: 2027
  link: https://old.example
  deadlines: [{type: paper, label: Paper, date: '2027-01-20 23:59:59', timezone: AoE}]
  tags: [machine-learning]
- title: Small
  year: 2027
  date: March 1-2, 2027
  deadline: '2026-12-30 12:00:00'
  timezone: UTC+2
  note: See <a href='https://x'>here</a>.
"""
CCF = """
- title: ICML
  description: International Conference on Machine Learning
  sub: AI
  confs:
  - {year: 2027, id: icml27, link: 'https://icml.cc', timezone: AoE, date: 'August 2-4, 2027', place: 'Rio, Brazil',
     timeline: [{abstract_deadline: '2027-01-14 23:59:59', deadline: '2027-01-22 23:59:59'}]}
  - {year: 2026, id: icml26, link: 'https://icml.cc', timezone: PT, date: 'July 6-11, 2026', place: Seoul,
     timeline: [{deadline: TBD}, {deadline: '2026-01-29 11:59:59', comment: Late round}]}
"""
NOW = datetime(2026, 12, 25, tzinfo=UTC)


def archive(name, text):
    out = io.BytesIO()
    with tarfile.open(fileobj=out, mode="w:gz") as tar:
        for path, body in ((name, text), ("repo/README.md", "- title: No"), (name.replace(".yml", "-bad.yml"), "a: [")):
            info = tarfile.TarInfo(path)
            info.size = len(body.encode())
            tar.addfile(info, io.BytesIO(body.encode()))
    return out.getvalue()


def client(hf=200, ccf=200):
    def handler(req):
        if "huggingface" in str(req.url):
            return httpx.Response(hf, content=archive("repo/src/data/conferences/a.yml", HF))
        return httpx.Response(ccf, content=archive("repo/conference/AI/icml.yml", CCF))
    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


@pytest.fixture(autouse=True)
def clean():
    conf._held.update(items=None, next=0.0)


@pytest.mark.asyncio
async def test_lists_are_merged_and_the_current_one_wins():
    items = {c["slug"]: c for c in await conf.load(client())}
    assert set(items) == {"icml-2027", "icml-2026", "small-2027"}
    icml = items["icml-2027"]
    assert icml["url"] == "https://icml.cc" and icml["starts_on"] == "2027-08-02" and icml["ends_on"] == "2027-08-04"
    assert icml["topics"] == ["artificial intelligence", "machine learning"]
    assert icml["deadlines"][0]["at"] == "2027-01-15T11:59:59+00:00"  # AoE is twelve hours behind UTC
    assert [d["label"] for d in items["icml-2026"]["deadlines"]] == ["Paper submission (Late round)"]
    assert items["small-2027"]["note"] == "See here." and items["small-2027"]["starts_on"] == "2027-03-01"


@pytest.mark.asyncio
async def test_views_and_search():
    items = await conf.load(client())
    opened = conf.select(items, "open", now=NOW)
    assert [(c["name"], c["next_deadline"]["kind"]) for c in opened] == [("Small 2027", "submission"), ("ICML 2027", "abstract")]
    assert [c["name"] for c in conf.select(items, "upcoming", now=NOW)] == ["Small 2027", "ICML 2027"]
    assert [c["name"] for c in conf.select(items, "past", now=NOW)] == ["ICML 2026"]
    assert [c["name"] for c in conf.select(items, "upcoming", "brazil machine", NOW)] == ["ICML 2027"]


@pytest.mark.asyncio
async def test_an_unreachable_list_does_not_empty_the_page():
    assert len(await conf.load(client(hf=500))) == 2
    conf._held["next"] = 0.0
    assert len(await conf.load(client(hf=500, ccf=500))) == 2
    conf._held.update(items=None, next=0.0)
    with pytest.raises(SourceUnavailable):
        await conf.load(client(500, 500))


@pytest.mark.parametrize(("text", "start", "end"), [
    ("Nov 29 - Dec 3, 2026", date(2026, 11, 29), date(2026, 12, 3)), ("January 4 – January 8, 2026", date(2026, 1, 4), date(2026, 1, 8)),
    ("May 9-14 (in-person) and 6-7 (virtual), 2026", date(2026, 5, 9), date(2026, 5, 14)), ("June 5, 2026", date(2026, 6, 5), date(2026, 6, 5)),
    ("December 30 - January 2, 2026", date(2026, 12, 30), date(2027, 1, 2)), ("TBD", None, None), ("June 2026", None, None),
])
def test_dates_in_words(text, start, end):
    assert conf.span(text, 2026) == (start, end)


@pytest.mark.parametrize(("name", "hours"), [("AoE", -12), ("UTC-8", -8), ("GMT+02", 2), ("UTC+5:30", 5.5), ("PST", -8), ("UTC", 0)])
def test_time_zones(name, hours):
    assert conf.zone(name).utcoffset(NOW).total_seconds() == hours * 3600


def test_unknown_time_zones_and_society_names():
    assert conf.zone("PT") is None and conf.zone("nowhere") is None and conf.zone(None) is None
    assert conf.parse({"title": "ACM SIGGRAPH", "year": 2027})["slug"] == conf.parse({"title": "SIGGRAPH", "year": 2027})["slug"]


def test_routes_answer(monkeypatch):
    from fastapi.testclient import TestClient

    from app.local import api

    async def down(*_):
        raise SourceUnavailable("no")

    c = TestClient(api.app)
    conf._held.update(items=[conf.parse({"title": "X", "year": 2020})], next=float("inf"))
    assert c.get("/v1/intel/conferences", params={"view": "past"}).json()["total"] == 1
    assert c.get("/v1/intel/conferences", params={"view": "odd"}).status_code == 422
    monkeypatch.setattr(conf, "listing", down)
    assert c.get("/v1/intel/conferences").status_code == 503


def test_the_old_word_for_in_person_is_not_a_change():
    row = type("Row", (), {"format": "in-person"})()
    assert track_changes(row, {"format": "offline"}) == [] and track_changes(row, {"format": "online"})


def test_events_saved_with_the_old_word_are_found_by_the_filter(tmp_path):
    from app.local.store import Row, Store

    s = Store(tmp_path / "c.json")
    s.events["a#1"] = Row(name="A", format="in-person")
    s._dirty = True
    s.save()
    again = Store(tmp_path / "c.json")
    again.load()
    assert again.events["a#1"].format == "offline"
