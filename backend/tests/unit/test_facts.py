"""Filters have facts behind them, and a machine's memory decides which models are offered."""

from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from app.catalogue import extras, facts, service
from app.catalogue.connectors import GitHubTopics
from app.catalogue.query import parse_query
from app.catalogue.taxonomy import CATEGORIES, validate_attributes


def model(name, size=None, popularity=10, **attrs):
    return {"name": name, "resource_type": "models", "categories": ["models"], "source": "huggingface", "source_id": f"o/{name}",
            "slug": name.lower(), "popularity": popularity, "attributes": {
                "hf_id": f"o/{name}", "availability": ["open-weight"], "tasks": ["chat"], **({"parameters_b": size} if size else {}), **attrs}}


@pytest.mark.parametrize("name,size", [
    ("org/Llama-3.1-70B-Instruct", 70), ("Mixtral-8x7B-v0.1", 56), ("phonon-40m-es", 0.04), ("Qwen3.8 2.4T A95B", 2400), ("Wan2.1_14B_VACE", 14),
    ("Qwen2.5-7B-Instruct-1M", 7), ("InternLM-1M", None), ("Qwen3.8-27B-MLX-6bit", 27), ("opus-mt-eu-es", None), ("model-4bit", None)])
def test_size_in_a_name(name, size):
    assert facts.size_in_name(name) == size


def test_facts_come_from_the_listing_and_are_marked():
    rec = service.prepare({"name": "Ada", "summary": "Autonomous research agent with MCP, self-hosted in Docker. Written in Python.",
                           "resource_type": "agents", "license": "mit", "repo_url": "https://github.com/a/ada"})
    a = rec["attributes"]
    assert a["mcp_support"] and a["autonomy"] == "autonomous" and a["agent_type"] == ["research"] and a["source_available"]
    assert a["deployment"] == ["self-hosted"] and a["languages"] == ["python"] and "browser_use" not in a
    assert set(a["derived"]) == set(a) - {"derived"} and {"research", "autonomous"} <= set(rec["subcategories"])
    again = dict(rec, attributes=dict(a))
    facts.derive(again)
    assert again["attributes"] == a and again["subcategories"] == rec["subcategories"]


def test_a_stated_fact_beats_a_derived_one():
    old = {"memory": True, "deployment": ["local"], "derived": ["deployment", "memory"]}
    joined = facts.merge(old, {"deployment": ["cloud"], "stars": 1}, same_source=False)
    assert joined == {"deployment": ["cloud"], "stars": 1, "memory": True, "derived": ["memory"]}
    assert facts.merge({"a": 1}, {"a": 2}, False)["a"] == 1 and facts.merge({"a": 1}, {"a": 2}, True)["a"] == 2


def test_every_rule_gives_valid_values():
    words = "mcp memory browser automation docker local cloud python rust java golang headless firefox chrome oauth claude desktop cursor search pdf ocr " \
            "n8n schedule webhook chat cli linux windows mac cpu nvidia gguf onnx vscode crew sandbox real-time hybrid search openai-compatible"
    for c in CATEGORIES:
        rec = {"name": "x", "summary": words, "categories": [c.slug], "attributes": {}, "source": "npm"}
        facts.derive(rec)
        validate_attributes([c.slug], rec["attributes"])
        assert set(rec["subcategories"]) <= {facts.slugify(s) for s in c.subcategories}


def test_hosted_models_get_no_hardware():
    rec = service.prepare({**model("Big-70B"), "attributes": {"availability": ["hosted"]}})
    assert "hardware" not in rec["attributes"]


@pytest.mark.parametrize("q,category,filters,ranges", [
    ("80gb gpu nvidia 248gb ram", "models", {"hardware": ["nvidia-gpu"]}, {"min_vram_gb": (None, 80)}),
    ("2x 4090 coding", "models", {"hardware": ["nvidia-gpu"], "tasks": ["coding"]}, {"min_vram_gb": (None, 48)}),
    ("amd gpu 48gb", "models", {"hardware": ["amd-gpu"]}, {"min_vram_gb": (None, 48)}),
    ("16 gb laptop", "models", {}, {"min_vram_gb": (None, 12)}),
    ("70b", "models", {}, {"parameters_b": (56, 84)}), ("under 7b", "models", {}, {"parameters_b": (None, 7)}),
    ("over 100b", "models", {}, {"parameters_b": (100, None)}), ("gpu cloud with a100", "compute", {}, {}),
    ("mcp server with 8gb ram", "mcp-servers", {}, {})])
