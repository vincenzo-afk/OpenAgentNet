"""Ecosystem-intelligence modules: parsing and rules that need no database."""

from datetime import UTC, datetime, timedelta

import pytest

from app.catalogue.connectors import HuggingFaceDatasets, SourceUnavailable, card_links
from app.catalogue.taxonomy import validate_attributes
from app.intel import hackathons, papers, prompts, releases
from app.models.intel import Hackathon

ARXIV = """<?xml version="1.0" encoding="UTF-8"?>
<feed xmlns="http://www.w3.org/2005/Atom" xmlns:arxiv="http://arxiv.org/schemas/atom">
  <entry>
    <id>http://arxiv.org/abs/2401.01234v2</id>
    <updated>2024-02-01T00:00:00Z</updated>
    <published>2024-01-03T10:00:00Z</published>
    <title>Retrieval-Augmented   Agents for
      Tool Use</title>
    <summary>We study an agent. Code: https://github.com/acme/rag-agent.</summary>
    <author><name>Ada Lovelace</name><arxiv:affiliation>Univ X</arxiv:affiliation></author>
    <author><name>Alan Turing</name></author>
    <arxiv:doi>10.1000/xyz</arxiv:doi>
    <link title="pdf" href="http://arxiv.org/pdf/2401.01234v2"/>
    <category term="cs.CL"/><category term="cs.IR"/>
  </entry>
</feed>"""


def test_parse_arxiv_keeps_source_dates_and_links():
    [p] = papers.parse_arxiv(ARXIV)
    assert p["arxiv_id"] == "2401.01234" and p["slug"] == "arxiv-2401.01234"
    assert p["title"] == "Retrieval-Augmented Agents for Tool Use"
    assert p["authors"] == ["Ada Lovelace", "Alan Turing"] and p["affiliations"] == ["Univ X"]
    assert p["published_at"] < p["source_updated_at"]
    assert p["pdf_url"].startswith("https://") and p["code_urls"] == ["https://github.com/acme/rag-agent"]
    assert {"rag", "agents", "nlp"} <= set(p["topics"])


def test_parse_arxiv_rejects_entity_declarations():
    with pytest.raises(SourceUnavailable):
        papers.parse_arxiv('<?xml version="1.0"?><!DOCTYPE x [<!ENTITY a "b">]><feed/>')


def test_release_flags_come_from_note_wording_only():
    rel = releases.map_release({"tag_name": "v2.0.0", "body": "## Breaking changes\n- drop py3.8\n## Bug fixes",
                                "html_url": "https://github.com/a/b/releases/v2", "published_at": "2024-01-01T00:00:00Z"})
    assert rel["flags"] == ["breaking"] and releases.sections(rel["notes"]) == ["Breaking changes", "Bug fixes"]
    assert releases.map_release({"tag_name": "v1", "draft": True}) is None
    assert releases.map_release({"tag_name": "v1", "prerelease": True})["kind"] == "prerelease"
    assert releases.flags("Fixed a typo") == []


def test_card_links_reads_arxiv_and_base_model():
    out = card_links(["arxiv:2401.01234", "base_model:quantized:meta-llama/llama-3.1-8b", "gguf"])
    assert out == {"arxiv_ids": ["2401.01234"], "base_model": "meta-llama/llama-3.1-8b", "base_relation": "quantized"}


def test_hf_dataset_mapping_and_empty_cards():
    rec = HuggingFaceDatasets.map({"id": "org/data", "downloads": 5, "tags": [
        "license:cc-by-4.0", "modality:text", "task_categories:question-answering", "size_categories:10k<n<100k",
        "format:parquet", "language:en", "arxiv:1609.07843"]})
    a = rec["attributes"]
    assert rec["resource_type"] == "datasets" and rec["license"] == "cc-by-4.0"
    assert a["size_category"] == "10k<n<100k" and a["formats"] == ["parquet"] and a["arxiv_ids"] == ["1609.07843"]
    assert validate_attributes(["datasets"], a)["tasks"] == ["question-answering"]
    assert HuggingFaceDatasets.map({"id": "org/empty", "tags": []}) is None


