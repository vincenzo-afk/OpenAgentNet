"""Universal catalogue: taxonomy, query understanding, identity, search SQL, connectors, API params."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from types import SimpleNamespace

import httpx
import pytest
from fastapi import HTTPException
from sqlalchemy.dialects import postgresql

from app.api.v1.catalogue import parse_facet_params
from app.catalogue import service
from app.catalogue.connectors import HuggingFaceModels, MCPRegistry, ingest
from app.catalogue.identity import (
    dedupe_keys,
    license_class,
    normalize_url,
    verification_summary,
)
from app.catalogue.query import parse_query
from app.catalogue.seed_data import RELATIONS, SEED
from app.catalogue.taxonomy import CATEGORIES, AttributeError_, validate_attributes

# ----------------------------------------------------------------- taxonomy


def test_taxonomy_covers_all_thirty_categories_with_unique_facets():
    assert len(CATEGORIES) == 30
    assert len({c.slug for c in CATEGORIES}) == 30
    for c in CATEGORIES:
        keys = [f.key for f in c.all_facets]
        assert len(keys) == len(set(keys)), c.slug
    phase2 = {c.slug for c in CATEGORIES if c.phase == 2}
    assert phase2 == {"models", "agents", "browsers", "mcp-servers", "tools", "skills", "workflows", "coding-agents"}


def test_category_specific_filters_not_one_global_panel():
    models = next(c for c in CATEGORIES if c.slug == "models")
    mcp = next(c for c in CATEGORIES if c.slug == "mcp-servers")
    assert models.facet("parameters_b") and not mcp.facet("parameters_b")
    assert mcp.facet("transports") and not models.facet("transports")


def test_attribute_validation():
    clean = validate_attributes(["models"], {"tasks": ["coding", "coding", "chat"], "parameters_b": 3, "x": 1})
    assert clean == {"tasks": ["coding", "chat"], "parameters_b": 3, "x": 1}
    for bad in ({"tasks": ["teleport"]}, {"parameters_b": "big"}, {"tool_calling": "yes"}):
        with pytest.raises(AttributeError_):
            validate_attributes(["models"], bad)
    with pytest.raises(AttributeError_):
        validate_attributes(["not-a-category"], {})


# ------------------------------------------------------- query understanding


@pytest.mark.parametrize(
    ("query", "category", "filters", "ranges"),
    [
        (
            "Best 3B open-weight coding models that run on CPU",
            "models",
            {"availability": ["open-weight"], "hardware": ["cpu"], "tasks": ["coding"]},
            {"parameters_b": (2.4, 3.6)},
        ),
        ("AI agents that can control a browser", "agents", {"browser_use": [True]}, {}),
        ("Coding agents that support MCP and custom skills", "coding-agents",
         {"mcp_support": [True], "skills_support": [True]}, {}),
        ("Self-hosted AI workflow builders", "low-code", {"deployment": ["self-hosted"]}, {}),
        ("Low-VRAM vision models", "models", {"tasks": ["vision"]}, {"min_vram_gb": (None, 8.0)}),
    ],
)
def test_practical_requests_become_filters(query, category, filters, ranges):
    parsed = parse_query(query)
    assert parsed.category == category
    assert parsed.filters == filters
    assert parsed.ranges == ranges


def test_unrecognised_words_stay_as_text():
    parsed = parse_query("MCP servers for PostgreSQL")
    assert parsed.category == "mcp-servers"
    assert parsed.text == "postgres"
    assert parse_query("Tools for extracting information from PDFs").category == "tools"
    assert parse_query("lama").text == "lama"


def test_filters_that_do_not_apply_to_the_category_are_dropped():
    parsed = parse_query("coding mcp servers")
    assert parsed.category == "mcp-servers"
    assert "tasks" not in parsed.filters  # mcp-servers has no "tasks" facet


# ------------------------------------------------------------------ identity


def test_url_normalisation_and_dedupe_keys():
    assert normalize_url("http://www.GitHub.com/Org/Repo.git/tree/main/x") == "https://github.com/org/repo"
    assert normalize_url("ftp://x") is None
    a = {"repo_url": "https://github.com/ollama/ollama", "package": {"pypi": "Ollama"}}
    b = {"repo_url": "github.com/Ollama/ollama/"}
    assert set(dedupe_keys(a)) & set(dedupe_keys(b)) == {"github:ollama/ollama"}
    assert "pypi:ollama" in dedupe_keys(a)


def test_open_weights_are_not_automatically_open_source():
    assert license_class("apache-2.0") == "open-source"
    assert license_class("llama3.1") == "open-weight"
    assert license_class("gemma") == "open-weight"
    assert license_class("some-custom", weights=True) == "open-weight"
    assert license_class("some-custom") == "unknown"
    assert license_class("sustainable-use") == "source-available"
    assert license_class(None) == "unknown"


def test_verification_lists_every_dimension_separately():
    summary = verification_summary({"license_identified": {"passed": True}})
    assert summary["total"] == 10 and summary["passed"] == 1
    assert {c["key"] for c in summary["checks"] if not c["passed"]} >= {"security_scanned", "execution_tested"}


def test_seed_data_is_valid_and_has_no_duplicates():
    slugs, keys = set(), {}
    for record in SEED:
        prepared = service.prepare({**record, "source": "editorial"})
        assert prepared.get("information_status", "unverified") == "unverified"
        assert prepared.get("verification") in (None, {})
        slug = service.slugify(record["name"])
        assert slug not in slugs
        slugs.add(slug)
        for k in dedupe_keys(prepared):
            assert k not in keys, (k, keys[k], slug)
            keys[k] = slug
    for a, _, b, evidence in RELATIONS:
        assert a in slugs and b in slugs and evidence.startswith("https://")


def test_prepare_rejects_bad_records():
    with pytest.raises(ValueError):
        service.prepare({"name": "x", "categories": ["nope"]})
    with pytest.raises(ValueError):
        service.prepare({"name": "", "categories": ["tools"]})
    with pytest.raises(ValueError):
        service.prepare({"name": "x", "categories": ["tools"], "website_url": "javascript:alert(1)"})


# ------------------------------------------------------ search SQL (compiled)


class _Res:
    def __init__(self, value=0, rows=()):
        self.value, self.rows = value, list(rows)

    def scalar(self):
        return self.value

    scalar_one = scalar

    def scalars(self):
        return self

    def all(self):
        return self.rows

    def scalar_one_or_none(self):
        return self.rows[0] if self.rows else None

    def first(self):
        return self.rows[0] if self.rows else None


class _CompilingDB:
    """Compiles every statement for PostgreSQL, then returns canned results."""

    def __init__(self, totals=(1,), rows=()):
        self.totals = list(totals)
        self.rows = list(rows)
        self.sql: list[str] = []

    async def execute(self, stmt):
        self.sql.append(str(stmt.compile(dialect=postgresql.dialect())))
        text = self.sql[-1]
        if text.lstrip().startswith("SELECT count(*)"):
            return _Res(self.totals.pop(0) if self.totals else 0)
        if "GROUP BY" in text:
            return _Res(rows=[("coding", 3)])
        return _Res(rows=self.rows)


def _resource(**kw):
    base = dict(
        id=uuid.uuid4(), slug="x", name="X", resource_type="models", categories=["models"], subcategories=[],
        summary="", publisher=None, license=None, license_class="unknown", pricing="free",
        maintenance_status="unknown", information_status="unverified", source="editorial", tags=[],
        attributes={}, website_url=None, source_url=None, repo_url=None, popularity=0, verification={}, network_agent_id=None,
        updated_at=datetime.now(UTC),
    )
    base.update(kw)
    return SimpleNamespace(**base)


@pytest.mark.asyncio
async def test_search_builds_valid_postgres_sql_with_facets():
    db = _CompilingDB(totals=[2, 2], rows=[_resource()])
    out = await service.search(
        db, q="3B coding models on cpu", filters={"pricing": ["free"]}, with_facets=True
    )
    assert out["total"] == 2 and out["items"][0]["slug"] == "x"
    assert out["query"]["category"] == "models"
    where = db.sql[0]
    assert "websearch_to_tsquery" not in where  # every word was understood: no leftover text
    assert "categories @>" in where and "attributes @>" in where and "jsonb_typeof" in where
    assert "facets" in out and out["facets"]["tasks"] == {"coding": 3}


@pytest.mark.asyncio
async def test_search_relaxes_to_plain_text_when_filters_match_nothing():
    db = _CompilingDB(totals=[0, 4])
    out = await service.search(db, q="3B coding models on cpu")
    assert out["relaxed"] is True and out["total"] == 4
    assert "websearch_to_tsquery" in db.sql[-2] and "similarity" in db.sql[-2]


@pytest.mark.asyncio
async def test_few_exact_matches_are_followed_by_word_matches():
    db = _CompilingDB(totals=[6, 90])
    out = await service.search(db, q="coding", filters={"pricing": ["free"]})
    assert out["exact_total"] == 6 and out["total"] == 90 and not out["relaxed"]
    assert " OR " in db.sql[1] and "websearch_to_tsquery" in db.sql[1]
    assert "CASE WHEN" in db.sql[-1].split("ORDER BY")[1]  # exact matches first
    db = _CompilingDB(totals=[60])
    assert (await service.search(db, q="coding"))["total"] == 60 and "websearch" not in db.sql[-1]


@pytest.mark.asyncio
async def test_latest_releases_keep_one_per_project():
    from app.intel import releases

    db = _CompilingDB(totals=[0])
    await releases.recent(db, latest=True)
    assert "DISTINCT ON" in db.sql[-1]


@pytest.mark.asyncio
async def test_suggest_and_detail_queries_compile():
    db = _CompilingDB()
    assert await service.suggest(db, "l") == []
    await service.suggest(db, "lama")
    assert "similarity" in db.sql[-1]
    db.rows = []
    assert await service.get_resource(db, "missing") is None
    await service.category_overview(db)
    assert "unnest" in db.sql[-1]


@pytest.mark.asyncio
async def test_unknown_category_is_rejected():
    with pytest.raises(ValueError):
        await service.search(_CompilingDB(), category="nope")


# ---------------------------------------------------------------- API params


def test_facet_params_are_validated_per_category():
    filters, ranges = parse_facet_params(
        [("f.tasks", "coding"), ("f.tasks", "chat"), ("max.parameters_b", "4"), ("q", "x")], "models"
    )
    assert filters == {"tasks": ["coding", "chat"]} and ranges == {"parameters_b": (None, 4.0)}
    for bad in ([("f.transports", "stdio")], [("f.tasks", "teleport")], [("f.parameters_b", "3")],
                [("max.tasks", "1")], [("max.parameters_b", "big")], [("f.tool_calling", "yes")]):
        with pytest.raises(HTTPException):
            parse_facet_params(bad, "models")


# ---------------------------------------------------------------- connectors


def test_huggingface_mapping():
    rec = HuggingFaceModels.map(
        {
            "id": "Org/Tiny-Coder-1B",
            "pipeline_tag": "text-generation",
            "tags": ["transformers", "gguf", "license:apache-2.0", "code"],
            "downloads": 1234,
            "createdAt": "2025-01-02T03:04:05.000Z",
            "gated": False,
        }
    )
    assert rec["source_id"] == "Org/Tiny-Coder-1B" and rec["license"] == "apache-2.0"
    assert rec["attributes"]["quantizations"] == ["gguf"]
    assert set(rec["attributes"]["inference_engines"]) == {"llama.cpp", "transformers"}
    assert rec["information_status"] == "extracted" and rec["popularity"] == 1234
    prepared = service.prepare(rec)
    assert prepared["license_class"] == "open-source"
    assert HuggingFaceModels.map({"id": "no-slash"}) is None


def test_mcp_registry_mapping_handles_both_response_shapes():
    server = {
        "name": "io.github.acme/postgres",
        "description": "Query Postgres",
        "version": "1.2.0",
        "repository": {"url": "https://github.com/acme/pg-mcp", "source": "github"},
        "packages": [{"registryType": "npm", "identifier": "@acme/pg-mcp", "transport": {"type": "stdio"}}],
        "remotes": [{"type": "streamable-http", "url": "https://mcp.acme.dev"}],
    }
    wrapped = {"server": server, "_meta": {"io.modelcontextprotocol.registry/official": {"isLatest": True}}}
    for entry in (server, wrapped):
        rec = MCPRegistry.map(entry)
        assert rec["attributes"]["transports"] == ["stdio", "streamable-http"]
        assert rec["attributes"]["install"] == ["npm", "remote"] and rec["attributes"]["remote"] is True
        assert rec["package"] == {"npm": "@acme/pg-mcp"} and rec["repo_url"] == "https://github.com/acme/pg-mcp"
        service.prepare(rec)
    old = {"server": server, "_meta": {"io.modelcontextprotocol.registry/official": {"isLatest": False}}}
    assert MCPRegistry.map(old) is None


class _NestedDB:
    def begin_nested(self):
        return self

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False

    async def commit(self):
        pass


@pytest.mark.asyncio
async def test_ingest_isolates_bad_records_and_stops_on_rate_limit(monkeypatch):
    calls = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        assert request.headers["user-agent"].startswith("InterAgentProtocol-Catalogue")
        if calls["n"] == 1:
            return httpx.Response(200, json=[{"id": "a/ok", "pipeline_tag": "text-generation"}, {"id": "bad"}])
        return httpx.Response(429, headers={"retry-after": "60"})

    actions = iter(["created"])

    async def fake_upsert(_db, record):
        return None, next(actions)

    async def no_wait(_seconds):
        return None

    monkeypatch.setattr("app.catalogue.connectors.asyncio.sleep", no_wait)
    monkeypatch.setattr(service, "upsert", fake_upsert)
    client = httpx.AsyncClient(
        transport=httpx.MockTransport(handler), headers={"User-Agent": "InterAgentProtocol-Catalogue/test"}
    )
    connector = HuggingFaceModels(client, delay=0, pipeline_tags=["text-generation", "translation"])
    stats = await ingest(_NestedDB(), connector, limit=10)
    assert stats.created == 1 and stats.seen == 1
    assert any("rate limited" in e for e in stats.errors)
