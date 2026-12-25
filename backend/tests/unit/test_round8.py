from datetime import UTC, datetime
from types import SimpleNamespace

from app.intel.hackathons import track_changes


def test_track_changes_records_deadline_prize_and_cancel():
    row = SimpleNamespace(starts_at=datetime(2026, 1, 1, tzinfo=UTC), ends_at=None,
                          registration_deadline=datetime(2026, 1, 1, tzinfo=UTC), submission_deadline=None,
                          prize="$1,000", prize_usd=1000, format="online", city=None, country=None, cancelled=False)
    new = {"starts_at": datetime(2026, 1, 1, tzinfo=UTC), "registration_deadline": datetime(2026, 1, 8, tzinfo=UTC),
           "prize": "$5,000", "prize_usd": 5000, "cancelled": True, "name": "ignored"}
    log = track_changes(row, new)
    assert {c["field"] for c in log} == {"registration_deadline", "prize", "prize_usd", "cancelled"}
    dl = next(c for c in log if c["field"] == "registration_deadline")
    assert dl["old"].startswith("2026-01-01") and dl["new"].startswith("2026-01-08")


def test_track_changes_none_when_same():
    row = SimpleNamespace(prize=None, cancelled=False)
    assert track_changes(row, {"prize": None, "cancelled": False}) == []


def test_security_report_never_counts_missing_as_pass():
    from app.catalogue.security import report

    r = SimpleNamespace(slug="x", name="X", verification={
        "security_scanned": {"passed": False, "note": "OSV.dev lists 2 advisories"},
        "integrity_checked": {"passed": True, "note": "ok"}})
    out = report(r)
    states = {c["key"]: c["state"] for c in out["checks"]}
    assert states["security_scanned"] == "failed" and states["integrity_checked"] == "passed"
    assert states["execution_tested"] == "not checked"
    assert out["flagged"] == 1 and out["checked"] == 2


def test_parse_crossref_states_only_what_is_given():
    from app.intel.papers import parse_crossref

    assert parse_crossref({"container-title": ["Nature"], "type": "journal-article"}) == {
        "venue": "Nature", "paper_type": "journal"}
    assert parse_crossref({"type": "book"}) == {"venue": None, "paper_type": None}


def test_datagov_map_does_not_guess_licences():
    from app.catalogue.connectors import DataGovDatasets

    item = {"slug": "ds-1", "title": "Labeled images", "access_level": "public", "description": "d",
            "dcat": {"license": "https://www.nist.gov/open/license", "publisher": {"name": "NIST"},
                     "landingPage": "https://data.nist.gov/x", "distribution": [{"format": "CSV"}]}}
    r = DataGovDatasets.map(item)
    assert r["license"] is None and r["attributes"]["license_url"].endswith("/open/license")
    assert r["attributes"]["formats"] == ["csv"]
    item["dcat"]["license"] = "https://creativecommons.org/publicdomain/zero/1.0/"
    assert DataGovDatasets.map(item)["license"] == "CC0-1.0"
    assert DataGovDatasets.map({**item, "access_level": "restricted public"}) is None