def test_machines_and_sizes_are_understood(q, category, filters, ranges):
    p = parse_query(q)
    assert (p.category, p.filters, p.ranges) == (category, filters, ranges)


def row(name, size, popularity, **attrs):
    rec = service.prepare(model(name, size, popularity, **attrs))
    return SimpleNamespace(**{k: None for k in ("license", "maintenance_status", "website_url", "repo_url", "network_agent_id", "updated_at",
                                                "verification", "publisher", "pricing", "information_status")}, **rec)


def test_a_big_machine_is_offered_big_models(monkeypatch):
    monkeypatch.setattr(extras, "card", lambda r: {"name": r.name})
    rows = [row("Small-8B", 8, 10**7), row("Large-120B", 120, 10**4), row("Large-120B-GGUF", 120, 10**3, base_model="o/large-120b", base_relation="quantized"),
            row("Huge-400B", 400, 10**4), row("Vast-2000B", 2000, 10**6), row("Mid-32B", 32, 10**5)]
    out = extras.match_models(rows, device="nvidia-gpu", ram_gb=248, vram_gb=80)
    assert [i["name"] for i in out["items"]] == ["Large-120B", "Mid-32B", "Small-8B"]
    assert [i["name"] for i in out["with_ram"]] == ["Huge-400B"]  # too big for the card alone, fits with system RAM
    assert out["items"][0]["estimate"]["best_fit"] == "q4" and out["items"][2]["estimate"]["best_fit"] == "fp16"
    small = extras.match_models(rows, device="cpu", ram_gb=16, vram_gb=None)
    assert [i["name"] for i in small["items"]] == ["Small-8B"] and small["with_ram"] == []


def test_list_ranks_by_fit_and_counts_other_options(tmp_path, monkeypatch):
    from app.local import api
    from app.local.store import Store

    s = Store(tmp_path / "c.json")
    monkeypatch.setattr(api, "store", s)
    for r in (model("Small-8B", 8, 10**7), model("Large-120B", 120, 10**4), model("Tiny-1B", 1, 5, quantizations=["gguf"]), model("Huge-400B", 400, 9)):
        s.upsert(r)
    c = TestClient(api.app)
    get = lambda **p: c.get("/v1/catalogue/resources", params={"category": "models", "facets": "true", **p}).json()  # noqa: E731
    out = get(**{"f.hardware": "nvidia-gpu", "max.min_vram_gb": 80})
    assert [i["name"] for i in out["items"]] == ["Large-120B", "Small-8B", "Tiny-1B"]
    assert [i["name"] for i in get(q="80gb nvidia gpu")["items"]][:2] == ["Large-120B", "Small-8B"]
    # Words typed on top of the limit keep that order, although the short names look more alike to them.
    s.upsert(model("Qwen3-8B", 8, 10**8)); s.upsert(model("Qwen3-Next-80B-A3B-Instruct", 80, 100))  # noqa: E702
    typed = get(q="qwen", **{"max.min_vram_gb": 80})
    assert [i["name"] for i in typed["items"]] == ["Qwen3-Next-80B-A3B-Instruct", "Qwen3-8B"]
    for slug in [r.slug for r in s.resources.values() if r.name.startswith("Qwen")]:
        s.by_category["models"].pop(slug)
    chosen = get(**{"f.quantizations": "gguf"})
    assert chosen["total"] == 1 and chosen["facets"]["hardware"]["cpu"] == 1
    both = get(**{"f.hardware": "cpu"})  # the other devices stay on offer after one was chosen
    assert both["total"] == 1 and both["facets"]["hardware"]["nvidia-gpu"] == 4


