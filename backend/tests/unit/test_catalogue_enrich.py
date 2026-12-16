"""Catalogue enrichment (GitHub / PyPI / npm / link checks) and operator-scope guard."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from fastapi import HTTPException

from app.catalogue.connectors import SourceUnavailable
from app.catalogue.enrich import Enricher, apply_github, apply_package, maintenance_from
from app.core.dependencies import require_scope
from app.models.catalogue import CatalogueResource


def _resource(**kw) -> CatalogueResource:
    base = dict(id=uuid.uuid4(), slug="x", name="X", source="editorial", license=None, license_class="unknown",
                attributes={}, verification={}, popularity=0, summary=None, website_url=None, package={})
    base.update(kw)
    return CatalogueResource(**base)


def _iso(days: int) -> str:
    return (datetime.now(UTC) - timedelta(days=days)).isoformat().replace("+00:00", "Z")


def test_maintenance_buckets():
    now = datetime.now(UTC)
    assert maintenance_from(True, now) == "archived"
    assert maintenance_from(False, None) == "unknown"
    assert maintenance_from(False, now - timedelta(days=10)) == "active"
    assert maintenance_from(False, now - timedelta(days=400)) == "maintained"
    assert maintenance_from(False, now - timedelta(days=1000)) == "unmaintained"


def test_apply_github_fills_only_empty_fields_and_flags_license_conflict():
    r = _resource()
    apply_github(r, {"stargazers_count": 1200, "pushed_at": _iso(3), "license": {"spdx_id": "MIT"},
                     "description": "A tool", "homepage": "javascript:alert(1)"})
    assert r.maintenance_status == "active" and r.popularity == 1200
    assert r.attributes["github_stars"] == 1200
    assert r.license == "mit" and r.license_class == "open-source"
    assert r.verification["license_identified"]["passed"] is True
    assert r.summary == "A tool" and r.website_url is None  # non-https homepage ignored

    r2 = _resource(license="apache-2.0", license_class="open-source", summary="Mine")
    apply_github(r2, {"license": {"spdx_id": "GPL-3.0"}, "description": "Theirs", "archived": True})
    assert r2.license == "apache-2.0" and r2.summary == "Mine" and r2.maintenance_status == "archived"
    assert r2.verification["license_identified"]["passed"] is False


def test_apply_package_versions():
    r = _resource()
    apply_package(r, "pypi", {"info": {"version": "1.2.3", "license_expression": "BSD-3-Clause"}})
    assert r.version == "1.2.3" and r.license == "bsd-3-clause"
    apply_package(r, "npm", {"version": "2.0.0", "license": "MIT"})
    assert r.version == "2.0.0" and r.license == "bsd-3-clause"


@pytest.mark.asyncio
async def test_link_check_and_rate_limit():
    def handler(req: httpx.Request) -> httpx.Response:
        if "dead" in req.url.host:
            return httpx.Response(404)
        if req.method == "HEAD" and "nohead" in req.url.host:
            return httpx.Response(405)
        if "api.github.com" in req.url.host:
            return httpx.Response(429)
        return httpx.Response(200)

    enricher = Enricher(httpx.AsyncClient(transport=httpx.MockTransport(handler)), delay=0)
    ok = _resource(website_url="https://ok.example", docs_url="https://nohead.example")
    await enricher.links(ok)
    assert ok.verification["source_checked"]["passed"] is True
    bad = _resource(website_url="https://dead.example")
    await enricher.links(bad)
    assert bad.verification["source_checked"]["passed"] is False
    assert "dead.example" in bad.verification["source_checked"]["note"]
    with pytest.raises(SourceUnavailable):
        await enricher.github(None, _resource(repo_url="https://github.com/a/b"))


@pytest.mark.asyncio
@pytest.mark.parametrize("scope", ["admin", "catalogue:moderate"])
async def test_agent_all_never_grants_operator_scopes(scope):
    check = require_scope(scope)
    with pytest.raises(HTTPException) as exc:
        await check({"scopes": ["agent:all"]})
    assert exc.value.status_code == 403
    assert await check({"scopes": [scope]})
    assert await check({"scopes": ["admin"]})


@pytest.mark.asyncio
async def test_agent_all_still_grants_agent_scopes():
    assert await require_scope("tasks:write")({"scopes": ["agent:all"]})


# ------------------------------------------------- compare / hardware / collections

from app.catalogue import extras  # noqa: E402
from app.catalogue.identity import slugify  # noqa: E402
from app.catalogue.seed_data import SEED  # noqa: E402


def test_compare_rows_mark_differences():
    a = _resource(slug="a", license="mit", pricing="free", attributes={"parameters_b": 7, "tasks": ["chat"]})
    b = _resource(slug="b", license="mit", pricing="paid", attributes={"parameters_b": 8})
    rows = {r["key"]: r for r in extras.compare_rows([a, b])}
    assert rows["license"]["differs"] is False
    assert rows["pricing"]["differs"] is True
    assert rows["attributes.parameters_b"]["values"] == [7, 8]
    assert rows["attributes.tasks"]["values"] == ["chat", None]


def test_memory_estimates_and_budget():
    est = extras.memory_estimate(7)
    assert est == {"q4_gb": 5.2, "fp16_gb": 15.0}
    assert extras.usable_memory("nvidia-gpu", 32, 8) == 8
    assert extras.usable_memory("cpu", 16, None) == 12
    assert extras.usable_memory("nvidia-gpu", 16, None) == 12  # no VRAM given: fall back to RAM


def test_collections_are_unique_and_mostly_seeded():
    assert len({c.slug for c in extras.COLLECTIONS}) == len(extras.COLLECTIONS)
    seeded = {slugify(r["name"]) for r in SEED}
    for c in extras.COLLECTIONS:
        assert len(set(c.slugs)) == len(c.slugs), c.slug
        assert sum(s in seeded for s in c.slugs) >= 4, (c.slug, [s for s in c.slugs if s not in seeded])


# ------------------------------------------------------------ semantic search

from sqlalchemy import select as _select  # noqa: E402
from sqlalchemy.dialects import postgresql as _pg  # noqa: E402

from app.catalogue import semantic, service  # noqa: E402
from app.catalogue.query import ParsedQuery  # noqa: E402


def test_hybrid_condition_adds_vector_distance():
    conds, score = service.build_conditions(ParsedQuery(text="talk to my pdfs"), subcategory=None,
                                            vector=[0.1] * 768)
    sql = str(_select(CatalogueResource.id).where(*conds).order_by(score.desc()).compile(dialect=_pg.dialect()))
    assert "<=>" in sql and "websearch_to_tsquery" in sql


@pytest.mark.asyncio
async def test_query_vector_disabled_and_embed_validates(monkeypatch):
    assert await semantic.query_vector("anything") is None  # no CATALOGUE_EMBEDDING_URL in tests

    settings = semantic.get_settings()
    monkeypatch.setattr(settings, "catalogue_embedding_url", "http://embed.local/v1")

    def handler(req: httpx.Request) -> httpx.Response:
        assert req.url.path == "/v1/embeddings"
        n = len(__import__("json").loads(req.content)["input"])
        return httpx.Response(200, json={"data": [{"index": i, "embedding": [0.0] * 768} for i in range(n)]})

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    assert len(await semantic.embed(["a", "b"], client)) == 2

    bad = httpx.AsyncClient(transport=httpx.MockTransport(
        lambda r: httpx.Response(200, json={"data": [{"embedding": [0.0] * 3}]})))
    with pytest.raises(ValueError):
        await semantic.embed(["a"], bad)