def test_prompt_variables_are_ordered_and_unique():
    assert prompts.variables("{{a}} and {{ b }} then {{a}} {{9bad}}") == ["a", "b"]
    assert all(p["category"] in prompts.CATEGORIES for p in prompts.SEED)


def _h(**kw):
    return Hackathon(slug="x", name="X", organizer="O", url="https://x", cancelled=False, **kw)


def test_hackathon_phase_from_dates():
    now = datetime(2026, 6, 1, tzinfo=UTC)
    d = timedelta(days=1)
    assert hackathons.phase(_h(starts_at=now + 10 * d, registration_deadline=now + 5 * d), now) == "registration-open"
    assert hackathons.phase(_h(starts_at=now + 10 * d), now) == "upcoming"
    assert hackathons.phase(_h(starts_at=now - d, ends_at=now + d), now) == "running"
    assert hackathons.phase(_h(starts_at=now - 5 * d, submission_deadline=now - d, ends_at=now + d), now) == "judging"
    assert hackathons.phase(_h(ends_at=now - d), now) == "ended"
    assert hackathons.phase(_h(), now) == "dates-unknown"
    h = _h(starts_at=now)
    h.cancelled = True
    assert hackathons.phase(h, now) == "cancelled"


def test_ics_has_one_entry_per_known_date():
    cal = hackathons.ics([{"slug": "a", "name": "A, b", "starts_at": "2026-06-01T00:00:00+00:00",
                           "ends_at": "2026-06-02T00:00:00+00:00", "registration_deadline": None,
                           "submission_deadline": "2026-06-02T00:00:00+00:00"}], "https://site")
    assert cal.count("BEGIN:VEVENT") == 2 and "SUMMARY:A\\, b" in cal and cal.endswith("\r\n")


def test_kaggle_mapping():
    e = hackathons.KaggleCompetitions.map({"ref": "https://www.kaggle.com/competitions/titanic", "title": "Titanic",
                                           "deadline": "2030-01-01T00:00:00Z", "reward": "Knowledge",
                                           "tags": [{"name": "Tabular"}]})
    assert e["source_id"] and e["ends_at"].year == 2030 and e["themes"] == ["tabular"] and e["format"] == "online"


def test_prompt_diff_marks_added_and_removed_lines():
    lines = prompts.diff("a\nb\nc", "a\nB\nc\nd")
    assert [(x["op"], x["text"]) for x in lines] == [(" ", "a"), ("-", "b"), ("+", "B"), (" ", "c"), ("+", "d")]


def test_ics_adds_reminders_only_for_deadlines():
    cal = hackathons.ics([{"slug": "a", "name": "A", "starts_at": "2026-06-01T00:00:00+00:00", "ends_at": None,
                           "registration_deadline": "2026-05-20T00:00:00+00:00", "submission_deadline": None}], "https://s")
    assert cal.count("BEGIN:VEVENT") == 2 and cal.count("BEGIN:VALARM") == 1 and "TRIGGER:-P2D" in cal


def test_template_folder_links_instead_of_copying():
    from app.catalogue.connectors import FlowiseTemplates, LangflowTemplates
    from app.catalogue.service import prepare

    entry = {"name": "CSV Agent.json", "path": "packages/server/marketplaces/chatflows/CSV Agent.json",
             "html_url": "https://github.com/FlowiseAI/Flowise/blob/main/packages/server/marketplaces/chatflows/CSV%20Agent.json"}
    rec = FlowiseTemplates.__new__(FlowiseTemplates).map(entry, {"description": "Analyse CSV", "nodes": [{}, {}],
                                                                 "usecases": ["Data"]}, "packages/server/marketplaces/chatflows")
    assert rec["website_url"] == entry["html_url"] and rec["attributes"] == {"platform": ["flowise"], "import_format": "json", "nodes": 2}
    assert rec["license"] is None  # the Flowise repo reports no single SPDX licence
    prepare(rec)
    lf = LangflowTemplates.__new__(LangflowTemplates)
    assert len(lf.nodes({"data": {"nodes": [{}, {}, {}]}})) == 3


