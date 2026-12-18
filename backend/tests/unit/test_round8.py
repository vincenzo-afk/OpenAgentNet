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
