"""The free API and compute hubs: the data people rely on, and the filters over it."""

from __future__ import annotations

import copy

import pytest
from httpx import ASGITransport, AsyncClient

from app.intel import free
from app.local.api import app as local_app
from app.main import app as full_app

GOOD = {
    "slug": "a-service", "name": "A Service", "provider": "A", "hub": "compute", "summary": "Runs notebooks.",
    "official_url": "https://a.example/free", "docs_url": None, "pricing_url": None, "signup_url": None, "types": ["GPU_NOTEBOOK"],
    "access": "RECURRING_FREE_QUOTA", "free": "30 hours a week", "limits": [{"label": "GPU hours", "value": "30 a week"}],
    "hardware": ["GPU"], "gpus": ["NVIDIA T4"], "cpu": None, "memory": None, "storage": None, "runtime": None, "frameworks": ["PyTorch"],
    "models": [], "modalities": [], "regions": None, "india": None, "eligibility": None, "card": False, "signup": True, "free_gpu": True,
    "status": "active", "note": None, "tags": [], "sources": ["https://a.example/free"], "verified": True, "checked_at": "2026-12-25",
}


def entry(**changes):
    return {**copy.deepcopy(GOOD), **changes}


def test_every_published_entry_is_sound():
    rows = free.read()
    assert {e.get("slug"): p for e in rows if (p := free.problems(e))} == {}
    assert free.duplicates(rows) == []
    assert len(free.entries()) == len(rows)
    assert {e["hub"] for e in rows} == {"api", "compute"}


@pytest.mark.parametrize(("change", "word"), [
    ({"slug": "Not OK"}, "slug"), ({"official_url": "javascript:alert(1)"}, "web address"), ({"sources": []}, "without a source"),
    ({"verified": False}, "called free"), ({"access": "FREE"}, "access"), ({"types": ["MAGIC"]}, "MAGIC"), ({"types": []}, "types"),
    ({"limits": [{"label": "x"}]}, "limits"), ({"card": "no"}, "card"), ({"checked_at": "2999-01-01"}, "future"),
    ({"checked_at": None}, "date"), ({"status": "discontinued"}, "discontinued"), ({"name": " "}, "name"), ({"gpus": None}, "gpus"), ({"hardware": ["CPU"]}, "free_gpu"),
])
def test_a_bad_entry_is_named(change, word):
    assert free.problems(GOOD) == []
    assert any(word in p for p in free.problems(entry(**change)))


def test_duplicates_are_found_by_slug_name_and_address():
    other = entry(slug="b", name="B", official_url="https://b.example/")
    assert free.duplicates([entry(), other]) == []
    assert free.duplicates([entry(), entry(name="Z", official_url="https://z.example")]) == [("a-service", "a-service", "slug")]
    assert ("a-service", "b", "name") in free.duplicates([entry(), {**other, "name": "a  SERVICE"}])
    assert ("a-service", "b", "address") in free.duplicates([entry(), {**other, "official_url": "http://www.A.example/free/"}])
    assert free.duplicates([entry(), {**other, "hub": "api", "name": "A Service"}]) == []  # one provider may be in both hubs


@pytest.fixture
def shelf(monkeypatch, tmp_path):
    import json

    rows = [
        entry(),
        entry(slug="trial", name="Trial", official_url="https://t.example", access="TRIAL_CREDITS", card=True, gpus=["NVIDIA A100"]),
        entry(slug="gone", name="Gone", official_url="https://g.example", access="DISCONTINUED", status="discontinued"),
        entry(slug="grant", name="Grant", official_url="https://r.example", access="RESEARCH_ALLOCATION", types=["HPC_CLUSTER"], india=True, card=None),
        entry(slug="cpu", name="Cpu", official_url="https://c.example", types=["CPU_NOTEBOOK"], hardware=["CPU"], gpus=[], free_gpu=None, access="PERMANENT_FREE"),
        entry(slug="llm", name="Llm", hub="api", official_url="https://l.example", types=["API_PROVIDER"], models=["Llama 3.3 70B"], modalities=["text"]),
    ]
    (tmp_path / "x.json").write_text(json.dumps(rows), encoding="utf-8")
    monkeypatch.setattr(free, "DATA", tmp_path)
    monkeypatch.setattr(free.read, "__defaults__", (tmp_path,))
    free.entries.cache_clear()
    yield
    free.entries.cache_clear()


def names(page):
    return [e["slug"] for e in page["items"]]


def by_modality(value, hub="api"):
    return {e["slug"]: e for e in free.listing(hub, modality=value, per_page=500)["items"]}


def test_reading_an_image_is_not_creating_one():
    makes, reads = by_modality("image"), by_modality("image-input")
    assert {"black-forest-labs", "ai-horde", "zhipu-bigmodel"} <= set(makes)
    readers = {"ocr-space", "google-cloud-vision", "anthropic-claude-api", "mistral-ocr", "moondream-cloud", "cerebras-inference"}
    assert readers <= set(reads) and not readers & set(makes)
    assert "gladia" in by_modality("audio-input") and "gladia" not in by_modality("audio")
    assert "amazon-polly" in by_modality("audio") and "amazon-polly" not in by_modality("audio-input")
    assert "llama-cpp" not in by_modality("image", "compute") and "comfyui" in by_modality("image", "compute")
    assert makes["ai-horde"]["modality_labels"] == ["Text", "Creates images"]


def test_what_only_paying_users_get_is_not_offered_as_free():
    # Kilo's official model list (api.kilo.ai/api/gateway/models, 2026-12-25) has image output on paid models only.
    kilo = free.detail("kilo-gateway")
    assert kilo["paid_labels"] == ["Creates images"] and "image-input" in kilo["modalities"]
    assert not {"kilo-gateway", "openrouter", "google-gemini-api"} & by_modality("image").keys()


