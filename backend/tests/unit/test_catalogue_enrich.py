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

from app.catalogue import extras, facts  # noqa: E402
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
    est = facts.memory_estimate(7)
    assert est == {"q4_gb": 5.2, "q8_gb": 8.7, "fp16_gb": 15.0}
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


@pytest.mark.asyncio
async def test_packages_check_integrity_and_osv():
    def handler(req: httpx.Request) -> httpx.Response:
        if req.url.host == "pypi.org":
            return httpx.Response(200, json={"info": {"version": "1.0"}, "urls": [{"digests": {"sha256": "ab"}}]})
        if req.url.host == "registry.npmjs.org":
            return httpx.Response(200, json={"version": "2.0", "dist": {}})
        if req.url.host == "api.osv.dev":
            body = __import__("json").loads(req.content)
            vulns = [{"id": "GHSA-x"}] if body["package"]["ecosystem"] == "npm" else []
            return httpx.Response(200, json={"vulns": vulns})
        return httpx.Response(404)

    class DB:
        async def execute(self, *_):
            class R:
                def scalar_one_or_none(self):
                    return None

                def first(self):
                    return None

                def scalar_one(self):  # release upsert returns its discovered_at
                    from datetime import UTC, datetime

                    return datetime.now(UTC)
            return R()

        def add(self, _):
            pass

    enricher = Enricher(httpx.AsyncClient(transport=httpx.MockTransport(handler)), delay=0)
    py = _resource(package={"pypi": "thing"})
    await enricher.packages(DB(), py)
    assert py.verification["integrity_checked"]["passed"] and py.verification["security_scanned"]["passed"]
    js = _resource(package={"npm": "thing"})
    await enricher.packages(DB(), js)
    assert js.verification["integrity_checked"]["passed"] is False
    assert "GHSA-x" in js.verification["security_scanned"]["note"]


def test_new_connectors_map_records():
    from app.catalogue.connectors import N8nTemplates, Smithery
    from app.catalogue.service import prepare

    s = Smithery.map({"qualifiedName": "@acme/search", "displayName": "Acme", "description": "d", "remote": True,
                      "homepage": "https://github.com/acme/search", "useCount": 5})
    assert prepare(s)["repo_url"] == "https://github.com/acme/search" and s["slug"] == "smithery-acme-search"
    assert Smithery.map({"qualifiedName": "x", "unlisted": True}) is None
    n = N8nTemplates.map({"id": 7, "name": "Chat with docs", "description": "Quick overview\nAnswers.\nMore",
                          "nodes": [{"displayName": "Webhook"}, {"displayName": "Webhook"}], "price": 0})
    p = prepare(n)
    assert p["summary"] == "Answers." and p["attributes"]["nodes"] == 1 and p["attributes"]["trigger"] == ["webhook"]
    assert N8nTemplates.map({"id": 8, "name": "Paid", "price": 20}) is None


# ------------------------------------------------------------ publisher claims

from app.catalogue import claims  # noqa: E402
from app.core.security import decode_token  # noqa: E402


@pytest.mark.asyncio
async def test_claim_flow(monkeypatch):
    r = _resource(slug="acme", website_url="https://acme.example/docs", repo_url="https://github.com/acme/tool")
    assert claims.proof_urls(r) == ["https://acme.example/.well-known/openagentnet.txt",
                                    "https://raw.githubusercontent.com/acme/tool/HEAD/.well-known/openagentnet.txt"]
    sub, code = claims.new_claim(r, None)
    sub.id = uuid.uuid4()
    assert code not in str(sub.payload)  # only the hash is stored

    async def public(host):
        return True

    monkeypatch.setattr(claims, "_is_public_host", public)
    served = {"body": "nothing here"}

    def handler(req: httpx.Request) -> httpx.Response:
        if req.url.host == "raw.githubusercontent.com":
            return httpx.Response(200, text=served["body"])
        return httpx.Response(404)

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    assert await claims.verify(r, sub, "oan-claim-wrong", client) is None
    assert await claims.verify(r, sub, code, client) is None  # code not published yet
    served["body"] = code + "\n"
    result = await claims.verify(r, sub, code, client)
    assert result and result["proof_url"].startswith("https://raw.githubusercontent.com/")
    payload = decode_token(result["publisher_token"])
    assert payload["scopes"] == ["catalogue:publish"] and payload["resource_slug"] == "acme"
    assert sub.status == "accepted" and r.verification["publisher_checked"]["passed"]


@pytest.mark.asyncio
async def test_claim_never_fetches_private_or_plain_http():
    assert await claims.fetch_proof("https://127.0.0.1/.well-known/openagentnet.txt") is None
    assert await claims.fetch_proof("https://localhost/.well-known/openagentnet.txt") is None
    assert await claims.fetch_proof("http://example.com/.well-known/openagentnet.txt") is None


