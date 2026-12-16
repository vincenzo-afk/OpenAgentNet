# Universal AI Catalogue

OpenAgentNet has two connected parts:

| | Network agents | Catalogue resources |
|---|---|---|
| What | Agents with an OpenAgentNet identity that exchange signed tasks | Anything AI-related people want to find: models, MCP servers, tools, coding agents, workflows, infrastructure… |
| Stored in | `agents` (+ trust, tasks, negotiations…) | `catalogue_resources` (+ relations, source records, submissions) |
| Website | `/hub`, `/share`, `/collaborate` | `/explore`, `/explore/<category>`, `/r/<slug>` |
| API | `/v1/agents`, `/v1/tasks`, `/v1/public/agents` | `/v1/catalogue/*` |

A resource can point at a network agent (`network_agent_id`), but no resource
has to register as an agent to be listed. This document covers the catalogue.
The product vision it implements is in [`advreadme.md`](../advreadme.md).

## What is built (phases 1–2, foundations of 3)

- **One catalogue table** with shared fields (canonical slug, type, categories,
  links, licence, pricing, provenance, verification, timestamps) and typed
  per-category metadata in `attributes`.
- **30 categories** (`backend/app/catalogue/taxonomy.py`), each with its own
  subcategories and filters. There is no global filter panel: models filter by
  parameters, context, hardware and quantization; MCP servers by transport,
  auth and install method; coding agents by surface, MCP and skills support.
  Adding a category or filter is a change to that one file.
- **Search** (`backend/app/catalogue/service.py`): PostgreSQL full-text search,
  trigram matching for typos and autocomplete, facet filters, facet counts,
  five sort orders and server-side pagination.
- **Practical requests** (`backend/app/catalogue/query.py`): "3B open-weight
  coding models that run on CPU" becomes `category=models,
  parameters_b≤3.6, availability=open-weight, tasks=coding, hardware=cpu`.
  The website shows the interpretation, and if it matches nothing the search
  falls back to the words as typed.
- **Detail pages** with only the fields that apply, official links, install
  instructions, licence and pricing, technical metadata, evidence-backed
  relations, alternatives and per-source attribution.
- **Verification in ten separate dimensions** (source, publisher, metadata,
  documentation, licence, integrity, security scan, install, execution,
  compatibility). Nothing is shown as checked unless it was.
- **Information status** on every listing: official, extracted, community,
  verified or unverified.
- **Licences recorded as published.** Public weights are classed
  `open-weight`, not `open-source`, unless the licence itself is an
  OSI-approved one.
- **Ingestion connectors** (`backend/app/catalogue/connectors.py`) for the
  Hugging Face Hub API and the official MCP Registry, with duplicate
  resolution, merge rules and source records.
- **Community submissions** (new resources, corrections, duplicates,
  ownership claims), held for moderation.
- **SEO**: server-rendered pages, dynamic titles and descriptions, canonical
  URLs, Open Graph, JSON-LD, `sitemap.xml`, `robots.txt`, and `noindex` on
  filtered and sorted views so only meaningful pages are indexed.

## Running it

```bash
cd backend
alembic upgrade head                                    # creates the catalogue tables (needs pg_trgm)
python -m app.catalogue seed                            # editorial starter set (46 resources)
python -m app.catalogue ingest huggingface --limit 200  # most-downloaded models per task
python -m app.catalogue ingest mcp-registry --limit 500 # servers from the official MCP Registry
```

The starter set is a small, hand-picked list with links to each official
source. Every entry is marked **unverified**: it records what the publisher
states and has passed none of the verification checks.

## Duplicates and merging

Two listings are the same resource when they share a GitHub repository
(normalised to `owner/name`), a package (`npm:`, `pypi:`) or a Hugging Face
id. When an incoming record matches an existing one:

- The same source updates the fields it owns.
- Another source only fills **empty** fields and adds categories, tags and
  attributes it knows. It never overwrites `official` or `verified` listings.
- Every source's own version of the fields is kept in
  `catalogue_source_records`, with a content hash and fetch time, so
  conflicts stay visible and attributable.

Ingestion isolates bad records (one failure does not stop a run), stops on
HTTP 429 instead of hammering the source, and identifies itself with a
generic User-Agent.

## API

All read endpoints are public and rate-limited (240/min per IP; submissions
10/hour).

| Endpoint | Purpose |
|---|---|
| `GET /v1/catalogue/categories` | All categories with counts |
| `GET /v1/catalogue/categories/{slug}` | One category with its filters |
| `GET /v1/catalogue/resources` | Search: `q`, `category`, `subcategory`, `sort` (`relevance`, `popular`, `newest`, `updated`, `name`), `page`, `per_page` (≤50), `facets=true`, `understand=false` |
| `GET /v1/catalogue/resources/{slug}` | Full resource page data |
| `GET /v1/catalogue/suggest?q=` | Autocomplete (categories and resources) |
| `GET /v1/catalogue/interpret?q=` | How a request is turned into filters |
| `GET /v1/catalogue/verification-checks` | The ten verification dimensions |
| `GET /v1/catalogue/sitemap` | Slugs and update times for the sitemap |
| `POST /v1/catalogue/submissions` | Suggest, correct, report a duplicate or claim a listing |

Filters are one query parameter per value, so every filtered view is a plain
shareable URL. Values of one filter are OR-ed and different filters are
AND-ed:

```
/v1/catalogue/resources?category=models&f.tasks=coding&f.hardware=cpu&max.parameters_b=4&sort=popular
```

Unknown filters, unknown values and wrong types return `400` rather than being
silently ignored.

## Phases 3–5 (freshness, coverage, discovery)

**Freshness and link checks.** `python -m app.catalogue refresh [--limit 100] [--older-than-days 7] [--no-links]`
re-reads each listing's GitHub repository (stars, last push, archived, licence), PyPI and npm packages (version,
licence) and checks that every official link answers. It fills only empty fields, records each source for
provenance, and writes the `license_identified` and `source_checked` verification checks with a note saying
exactly what was checked. It stops cleanly when an API rate-limits it; set `GITHUB_TOKEN` for a higher limit.
To run it on a schedule set `CATALOGUE_REFRESH_INTERVAL_HOURS` (0, the default, means off) and
`CATALOGUE_REFRESH_BATCH`.

**Maintenance status** comes from the last push: active (within 180 days), maintained (within two years),
unmaintained, or archived.

**Coverage.** The starter set now covers 82 resources across every phase-4 category: tools, skills, datasets,
RAG, evaluation, security, providers, compute, research papers, SDKs, UI, memory, voice, fine-tuning tooling and
automation platforms. Open data licences (CC0, CC-BY, ODC-BY) count as open.

**Meaning-based search (optional).** Point `CATALOGUE_EMBEDDING_URL` at any OpenAI-compatible `/embeddings`
endpoint that returns 768 dimensions, such as Ollama at `http://localhost:11434/v1` with `nomic-embed-text`
(`CATALOGUE_EMBEDDING_MODEL`, `CATALOGUE_EMBEDDING_API_KEY`). Run `alembic upgrade head` (migration 022), then
`python -m app.catalogue embed`. Search then adds closeness of meaning to the keyword score, so "talk to my PDFs"
finds RAG tools without sharing a word. If the embedding server is down, search falls back to keywords for a
minute at a time; it never fails because of it. Responses say `"semantic": true` when it was used.

