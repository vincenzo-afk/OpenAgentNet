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


def test_devpost_dates_and_map():
    from app.intel import hackathons
    s, e = hackathons.DevpostHackathons.dates("Oct 27 - Dec 22, 2026")
    assert (s.month, s.day, e.month, e.day, e.year) == (10, 27, 12, 22, 2026)
    s, e = hackathons.DevpostHackathons.dates("Dec 01 - 05, 2026")
    assert (s.day, e.day, e.month) == (1, 5, 12)
    s, e = hackathons.DevpostHackathons.dates("Dec 20 - Jan 10, 2027")
    assert s.year == 2026 and e.year == 2027
    assert hackathons.DevpostHackathons.dates("soon") == (None, None)
    m = hackathons.DevpostHackathons.map({
        "id": 1, "title": "X", "url": "https://x.devpost.com/", "displayed_location": {"location": "Online"},
        "submission_period_dates": "Oct 27 - Dec 22, 2026", "prize_amount": "$<span>120,000</span>",
        "themes": [{"name": "Machine Learning/AI"}], "organization_name": "Org"})
    assert m["prize"] == "$120,000" and m["format"] == "online" and m["themes"] == ["machine learning/ai"]
    assert hackathons.DevpostHackathons.map({"id": 2, "title": "Y", "url": "u", "invite_only": True}) is None