CONTEST = {"id": 7, "title": "Speech  Challenge 2030", "published": True, "competition_type": "competition", "participants_count": 40,
           "description": "Recognise speech", "created_by": "lab", "reward": "$500", "tags": [{"name": "Audio"}, {"name": "Other"}],
           "phases": [{"start": "2030-01-01T00:00:00Z", "end": "2030-02-01T00:00:00Z"},
                      {"start": "2030-02-01T00:00:00Z", "end": "2090-03-01T00:00:00Z"}]}


def test_codabench_competitions_need_an_end_and_are_no_homework():
    from app.intel.hackathons import CodabenchCompetitions as C

    m = C.map(CONTEST)
    assert m["name"] == "Speech Challenge 2030" and m["starts_at"].month == 1 and m["ends_at"].year == 2090
    assert m["themes"] == ["machine learning", "audio"] and m["source_id"] == "7"
    assert C.map(CONTEST | {"phases": [*CONTEST["phases"], {"start": "2030-01-01T00:00:00Z", "end": None}]}) is None
    assert C.map(CONTEST | {"phases": [{"start": "2020-01-01T00:00:00Z", "end": "2020-02-01T00:00:00Z"}]}) is None
    assert C.map(CONTEST | {"published": False}) is None
    assert C.serious(CONTEST)
    assert not C.serious(CONTEST | {"participants_count": 3})
    assert not C.serious(CONTEST | {"description": "Homework 3 for the course"})


async def test_a_competition_that_is_gone_does_not_stop_the_others():
    import httpx

    from app.intel.hackathons import CodabenchCompetitions

    now = datetime.now(UTC).isoformat()

    def answer(req):
        if req.url.path.endswith("/public/"):
            if req.url.params["page"] != "1":
                return httpx.Response(404)
            return httpx.Response(200, json={"results": [CONTEST | {"id": n, "created_when": now} for n in (7, 8)]})
        return httpx.Response(404) if req.url.path.endswith("/8/") else httpx.Response(200, json=CONTEST)

    async with httpx.AsyncClient(transport=httpx.MockTransport(answer)) as client:
        assert [e["source_id"] for e in await CodabenchCompetitions(client).fetch()] == ["7"]


def test_dify_template_map():
    from app.catalogue.connectors import DifyTemplates
    c = DifyTemplates.__new__(DifyTemplates)
    data = {"kind": "app", "app": {"name": "Translator", "mode": "workflow", "description": "Translate code"},
            "workflow": {"graph": {"nodes": [{"id": 1}, {"id": 2}]}}}
    r = c.map({"name": "Translator.yml", "path": "DSL/Translator.yml", "html_url": "https://g/x"}, data, "DSL")
    assert r["slug"] == "dify-template-translator" and r["attributes"]["nodes"] == 2
    assert r["attributes"]["import_format"] == "yaml" and r["information_status"] == "community"
    r2 = c.map({"name": "Agent工具调用.yml", "path": "DSL/Agent工具调用.yml"}, {"kind": "app"}, "DSL")
    assert r2["slug"].startswith("dify-template-agent-") and len(r2["slug"]) > len("dify-template-agent-")
    assert c.map({"name": "x.yml", "path": "p"}, {"kind": "plugin"}, "DSL") is None


