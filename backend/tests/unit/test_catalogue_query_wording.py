"""Different wordings, and small typing slips, of the same wish must find the same things."""

import pytest

from app.catalogue.query import parse_query


@pytest.mark.parametrize("q", [
    "image generation models", "image generating models", "image genrating models", "image genrating modles", "models that generate images",
    "text to image model", "text-to-image models", "models for creating pictures", "picture generator model",
])
def test_every_wording_of_image_models(q):
    p = parse_query(q)
    assert (p.category, p.filters, p.text) == ("models", {"tasks": ["image-generation"]}, "")


@pytest.mark.parametrize("q,category,filters", [
    ("video generating models", "models", {"tasks": ["video-generation"]}),
    ("vedio generation models", "models", {"tasks": ["video-generation"]}),
    ("text to speech model", "models", {"tasks": ["tts"]}),
    ("speech recognition models", "models", {"tasks": ["stt"]}),
    ("image generation tools", "tools", {"functions": ["image"]}),
    ("text to speech", "voice", {}),
])
def test_other_wishes(q, category, filters):
    p = parse_query(q)
    assert (p.category, p.filters) == (category, filters)


def test_without_a_kind_the_words_search_everything():
    p = parse_query("image generator")
    assert (p.category, p.filters, p.text) == (None, {}, "image generator")


@pytest.mark.parametrize("name", ["agenta", "langchain", "chroma", "claude", "cohere", "codex", "modal", "mastra"])
def test_product_names_are_left_alone(name):
    assert parse_query(name).text == name