def test_asking_for_image_models_in_any_words_finds_services_that_create_them():
    for q in ("image generation", "image generating models", "free image genrating models", "models that create pictures"):
        found = free.search(q, limit=50)["items"]
        assert found and all("image" in e["modalities"] for e in found), q


def test_a_trial_is_never_called_free(shelf):
    page = free.listing("compute")
    assert {e["slug"] for e in page["items"] if e["is_free"]} == {"a-service", "cpu"}
    assert names(page)[-1] == "gone" and page["summary"]["lasting"] == 2 and page["summary"]["ended"] == 1
    assert names(free.listing("compute", want="free-gpu")) == ["a-service"]


def test_having_gpus_is_not_the_same_as_giving_them_away(shelf, monkeypatch):
    paid_gpu = {**free.entries()[0], "free_gpu": False}
    with monkeypatch.context() as patch:
        patch.setattr(free, "entries", lambda: (paid_gpu,))
        assert names(free.listing("compute")) == ["a-service"] and names(free.listing("compute", want="free-gpu")) == []


def test_questions_and_filters(shelf):
    assert set(names(free.listing("compute", want="notebooks"))) == {"a-service", "cpu"}
    assert names(free.listing("compute", want="india")) == ["grant"]
    assert names(free.listing("compute", want="apply")) == ["grant"]
    assert names(free.listing("compute", card="needed")) == ["trial"]
    assert names(free.listing("compute", card="unknown")) == ["grant"]
    assert names(free.listing("compute", gpu="NVIDIA A100")) == ["trial"]
    assert names(free.listing("api", q="llama 70b")) == ["llm"]
    assert names(free.listing("compute", q="llama")) == []
    # A filter's own counts ignore its choice, so another value can be picked straight away.
    access = {f["value"]: f["count"] for f in free.listing("compute", access="TRIAL_CREDITS")["facets"]["access"]}
    assert access["PERMANENT_FREE"] == 1 and access["TRIAL_CREDITS"] == 1
    assert names(free.listing("compute", sort="name"))[0] == "a-service"
    assert len(free.listing("compute", per_page=2, page=3)["items"]) == 1


def test_similar_entries_are_from_the_same_hub_and_alive(shelf):
    similar = names({"items": free.detail("a-service")["similar"]})
    assert similar == ["trial"]
    assert free.detail("nope") is None


@pytest.mark.asyncio
@pytest.mark.parametrize("app", [local_app, full_app])
async def test_both_apis_answer_alike(app):
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        page = await c.get("/v1/intel/free/compute", params={"per_page": 3})
        assert page.status_code == 200 and len(page.json()["items"]) == 3
        slug = page.json()["items"][0]["slug"]
        assert (await c.get(f"/v1/intel/free/entry/{slug}")).json()["slug"] == slug
        assert (await c.get("/v1/intel/free/entry/nothing-here")).status_code == 404
        assert (await c.get("/v1/intel/free/other")).status_code == 422
        assert (await c.get("/v1/intel/free/api", params={"q": "x" * 500})).status_code == 422
        assert len((await c.get("/v1/intel/free")).json()["items"]) == len(free.entries())


@pytest.mark.asyncio
async def test_recheck_lists_what_a_person_should_see(shelf, monkeypatch):
    import httpx

    def answer(req: httpx.Request) -> httpx.Response:
        host = req.url.host
        if host == "t.example":
            return httpx.Response(404)
        if host == "r.example":
            return httpx.Response(403)  # "not to programs" says nothing about the service
        if host == "c.example":
            return httpx.Response(302, headers={"Location": "https://sold.example/"})
        return httpx.Response(200)

    real = httpx.AsyncClient
    monkeypatch.setattr(httpx, "AsyncClient", lambda **k: real(transport=httpx.MockTransport(answer), **k))
    review = {r["slug"]: r["why"] for r in (await free.recheck())["review"]}
    assert set(review) == {"trial", "cpu"}
    assert "404" in review["trial"] and "sold.example" in review["cpu"]


def test_country_and_audience_filters_keep_to_what_the_entry_says():
    e = {"regions": "12 countries, including India, UAE, USA, UK and Germany", "india": None}
    assert free.countries(e) == ["India", "United States", "United Kingdom", "Germany"]
    assert free.countries({"regions": "Not available in mainland China", "india": None}) == []
    assert free.countries({"regions": "us-west1 for the free machine", "india": True}) == ["India"]
    students = free.listing("compute", audience="students", per_page=100)["items"]
    assert students and all("STUDENT_PROGRAM" in e["types"] for e in students)


def test_site_search_finds_hub_entries_and_takes_free_gpu_at_its_word():
    assert free.search("google colab")["items"][0]["slug"] == "google-colab"
    found = free.search("where can I get a free GPU?")
    assert found["items"] and all(e["free_gpu"] and e["is_free"] for e in found["items"])
    assert free.search("")["items"] == free.search("zzqqxx")["items"] == free.search("the for a")["items"] == []


def test_a_hub_shows_as_many_as_the_site_search_promised():
    for q in ("image generator", "image generating models", "free gpu", "speech to text", "llama", "google colab"):
        found = free.search(q)
        assert found["hubs"], q
        for h in found["hubs"]:
            assert free.listing(h["hub"], q=q)["total"] == h["count"], q
    assert free.listing("api", q="zzqqxx")["total"] == 0
    assert free.listing("api", q="")["total"] == free.listing("api")["summary"]["all"]
