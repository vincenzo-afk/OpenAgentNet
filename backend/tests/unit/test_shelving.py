"""Sorting repositories we know nothing about but topics, name and description."""

import pytest

from app.catalogue import ecosystem, shelving
from app.catalogue.taxonomy import BY_SLUG


@pytest.mark.parametrize(("name", "text", "topics", "category"), [
    ("azure-mcp", "The MCP server for Azure, for your agents.", ["azure"], "mcp-servers"),
    ("tools", "Everything your assistant needs, in one server.", ["rag", "mcp-server"], "mcp-servers"),
    ("txtrag", "Combine search and LLMs to ask your own documents.", ["ai", "rag"], "rag"),
    ("mySpeech", "A small library for neural text-to-speech.", [], "voice"),
    ("BJDD", "Official implementation of a denoising network.", ["deep-learning"], "research"),
    ("StageNet", "Stage-aware neural networks for risk prediction.", [], "research"),
    ("wechat-bot", "A WeChat bot that answers with ChatGPT.", ["openai"], "integrations"),
    ("sketch", "Turns drawings into websites with AI.", [], "tools"),
])
def test_it_finds_the_category(name, text, topics, category):
    assert shelving.shelf(name, text, topics) == category


@pytest.mark.parametrize(("name", "text", "topics"), [
    ("birds", "Sort photographs of wild birds by colour.", ["birds"]),
    ("ml-course", "My solutions to the machine learning assignments.", ["machine-learning"]),
    ("SpecialAI", "Adds AI patterns to mobs to make the game harder.", []),
    ("x", "AI", ["ai"]),
    ("y", None, None),
    ("ideology", "Learning ideology vectors from cascades of posts.", ["embeddings"]),
])
def test_it_leaves_out_what_does_not_belong(name, text, topics):
    assert shelving.shelf(name, text, topics) is None


def test_every_topic_is_whole_and_has_one_category():
    every = [*ecosystem.places(), *shelving.topics()]
    assert len({w for _, w in every}) == len(every) and {c for c, _ in every} <= set(BY_SLUG)
    assert not [w for _, w in every if w.endswith("-")]