**Compare** `GET /v1/catalogue/compare?slugs=a,b,c` (2–4), page `/compare`. Rows that differ are marked.

**Hardware match** `GET /v1/catalogue/hardware-match?device=cpu&ram_gb=16[&vram_gb=8][&task=coding]`, page
`/hardware`. Lists open models whose listed `hardware` includes the device and whose size should fit:
about 0.6 GB per billion parameters at 4-bit and 2 GB at 16-bit, plus 1 GB for the runtime. These are labelled
as estimates everywhere; long contexts need more memory.

**Collections** `GET /v1/catalogue/collections[/{slug}]`, pages `/collections`. Defined in
`app/catalogue/extras.py`.

**Moderation** (operators with the `catalogue:moderate` or `admin` scope; ordinary agent tokens never pass):

| Method | Path | Does |
| --- | --- | --- |
| GET | `/v1/catalogue/moderation/submissions?status=pending` | Queue, oldest first |
| POST | `/v1/catalogue/moderation/submissions/{id}` `{"decision":"accept"\|"reject"}` | Accepting a new resource publishes it as community information |
| PATCH | `/v1/catalogue/moderation/resources/{slug}` | Edit fields; attributes are validated, URLs must be http(s) |
| POST | `/v1/catalogue/moderation/resources/{slug}/verification` | Record one check with a note, signed by the reviewer |
| POST | `/v1/catalogue/moderation/resources/{slug}/relations` | Add an evidence-backed relation |

**For agents.** The MCP server adds `search_catalogue`, `get_catalogue_resource` and `models_for_hardware`
(no account needed). The CLI adds `oan-agent search open source vector database [--category ...] [--json]`.

## Not built yet

- A moderation web UI and publisher accounts (the API above is ready for one).
- More connectors: Smithery, n8n/Dify/Flowise/Langflow template galleries.
- Automated verification beyond licence and links: checksums, security scans, install tests.
- Notifications when a followed resource changes.
