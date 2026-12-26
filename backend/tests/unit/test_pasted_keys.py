"""Keys that people paste into public descriptions are never saved or shown."""

import pytest

from app.catalogue import service

KEY = "AIza" + "x1" * 17 + "z"


def _listing(summary: str) -> dict:
    return {"name": "flowise", "resource_type": "tools", "source": "docker-hub", "source_id": "a/flowise", "summary": summary}


def test_a_key_in_a_description_is_blanked():
    rec = service.prepare(_listing(f"Flowise with {KEY} set"))
    assert rec["summary"] == "Flowise with … set"
    assert KEY.lower() not in rec["search_text"].lower()


def test_a_listing_described_only_by_a_key_is_refused():
    with pytest.raises(ValueError, match="secret key"):
        service.prepare(_listing(KEY))


def test_ordinary_words_stay():
    text = "sk-learn wrapper and risk-assessment-for-large-language-models"
    assert service.prepare(_listing(text))["summary"] == text