def test_unstop_and_hackerearth_map():
    from app.intel import hackathons
    u = hackathons.UnstopHackathons.map({
        "id": 5, "title": "AI Jam", "seo_url": "https://unstop.com/hackathons/ai-jam-5", "visibility": "public",
        "region": "online", "organisation": {"name": "DTU"}, "end_date": "2027-01-03T00:33:00+05:30",
        "regnRequirements": {"start_regn_dt": "2026-12-17T00:00:00+05:30", "end_regn_dt": "2026-12-26T00:35:29+05:30",
                             "min_team_size": 1, "max_team_size": 4},
        "prizes": [{"cash": 5000, "currencyCode": "INR"}, {"cash": 2000}], "isPaid": False,
        "filters": [{"type": "eligible", "name": "Undergraduate"}], "required_skills": [{"skill": "Python"}]})
    assert u["starts_at"] is None and u["registration_deadline"].isoformat() == "2026-12-25T19:05:29+00:00"
    assert u["prize"] == "INR 7,000 in cash prizes" and u["team_size"] == "1-4" and u["individuals"] is True
    assert u["themes"] == ["python"] and u["free"] is True and u["format"] == "online"
    h = hackathons.HackerEarthHackathons.map({
        "title": "ContextCon", "url": "https://www.hackerearth.com/challenges/hackathon/contextcon/",
        "start_utc_tz": "2026-11-07 13:30:00+00:00", "end_utc_tz": "2027-01-17 17:30:00+00:00",
        "description": "\n\u00a0 Meko solves ..", "college": False})
    assert h["source_id"] == "contextcon" and h["ends_at"].year == 2027 and h["description"] == "Meko solves"
    assert hackathons.HackerEarthHackathons.map({"title": "Quiz", "url": "https://www.hackerearth.com/challenges/competitive/x/"}) is None


def test_uci_and_kaggle_dataset_map():
    from app.catalogue.connectors import KaggleDatasets, UCIDatasets
    u = UCIDatasets.map({"uci_id": 53, "name": "Iris", "abstract": "Fisher 1936.", "characteristics": ["Tabular"],
                         "tasks": ["Classification"], "num_instances": 150, "num_features": 4,
                         "data_url": "https://archive.ics.uci.edu/static/public/53/data.csv",
                         "last_updated": "Tue Sep 12 2023", "creators": ["R. A. Fisher"], "dataset_doi": "10.24432/C56C76"})
    assert u["slug"] == "uci-53-iris" and u["attributes"]["modalities"] == ["tabular"]
    assert u["attributes"]["size_category"] == "n<1k" and u["version"] == "2023-09-12" and u["license"] is None
    assert UCIDatasets.map({"uci_id": 1}) is None
    k = KaggleDatasets.map({"ref": "owner/cool-data", "title": "Cool", "licenseName": "CC0: Public Domain",
                            "downloadCount": 10, "currentVersionNumber": 3, "tags": [{"name": "NLP"}]})
    assert k["slug"] == "kaggle-owner-cool-data" and k["license"] == "cc0-1.0" and k["version"] == "3"
    assert k["tags"] == ["nlp"] and KaggleDatasets.map({"ref": "bad", "title": "x"}) is None


def test_parse_scholar_never_keeps_tldr():
    from app.intel.papers import parse_scholar
    out = parse_scholar({"url": "https://s2/x", "citationCount": 10, "influentialCitationCount": 2, "referenceCount": 3,
                         "tldr": {"text": "machine summary"},
                         "references": [{"paperId": "a", "title": "Attention", "year": 2017,
                                         "externalIds": {"ArXiv": "1706.03762"}}, {"title": None}]})
    assert out["citations"] == 10 and out["influential_citations"] == 2 and out["reference_count"] == 3
    assert out["references"] == [{"title": "Attention", "year": 2017, "arxiv_id": "1706.03762", "doi": None, "s2_id": "a"}]
    assert "tldr" not in out and "machine summary" not in str(out)


def test_parse_changelog_formats():
    from app.intel.releases import parse_changelog
    text = """# Changelog
## [Unreleased]
- wip
## [2.0.0] - 2026-06-07
### Removed
- Breaking: dropped py3.8
## v1.1.0 (6th December, 2024)
- Security fix for CVE-2024-1
## 1.0.0
- first
"""
    e = parse_changelog(text, "https://github.com/o/r/blob/HEAD/CHANGELOG.md")
    assert [x["tag"] for x in e] == ["2.0.0", "1.1.0", "1.0.0"]
    assert e[0]["published_at"].date().isoformat() == "2026-06-07" and "breaking" in e[0]["flags"]
    assert e[1]["published_at"].date().isoformat() == "2024-12-06" and "security" in e[1]["flags"]
    assert e[2]["published_at"] is None and e[0]["source"] == "changelog" and e[0]["kind"] == "changelog"