def test_github_states_language_and_upkeep():
    repo = {"full_name": "a/b", "language": "Python", "pushed_at": "2020-01-01T00:00:00Z"}
    r = GitHubTopics.map(repo, "", ("agents", "Autonomous"))
    assert r["attributes"]["languages"] == ["python"] and r["maintenance_status"] == "unmaintained"
    assert "languages" not in GitHubTopics.map(repo, "", ("datasets", "Training"))["attributes"]


async def test_saved_listings_get_their_facts_again():
    from types import SimpleNamespace

    def saved(n, name, attributes):
        return SimpleNamespace(id=n, name=name, summary="", tags=[], source="huggingface", publisher=None, categories=["models"], subcategories=[],
                               attributes=attributes, repo_url=None, license_class=None)

    rows = [saved(1, "Qwen/Qwen2.5-72B-Instruct", {"availability": ["open-weight"]}), saved(2, "acme/plain", {})]
    pages = [rows, []]

    class Db:
        commits = 0

        async def scalars(self, _query):
            return SimpleNamespace(all=lambda page=pages.pop(0): page)

        async def commit(self):
            self.commits += 1

        def expunge_all(self):
            pass

    db = Db()
    result = await facts.derive_saved(db)
    assert result["checked"] == 2 and result["changed"] >= 1 and db.commits == 1
    assert rows[0].attributes["parameters_b"] == 72 and "parameters_b" in rows[0].attributes["derived"]


def test_repacked_bundles_have_no_size_and_model_topics_come_from_the_task():
    bundle = {"name": "Krea-2", "publisher": "Comfy-Org", "source": "modelscope", "categories": ["models"],
              "attributes": {"availability": ["open-weight"], "parameters_b": 125.3}, "subcategories": ["domain-specific"]}
    facts.derive(bundle)
    assert "parameters_b" not in bundle["attributes"] and "min_vram_gb" not in bundle["attributes"]
    qwen = {"name": "Qwen2.5-72B-Instruct", "publisher": "Qwen", "source": "modelscope", "categories": ["models"],
            "tags": ["modelscope", "text-generation"], "attributes": {}, "subcategories": ["domain-specific"]}
    facts.derive(qwen)
    assert qwen["subcategories"] == ["large-language-models"]


async def test_two_saves_at_once_write_one_file(tmp_path):
    import asyncio

    from app.local.store import Store

    store = Store(tmp_path / "catalogue.json")
    store.upsert({"name": "One", "source": "test", "source_id": "1", "categories": ["tools"], "website_url": "https://example.com/1"})
    first = asyncio.create_task(store.save_gently())
    await asyncio.sleep(0)
    store._dirty = True
    await store.save_gently()
    assert store._dirty and len(list(tmp_path.glob("*.tmp"))) == 1
    await first
    await store.save_gently()
    assert not store._dirty and [p.name for p in tmp_path.iterdir()] == ["catalogue.json"]


def test_a_language_is_listed_once_however_it_is_written():
    said = ["English", "en", "eng", "Modern Greek (1453-)", "Mandarin Chinese", "zh", "Ancient Hebrew (to 500)", "awa", ""]
    rec = {"name": "d", "categories": ["datasets"], "attributes": {"languages": said}}
    facts.derive(rec)
    assert rec["attributes"]["languages"] == ["en", "el", "zh", "ancient hebrew", "awa"]
    code = {"name": "c", "categories": ["sdks"], "attributes": {"languages": ["python", "go"]}}
    facts.derive(code)
    assert code["attributes"]["languages"] == ["python", "go"]


def test_downloads_are_not_counted_as_stars():
    assert facts.joint_popularity("github", 4551, "rubygems", 17_868_066) == 35_736
    assert facts.joint_popularity("github", 4551, "npm", 1000) == 4551
    assert facts.joint_popularity("npm", 100, "github", 10) == 5000
    assert facts.joint_popularity("github", 9_000_000, "github", 4600) == 4600 and facts.joint_popularity("github", 50, "github", None) == 50
