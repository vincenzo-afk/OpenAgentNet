"""The newer lists, on small samples in the shape their sources use, and the filters that show what they bring."""

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from app.api.v1.catalogue import parse_facet_params
from app.catalogue import facts, live, live_extra as x, live_lists
from app.catalogue.service import prepare
from app.catalogue.taxonomy import BY_SLUG, CATEGORIES
from app.catalogue.identity import slugify


def test_one_listing_per_hosted_model_and_none_that_openrouter_has():
    vercel = x.slim_vercel({"data": [
        {"id": "acme/draw-2", "name": "Draw 2", "type": "image", "description": "Makes detailed pictures from a short text.", "owned_by": "acme"},
        {"id": "acme/talk-1", "name": "Talk 1", "type": "language", "description": "A model for long conversations.", "context_window": 1000, "tags": ["tool-use"]},
        {"id": "acme/judge", "name": "Judge", "type": "evaluation", "description": "Something we have no place for at all."}]})
    deep = x.slim_deepinfra([{"model_name": "Acme/Draw-2", "type": "text-to-image", "description": "The same model."},
                             {"model_name": "acme/old", "type": "text-to-image", "description": "No longer offered to anyone.", "deprecated": 1}])
    rows = x.join_hosted([vercel, deep], {"talk-1"})
    assert [(r["name"], r["hosts"]) for r in rows] == [("Draw 2", ["Vercel AI Gateway", "DeepInfra"])]
    rec = prepare(x.map_hosted(rows[0], "models"))
    assert rec["source"] == "vercel-ai-gateway" and rec["attributes"]["tasks"] == ["image-generation"]
    assert rec["subcategories"][0] == "image-generation" and rec["pricing"] == "usage-based"


def test_docker_servers_of_one_repository_stay_apart():
    rows = x.slim_docker_mcp("""
registry:
  one:
    title: One
    description: The first server.
    type: server
    image: mcp/one@sha256:abc
    source: https://github.com/a/many/tree/123/src/one
    upstream: https://github.com/a/many
    metadata: {githubStars: 5, license: MIT License}
  far:
    title: Far
    description: Runs elsewhere.
    type: remote
""")
    one, far = (x.map_docker_mcp(r, "mcp-servers") for r in rows)
    assert one["repo_url"] is None and one["package"] == {"docker": "mcp/one"} and one["attributes"]["transports"] == ["stdio"]
    assert far["attributes"] == {"install": ["remote"], "remote": True}
    for rec in (one, far):
        prepare(rec)


def test_general_stores_keep_only_what_has_to_do_with_ai():
    xml = """<plugins>
      <pyqgis_plugin name="Map Talk" version="1" plugin_id="7"><description><![CDATA[Ask questions about your map with an LLM.]]></description>
        <download_url>https://plugins.qgis.org/plugins/maptalk/version/1/download/</download_url><downloads>12</downloads></pyqgis_plugin>
      <pyqgis_plugin name="Ruler" version="1" plugin_id="8"><description>Measures lines on a map.</description></pyqgis_plugin></plugins>"""
    rows = x.slim_qgis(xml)
    assert [r["name"] for r in rows] == ["Map Talk"]
    assert x.map_qgis(rows[0], "plugins")["website_url"] == "https://plugins.qgis.org/plugins/maptalk/"
    with pytest.raises(ValueError):
        x.slim_qgis('<!DOCTYPE a [<!ENTITY b "c">]><plugins/>')
    assert x.slim_moodle({"plugins": [{"component": "mod_quiz", "name": "Quiz"}, {"component": "local_x", "name": "AI tutor"}]})[0]["name"] == "AI tutor"


def test_little_used_langchain_packages_are_left_out():
    rows = x.slim_langchain("""
packages:
- {name: langchain-core, integration: false, repo: l/l, downloads: 9000000}
- {name: langchain-tiny, repo: a/tiny, downloads: 3}
- {name: langchain-acme, repo: a/acme, downloads: 5000}
""")
    assert [r["name"] for r in rows] == ["langchain-acme"]
    assert x.map_langchain(rows[0], "integrations")["name"] == "Acme for LangChain"