@pytest.mark.asyncio
async def test_agent_tokens_cannot_publish():
    with pytest.raises(HTTPException):
        await require_scope("catalogue:publish")({"scopes": ["agent:all"]})


# --------------------------------------------- publishers / quality / stack / highlights

from app.catalogue import insights  # noqa: E402


class _Any:
    """Result stub that answers every SQLAlchemy result accessor."""

    def __init__(self, rows=(), value=0):
        self.rows, self.value = list(rows), value

    def scalar(self):
        return self.value

    def scalars(self):
        return self

    def all(self):
        return self.rows

    def one(self):
        return (self.value, self.value)

    def first(self):
        return self.rows[0] if self.rows else None

    def __iter__(self):
        return iter(self.rows)


class _ScriptDB:
    def __init__(self, respond):
        self.respond, self.sql = respond, []

    async def execute(self, stmt):
        text = str(stmt.compile(dialect=_pg.dialect()))
        self.sql.append(text)
        return self.respond(text)

    def add(self, _):
        pass

    async def commit(self):
        pass


@pytest.mark.asyncio
async def test_publishers_group_spellings():
    db = _ScriptDB(lambda sql: _Any(rows=[("Hugging Face", 5), ("hugging face", 2), ("Meta", 1)]))
    pubs = await insights.publishers(db)
    assert pubs[0] == {"slug": "hugging-face", "name": "Hugging Face", "count": 7}


@pytest.mark.asyncio
async def test_quality_counts_from_data_and_compiles():
    db = _ScriptDB(lambda sql: _Any(rows=[("editorial", 4)], value=4))
    q = await insights.quality(db)
    assert q["resources"] == 4 and q["license_identified_pct"] == 100.0
    assert len(q["verification"]) == 10 and q["search_last_30_days"]["success_pct"] == 100.0
    assert any("count(distinct(catalogue_source_records.source))" in s.lower() for s in db.sql)


@pytest.mark.asyncio
async def test_stack_applies_constraints_and_unknown_goal():
    db = _ScriptDB(lambda sql: _Any())
    out = await insights.stack(db, "rag", open_source=True, self_hosted=True)
    assert [layer["key"] for layer in out["layers"]] == ["parse", "embed", "store", "framework", "eval"]
    assert all("license_class IN" in s for s in db.sql)
    assert await insights.stack(db, "nope") is None


@pytest.mark.asyncio
async def test_highlights_hide_trending_without_clicks():
    db = _ScriptDB(lambda sql: _Any())
    out = await insights.highlights(db)
    assert [s["key"] for s in out["shelves"]] == ["recently_added"]  # empty shelves are dropped


def test_github_and_npm_connectors_map():
    from app.catalogue.connectors import GitHubTopics, NpmPackages
    from app.catalogue.identity import dedupe_keys
    from app.catalogue.service import prepare

    g = GitHubTopics.map({"full_name": "acme/vec", "name": "vec", "description": "Vectors", "license":
                          {"spdx_id": "NOASSERTION"}, "stargazers_count": 10, "topics": ["vector-database", "rust"],
                          "owner": {"login": "acme"}, "homepage": "http://insecure.example"}, "vector-database")
    p = prepare(g)
    assert p["license"] is None and p["website_url"] is None and p["tags"] == ["rust"]
    assert GitHubTopics.map({"full_name": "a/b", "fork": True}, "mcp-server") is None

    n = NpmPackages.map({"package": {"name": "ai", "version": "5.0.0", "license": "Apache-2.0",
                                     "links": {"repository": "git+https://github.com/vercel/ai.git"}},
                         "downloads": {"monthly": 5}}, "ai-sdk")
    p = prepare(n)
    assert p["repo_url"] == "https://github.com/vercel/ai" and "npm:ai" in dedupe_keys(p)
    assert NpmPackages.map({"package": {"name": "x"}, "flags": {"deprecated": "yes"}}, "llm") is None


def test_parse_model_index_keeps_reported_numbers_only():
    from app.catalogue.enrich import parse_model_index
    card = {"model-index": [{"results": [{"task": {"type": "QA"}, "dataset": {"name": "SQuAD", "type": "squad",
                                                                              "split": "dev"},
                                          "metrics": [{"type": "f1", "value": 88.123456, "verified": True},
                                                      {"type": "em", "value": "n/a"}, {"type": "x", "value": True}]}]}]}
    out = parse_model_index(card)
    assert out == [{"dataset": "SQuAD", "dataset_id": "squad", "split": "dev", "task": "QA", "metric": "f1",
                    "value": 88.1235, "verified": True}]
    assert parse_model_index({}) == [] and parse_model_index(None) == []