def test_headings_lead_to_real_categories():
    assert set(x.SHELVES.values()) <= set(BY_SLUG)
    assert x.shelf({"top": "tools", "under": "ai"}) == "browsers" and x.shelf({"top": "learn", "under": "books"}) is None
    assert {k.split(":")[1] for k in live_lists.whole()} >= set(x.MAKERS)


async def test_a_new_source_gets_a_place_in_a_full_catalogue(monkeypatch):
    read = []

    def feed(name):
        async def pages(client, q, at):
            read.append(name)
            return [{"n": name}], (at or 0) + 1 if (at or 0) < 99 else None
        return live.Feed(name, name, pages)

    async def save(records):
        return len(records)

    monkeypatch.setattr(live_lists, "whole", lambda: {"tools:new": feed("new"), "tools:old": feed("old")})
    places = {"all:tools:old": "5"}
    assert await live.sweep(save, places, pause=0, client=object(), full=lambda _: True) == live.FIRST_PAGES
    assert set(read) == {"new"}


# ---------------------------------------------------------------- filters --
def test_every_topic_button_uses_the_address_listings_are_saved_under():
    for c in CATEGORIES:
        assert [s["slug"] for s in c.to_dict()["subcategories"]] == [slugify(s) for s in c.subcategories]


def test_searching_everything_accepts_the_options_of_any_category():
    assert parse_facet_params([("f.modalities", "speech"), ("f.languages", "de"), ("f.source", "npm")], None)[0] == {
        "modalities": ["speech"], "languages": ["de"], "source": ["npm"]}
    with pytest.raises(HTTPException):
        parse_facet_params([("f.modalities", "nonsense")], None)


def test_model_jobs_are_read_from_names_and_never_replace_what_is_stated():
    rec = {"name": "deepseek-math-prover", "categories": ["models"], "attributes": {}, "subcategories": []}
    facts.derive(rec)
    assert rec["subcategories"] == ["mathematics"] and rec["attributes"]["tasks"] == ["math"] and "tasks" in rec["attributes"]["derived"]
    said = {"name": "got_ocr2", "categories": ["models"], "attributes": {"tasks": ["vision"]}, "subcategories": []}
    facts.derive(said)
    assert "ocr" in said["subcategories"] and said["attributes"]["tasks"] == ["vision"]
    plain = {"name": "aftermath-7b", "categories": ["models"], "attributes": {}, "subcategories": []}
    facts.derive(plain)
    assert "mathematics" not in plain["subcategories"]


def test_filter_counts_match_what_a_click_gives(tmp_path, monkeypatch):
    from app.local import api
    from app.local.store import Store

    s = Store(tmp_path / "c.json")
    monkeypatch.setattr(api, "store", s)
    for i, (cat, source, price) in enumerate((("models", "npm", "free"), ("models", "github", "free"), ("tools", "github", "paid"))):
        s.upsert({"name": f"Thing {i}", "slug": f"thing-{i}", "resource_type": cat, "categories": [cat], "subcategories": [], "summary": "A thing for tests.",
                  "pricing": price, "tags": [], "attributes": {"parameters_b": 7} if i == 0 else {}, "source": source, "source_id": str(i),
                  "website_url": f"https://example.com/{i}", "information_status": "extracted"})
    get = lambda **p: TestClient(api.app).get("/v1/catalogue/resources", params={"facets": "true", **p}).json()  # noqa: E731
    everything = get(q="thing", understand="false")
    assert everything["facets"]["category"] == {"models": 2, "tools": 1} and everything["facets"]["source"] == {"npm": 1, "github": 2}
    for key in ("source", "pricing"):
        for option, n in everything["facets"][key].items():
            assert get(q="thing", understand="false", **{f"f.{key}": option})["total"] == n
    assert get(category="models")["facets"]["parameters_b"] == {"stated": 1}
