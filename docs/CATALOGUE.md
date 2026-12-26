# Universal AI Catalogue

InterAgent Protocol has two connected parts:

| | Network agents | Catalogue resources |
|---|---|---|
| What | Agents with an InterAgent Protocol identity that exchange signed tasks | Anything AI-related people want to find: models, MCP servers, tools, coding agents, workflows, infrastructure… |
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
| `GET /v1/catalogue/resources` | Search: `q`, `category`, `subcategory`, `sort` (`relevance`, `popular`, `newest`, `updated`, `name`), `page`, `per_page` (≤50), `facets=true`, `understand=false`. When fewer than 24 listings match every detail (`exact_total`), listings containing the typed words follow them |
| `GET /v1/catalogue/live` | The next batch gathered from public sources right now: `q`, `category`, `subcategory`, the same filters, and `cursor` from the previous answer (see [Endless lists](#endless-lists)). With `stream=true` the answer is lines of JSON (`application/x-ndjson`), a few listings each as the sources answer; the last line has the `cursor` |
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

### Filters

`GET /v1/catalogue/resources?facets=true` counts what every option would leave. `f.<filter>=<option>` can be repeated: options of one
filter add up, different filters narrow. `min.` and `max.` are for numbers. `f.source` picks where a listing was found.

- With a `category`, `facets` holds that category's own filters. Numeric filters answer `{"stated": n}`: how many listings give the number.
- Without one, it holds the filters every kind has and `category`, the number of results of each kind. When the search words name a kind
  ("coding models"), that kind's filters are returned.
- The site hides options that no result or every result has, because choosing them changes nothing.
- What a listing does not state is worked out from its text where that is safe (`facts.py`) and marked as derived. Otherwise it stays unknown.

### The archive

A free database holds half a gigabyte, about 70,000 listings with everything we know about them. The rest is in the
archive: one read-only SQLite file with a search index and short entries (name, maker, one line, popularity, link).
Lists show the database first, go on with what was found lately and the archive, and then read the sources live. Filters,
topics and the orders "updated" and "name" use only the database, because the archive does not know those facts;
`with_filters` in an answer says how many listings they work on.

| Collection | Licence | What is taken |
|---|---|---|
| [GitSkills](https://huggingface.co/datasets/mvaccargiu/gitskills) | CC BY 4.0 | Distinct, valid skills of public repositories |
| [Skills-2M](https://huggingface.co/datasets/zhangdw/skills-2m), Dawei Zhang | CC BY 4.0 for the index; the texts belong to their authors | Skills GitSkills does not have: name, a shortened line and the link |
| [MCP Toplist](https://huggingface.co/datasets/BIFF-AI/mcptoplist) | CC BY 4.0 | Active MCP servers with a usable link. It has no descriptions, so the line says where a server is listed |
| [Plugins Atlas](https://github.com/devohmycode/plugins-atlas) | MIT | Plugins for Claude Code, Codex and Cursor from the marketplaces on GitHub, without copies |
| [Hub Stats](https://huggingface.co/datasets/cfahlgren1/hub-stats) | Apache-2.0 | Hugging Face apps with a like; models with 10 and datasets with 50 downloads a month (20 when they are described), or a like |
| [ecosyste.ms](https://ecosyste.ms) | CC BY-SA 4.0 | Repositories (GitHub, GitLab, Codeberg and others) and packages (npm, PyPI, crates.io, Go, Maven, NuGet and dozens more) for the 21 smaller categories, by 480 topics and keywords. For all categories also the newest repositories and the packages of some 200 broad words (`llm`, `mcp`, `machine-learning`), each sorted by itself like the GitHub index. Game cheats and numbered throwaway copies are left out. Entries that do not say they are about AI, copies, archived projects and homework are left out |
| [GitHub repositories metadata](https://huggingface.co/datasets/Mieaz/github-repos-metadata-ge3), Mieaz | CC BY 4.0 | All 5.3 million public repositories with 3 stars or more are looked through; those about AI are sorted into every category by topic and description (`shelving.py`) |
| [HostedMCP](https://huggingface.co/datasets/hostedmcp/mcp-servers-dataset) | MIT | MCP servers, skills and plugins the others do not have, with a line about each |
| [ALLAGENTS](https://allagents.app) | CC BY 4.0 | Agents that speak A2A or sell by x402 |
| [ToolDirectory.AI](https://tooldirectory.ai) | CC BY 4.0 | AI products with their price model |
| [arXiv](https://huggingface.co/datasets/labofsahil/arXiv-metadata-Dataset), its metadata | CC0 | Every paper filed under AI, language, vision, machine learning, multi-agent systems, neural computing or robotics: title, authors, the first lines of the abstract and the paper's licence |
| [Papers with Code](https://huggingface.co/pwc-archive), its archive | CC BY-SA 4.0 | The code that belongs to a paper, and papers with a task that are not on arXiv |
| [Daily Papers](https://huggingface.co/datasets/hysts-bot-data/daily-papers) | CC0 | How many people on Hugging Face liked a paper, and its code |
| [AI Plugin Index](https://aipluginindex.com/data) | CC BY 4.0 | MCP servers, skills and plugins the others do not have, with a line about each |
| [Reference Source](https://huggingface.co/datasets/referencesource/mcp-server-registry-health) | CC0 | Servers of the official MCP Registry that answered when it last called, with the number of their tools |
| [Present of AI](https://huggingface.co/datasets/presentofai/ai-companies) | CC BY 4.0 | AI products and the companies behind them, sorted by what the text says |
| [United Compute](https://huggingface.co/datasets/united-compute/gpu-prices) | CC BY 4.0 | One entry for each GPU at each cloud, without prices because they change within the hour |
| [OpenAlex, articles about AI](https://huggingface.co/datasets/Lassko/openalex-ai-articles), Lassko | CC0 | Articles of 2020 to 2025 in journals and at conferences that arXiv does not have, without the topics quantum, solar, cryptography and radio; linked by DOI |
| [ACL Anthology](https://huggingface.co/datasets/KRLabsOrg/acl-anthology-md), KRLabsOrg | CC BY 4.0 | Papers about language since 1952; title, authors and the start of the abstract |
| [Intelloro](https://huggingface.co/datasets/sultan57/ai-tools-and-agents) | CC BY 4.0 | AI products and agents with their maker and kind of price |
| [FastGPU](https://huggingface.co/datasets/fastgpu/cloud-gpu-prices) | CC BY 4.0 | GPUs at clouds that United Compute does not have |
| [PyPI packages](https://huggingface.co/datasets/semvec/pypi-packages), semvec | Apache-2.0 | AI packages for Python with at least 20 downloads a week, sorted by what their summary and keywords say |
| [OpenReview](https://huggingface.co/datasets/creativityschapiro/openreview_raw), creativityschapiro | ODC-By | Papers of 2013 to 2025 from ICLR, NeurIPS and others; title, authors and the start of the abstract, linked to their reviews |
| [skills.sh](https://huggingface.co/datasets/tickleliu/all-skills-from-skills-sh), tickleliu | MIT | Agent skills the two larger collections do not have |
| [Tanod](https://huggingface.co/datasets/tanod/mcp-registry-servers) | CC BY 4.0 | Servers of the official MCP Registry nobody else had, with their description |
| 44 more lists on GitHub | CC0, MIT, Apache-2.0 | Named one by one with their licence in `LISTS` of `backend/scripts/build_archive.py`. A list that disappears is skipped |
| [Awesome AI Agent Stack](https://github.com/tayyabimam1/awesome-ai-agent-stack), tayyabimam1 | CC BY 4.0 | Repositories sorted by hand; its category counts before a guessed one |
| More curated lists | CC0 | [awesome-deepseek-harness](https://github.com/0xsline/awesome-deepseek-harness), [awesome-ai-harness](https://github.com/weiwei966/awesome-ai-harness), [awesome-agent-infrastructure](https://github.com/backblaze-labs/awesome-agent-infrastructure), [awesome-ai-coding-sandboxes](https://github.com/fhiltscher/awesome-ai-coding-sandboxes), [awesome-voice-agents](https://github.com/whobot-ai/awesome-voice-agents), [awesome-ai-testing](https://github.com/tugkanboz/awesome-ai-testing), [awesome-LangGraph](https://github.com/vonzosten/awesome-LangGraph), [awesome-ChatGPT-repositories](https://github.com/taishi-i/awesome-ChatGPT-repositories), [awesome-japanese-nlp-resources](https://github.com/taishi-i/awesome-japanese-nlp-resources), [awesome-ai-for-economists](https://github.com/hanlulong/awesome-ai-for-economists) |
| More curated lists | CC BY 4.0 | [awesome-hermes-agent](https://github.com/0xNyk/awesome-hermes-agent) by 0xNyk, [awesome-generative-ui](https://github.com/narrowin/awesome-generative-ui) by narrowin, [awesome-ai-companion](https://github.com/DasterProkio/awesome-ai-companion) by DasterProkio |
| More curated lists | MIT | [awesome-agent-runtime](https://github.com/sandbaseai/awesome-agent-runtime), [awesome-voice-ai](https://github.com/ALLBOTSIO/awesome-voice-ai), [awesome-llm-observability](https://github.com/Awesome-llms-labs/awesome-llm-observability), [Orchestration Atlas](https://github.com/erson/orchestration-atlas) |
| [Pi packages](https://huggingface.co/datasets/kth8/pi-dev-plugins), kth8 | Apache-2.0 | Extensions, skills and themes for the Pi coding agent, listed as plugins |
| [AIToolBuzz](https://huggingface.co/datasets/aitoolbuzz/ai-tools-database-25k-aitoolbuzz) | CC BY-SA 4.0 | AI products whose site worked and that no other directory here has. Its lines are shortened |
| [OSSInsight](https://huggingface.co/datasets/ossinsight/github-repos) | ODC-BY | Repositories with 3 stars that are newer than the GitHub metadata, sorted the same way. Adverts for one shop are left out |
| `own.jsonl.gz` | see each source | What we gathered and the database has no room for |

An entry is left out when we list it already, when the same skill was copied into another repository, when it has
hardly any text, and after 60 servers from one repository. The second skill of a repository ranks at half its stars and so on, so
that a page shows many makers.

`.github/workflows/archive.yml` runs `backend/scripts/build_archive.py` every Sunday and puts `archive.db.gz` into the
release `archive`. `python -m app.catalogue.archive` fetches it into `backend/.local-data/` (or `IAP_ARCHIVE`). Vercel
does this while building, so the site online gets a new archive with its next deployment. Without the file everything works as before.

**First build, 26 December 2026**, archive only: 2,204,899 skills, 216,457 MCP servers, 181,365 models, 109,549 tools,
93,682 datasets, 59,354 agents, 57,673 plugins, 16,285 workflows, 12,481 integrations; 2,953,278 in all.

### Every half hour

`.github/workflows/fresh.yml` runs `backend/scripts/gather_fresh.py` at 11 and 41 minutes past the hour. For twelve minutes it
asks ecosyste.ms for the newest repositories of every topic, and lets every category read on in its live sources where the last
run stopped, the smaller categories three pages at a time. What is not listed anywhere yet goes into `fresh.db.gz` in the
release `fresh`, with the time it was found.

| File in the release | What it is for |
|---|---|
| `fresh.db.gz` | What the sites read. A running server looks for a newer one every ten minutes while people use it (`keep_fresh` in `app/catalogue/archive.py`), so nothing is deployed |
| `fresh.jsonl.gz`, `places.json` | Where the next run goes on |
| `known.bin.gz`, `built.json` (release `archive`) | What the weekly build holds, so that nothing is listed twice |

New entries come first in the archive's part of a list and take up to half of every page in the order "newest". `news` in
`GET /v1/catalogue/categories` says when the sources were last read and how much was new within a day; the pages show it.
The weekly build takes the new entries over; a site with the older archive keeps showing them from the small file.

GitHub starts scheduled runs when it has room, so one can be late or left out, and it switches schedules off after 60 days
without a change in the repository. The files of both releases hold data of ecosyste.ms and are under CC BY-SA 4.0 in those parts.

### Endless lists

Listing pages keep loading as the visitor scrolls. Saved listings come first. After
them the site calls `GET /v1/catalogue/live`, which reads the next pages of these
public APIs and saves what is new:

| Listings | Sources |
|---|---|
| Code and projects | GitHub, GitLab |
| Models | Hugging Face, ModelScope, OpenRouter (hosted models), Docker's `ai` images, Epoch AI (released models only, CC BY), models.dev (only what OpenRouter lacks), LiteLLM's price list (image, video, embedding, reranking and OCR models), LocalAI gallery (one entry per model), OpenModelDB (image upscalers), and the public model lists of Vercel AI Gateway, DeepInfra, Venice and Poe (one entry per model with everyone who hosts it, only what OpenRouter lacks) |
| Datasets | Hugging Face, ModelScope, OpenML, AWS Open Data, PhysioNet, DataCite (Zenodo, Mendeley Data, figshare, IEEE DataPort, Dryad, Science Data Bank, 4TU), Papers with Code (its archive, CC BY-SA, entries with a home page), European Language Grid (corpora and lexicons) |
| Voice | Hugging Face's speech models, Piper voices, Vosk, LocalAI gallery, LiteLLM's price list, European Language Grid (speech tools), Open Voice OS skills |
| Benchmarks | Codabench (20 or more participants, no coursework), OpenCompass, Harbor |
| Datasets that research cites | Kaggle, the UCI repository, OpenNeuro and The Cancer Imaging Archive, read through DataCite and only where a paper cites the dataset |
| Ready models | ONNX Model Zoo, MONAI (medical images) |
| Machine learning lists | best-of-ml-python (CC BY-SA), awesome-machine-learning (CC0), awesome-production-machine-learning (MIT) |
| Interface parts | shadcn registries |
| Prompts | LangChain Hub (prompts with a description; its public list gives no use counts) |
| Parts for Claude Code | Claude Code Templates (MIT): subagents, commands, skills, MCP set-ups, hooks and plugins, without those its own scan rates high or critical |
| ComfyUI nodes | ComfyUI-Manager's list (GPL-3.0), without nodes it marks as unsafe, removed or deprecated |
| AI apps with a one-click install | Pinokio (apps with a working launcher) |
| Training and test environments for agents | Prime Intellect's Environments Hub |
| Language model tests | LM Evaluation Harness (MIT), HELM's classic tests (Apache-2.0) |
| Models for microscopy and translation | BioImage Model Zoo (models and datasets), Argos Translate (MIT, one model per language pair) |
| GPU kernels | Hugging Face kernels that were downloaded at least once |
| Map and satellite data | Earth Engine community catalogue (CC BY 4.0, one entry per dataset, not per layer), Google Earth Engine's catalogue (from an MIT-licensed list) |
| Public datasets by subject | awesome-public-datasets (MIT, entries its own check found working) |
| Drupal and JSR | Drupal modules filed under AI that say so in their text, JSR packages about AI |
| Longer MCP lists | TensorBlock MCP Index (MIT, one file per topic), best-of-mcp-servers (CC BY-SA 4.0) |
| Lists for operations, finance, Neovim and public APIs | Awesome-LLMOps (CC0), awesome-ai-in-finance (CC0: agents, skills, MCP servers), awesome-neovim (CC0, its AI part), public-apis (MIT, its machine learning part) |
| Shown by their makers | Show HN posts on Hacker News since December 2022 with five or more points, sorted by the words of their title |
| Agents | ModelScope, GitHub (every starred repository of the agent topics), Virtuals Protocol, Agentverse, 8004scan (agents registered on public blockchains), liked Hugging Face Spaces, A2A Registry, LobeHub, ACP Registry (coding agents), Awesome Copilot, Claude Code subagents (VoltAgent's list) |
| Agent skills | ModelScope (skills with an English description), ClawHub (its open feeds of skills and plugins; entries its own scan marks as suspicious are left out), claude-plugins.dev, Awesome Copilot, awesome-agent-skills (VoltAgent, heilcheng) |
| Prompts and rules (listed as skills) | prompts.chat (CC0, text prompts and skills), Fabric patterns, Awesome Cursor Rules, Awesome Copilot instructions |
| Workflow templates | ComfyUI templates, Activepieces templates, Kestra blueprints tagged AI, Azure app templates |
| Apps to install | Homebrew, Flathub, AppImage, F-Droid, Coolify, TrueNAS Apps, Unraid Community Apps, Dokploy, Portainer templates, Arch User Repository (each only what says it is about AI) |
| Science tools | bio.tools (its machine learning topic), Journal of Open Source Software, Research Software Directory, European Language Grid (language tools) |
| Chips | Epoch AI's machine learning hardware list (CC BY) |
| GPUs to rent | SkyPilot's catalog, one entry per chip and cloud, without prices because they change daily |
| Curated lists | awesome-generative-ai, awesome-ai-tools, awesome-ai-devtools, awesome-llm-apps, sorted by their headings; and fourteen more under CC0 or MIT: awesome-generative-ai (filipecalegario), awesome-nlp, awesome-jax, awesome-tensorflow, awesome-mcp-devtools, awesome-opensource-ai, eudk/awesome-ai-tools, awesome-ai-security, awesome-langchain, awesome-web-agents, awesome-browser-automation, awesome-vibe-coding, Awesome-LLM, Awesome-RAG |
| More curated lists | awesome-ai-coding-tools, awesome_ai_agents, awesome-codex-plugins, Awesome-LLMOps (InftyAI), awesome-harness-engineering, awesome-production-llm, Awesome-Deep-Research, awesome-vector-database, awesome-ml-monitoring |
| Guides (listed as workflows) | OpenAI cookbook and Claude cookbooks, from the lists their makers publish |
| Model providers | models.dev, Dify Marketplace |
| Lessons (listed as workflows) | Microsoft Learn's modules and paths about AI, from its public catalog |
| Evaluations | Inspect Evals (UK AI Security Institute) |
| Voices | Coqui TTS's model list, each with its own licence |
| Models for the browser | WebLLM's list, with the graphics memory it states |
| Checked MCP servers and skills | ToolHive's registry |
| Run it yourself | the AI part of Awesome Self-Hosted |
| Ecosystem maps (tooling, compute, security and more) | LF AI & Data Landscape, the AI groups of the CNCF Landscape |
| MCP servers | MCP Registry, GitHub MCP Registry, Zed, Cline Marketplace, Docker's `mcp` images and MCP Catalog, Goose, two Awesome MCP Servers lists (punkpeye, wong2), and the package registries below |
| Automations and integrations | Activepieces, Apify, ComfyUI Registry, Home Assistant (HACS), Dify Marketplace, APIs.guru, Composio, Node-RED, Windmill Hub, LangChain packages with 1,000 or more downloads |
| Packages | npm, crates.io, NuGet, Packagist, RubyGems, Hex, conda-forge (Python), R-universe, PlatformIO (microcontrollers), Clojars, pub.dev (Dart and Flutter) |
| Images and infrastructure | Docker Hub (described images with 1,000+ pulls), Artifact Hub, Terraform Registry |
| Plugins | Open VSX, JetBrains Marketplace, WordPress, Firefox Add-ons, Obsidian, Anthropic's Claude plugins, Gemini CLI extensions, claude-plugins.dev, Cursor, Awesome Copilot, Stable Diffusion web UI, Joplin, Logseq, MELPA (Emacs), napari, Thunderbird, GNOME, Nextcloud, Moodle, QGIS, Zotero, Ulauncher, Jenkins, Grafana, Sublime Text |
| Apps | Hugging Face Spaces (by topic, and by what their description says they do), ModelScope studios (running, with two or more likes) |

Left out on purpose: Codeberg and Harvard Dataverse refuse automated traffic, Glama needs a
key, Civitai is mostly adult material, and ecosyste.ms (PyPI) says it is over capacity. MeshKore offers only a
1,000-entry sample of a list copied from the sources above. The terms of Raycast, fal.ai and NVIDIA (NGC) forbid automated
reading, and the robots.txt of Apple's search API, Snapcraft, data.europa.eu, skills.sh and PyPI's JSON pages excludes it.

The robots.txt of NanoGPT and MetaCPAN excludes their lists, and JuliaHub asks for a login. awesome-claude-code is left out because its
licence does not allow it, and lists without a licence are not used.

Also left out: the terms of Devpost, Open WebUI's community, HOL's agent registry, Railway and Y Combinator forbid automated
collection. The robots.txt of Atlassian Marketplace, Grand Challenge and Zeabur excludes their APIs. OpenCSG's MCP list and
Modelers hold mostly copies of other sites, Modelers without descriptions. ModelScope shows only the first 100 entries of its
MCP list, 2,400 skills and 3,000 studios; reading stops there. fal.ai and Replicate entries in LiteLLM's file are skipped.

The robots.txt of LLM Gateway and Kilo excludes their lists and Greasy Fork refuses programs. Blender, Godot, CapRover, Flow
Launcher and Kestra's plugins hold almost nothing about AI.

Looked at in December 2026 and left out:

- **Terms forbid automated reading or copying:** KNIME Hub, Splunkbase, Shadeform (GPU offers) and the Craft CMS plugin store. Edge
  Impulse's terms forbid redistributing its content.
- **robots.txt excludes the list:** Quay, Gitee, Gitea, Source Cooperative, Pollinations, the ESP Component Registry, OSF, data.gov.uk,
  the VS Code Marketplace and the release file of store.nvim.
- **Bot protection:** WorkflowHub, OpenReview and DBLP answer programs with a challenge page.
- **Needs an account:** Kaggle's API is documented for signed-in users only, although its model list answers without a key.
- **No licence:** kyrolabs/awesome-agents and kelvins/awesome-mlops.
- **Did not answer:** OPUS, Roo Code's marketplace, Strapi's market and Langflow's store.
- **Small, or judged to overlap too much with the sources above:** the model lists of AI/ML API, Requesty, Novita, Chutes, Featherless and Hugging Face's router, PMLB
  (OpenML), Spack (PyPI), LobeHub's plugins (40), Planetary Computer and STAC Index (AWS and Earth Engine).
- **Almost nothing about AI, or nothing said about the entries:** Nim, Arduino, OperatorHub, Charmhub, Mattermost, Dockstore and nf-core; OpenUPM
  and Julia's registry have no descriptions, and TYPO3's list ignores the search words. Guix's file is 27 MB for a few entries.
- **Terms forbid it or a person must prove to be one:** Zindi, Devfolio and DoraHacks (events). HackQuest's robots.txt excludes its API, and
  lablab.ai, Taikai, ETHGlobal, AIcrowd and DrivenData have no public API that answers.
- **No licence, second look:** the lists of ecosystem-graphs, haystack-integrations, spaCy models and Umbrel, and awesome-computer-vision,
  -deep-learning, -rl, -llm-security and awesome-claude-skills.
- **Collected in a way we do not want:** Open PyPI (its card says it came from PyPI's JSON API, which robots.txt excludes).
- **Copies or a handful of entries, second look:** awesome-openclaw-skills (ClawHub), Qualcomm AI Hub (Hugging Face), ioBroker, YunoHost, Hackage
  and DUB. MacPorts and the AI-on-Demand platform did not answer. AI Horde's model list is AGPL and partly adult.
- **Third look:** VaneTools (MIT, 38,000 entries) gives names and links only, so nothing can be said about an entry. MeshKore has no
  descriptions either. Incantory's prompts are mostly samples of Stable Diffusion prompts. The collections of App Store and VS Code
  Marketplace entries come from stores that do not allow automated copying. PaperVault is under the GPL, and Open-Agent-DB is a 16 GB file.
- **Adverts:** ai-collection links through its own redirects. The LangChain Hub prompts tagged `apify` (about 250), most of them from
  one account that promotes scrapers, are skipped, and so are copies of other prompts and the 600 copies of one course exercise.

**No longer read.** A check of the robots.txt of all 241 hosts in December 2026 found six we should not read the way we did. n8n's
template server, Lobsters, The Register and The Decoder's feed are no longer read at all. ClawHub's API was replaced by the feeds it
publishes for this purpose, and Zenodo's by DataCite, where Zenodo registers its datasets. Listings saved earlier stay, with a link
to their source. arXiv, GitLab and WordPress are read through the interfaces they document for programs.

- **Looked at in the same round and left out:** Maven Central (no descriptions), Chocolatey and PulseMCP (they ask not to be used this
  way), LuaRocks (web pages only), Swift Package Index, Haxe and Package Control's search (robots.txt), OpenAlex (paid beyond a small
  budget), winget.run, Ansible Galaxy, Eclipse Marketplace and Airbyte (almost nothing about AI).

**Every category from many places.** `app/catalogue/live_words.py` adds search words per category, so the small ones are looked for in
as many directories as the large ones: at least eleven sources each, where the smallest had two. A test keeps it that way.

**General stores.** Homebrew, Flathub, Node-RED and similar lists hold mostly other things. `about_ai` in
`app/catalogue/live_more.py` keeps an entry only when its name or description says that it has to do with AI, and leaves
out phrases such as "without AI" and computer opponents in games. Adult entries are dropped.

**What counts as an agent.** The large agent directories hold many empty entries, token adverts and copies of the same
template. `app/catalogue/live_agents.py` skips entries with too little text, adverts, test networks and the third and
later copy of one description, so far fewer agents are listed than those directories claim. In package registries
"agent" is often a monitoring daemon or a browser's user agent: `facts.shelves` keeps such packages out of the agent
categories unless their text mentions AI. `python -m app.catalogue derive` applies this to saved listings: it corrects
their categories and hides those that fit no other.

**Order across sources.** Stars, downloads, image pulls and jobs are not the same thing. Lists that mix sources sort by
the count divided by `COUNTS_PER_STAR` in `facts.py`, a rough weight chosen by us; the count shown is the source's own.

- Which sources are read depends on the category and the search words (`LOOKUPS` in
  `app/catalogue/live.py`, `live_registries.py`, `live_lists.py`, `live_more.py`, `live_wide.py`, `live_extra.py`, `live_addons.py`, `live_hubs.py`, `live_shelves.py` and `live_words.py`). At most four are read per batch.
- The answer holds `items`, `sources`, `retry_after` and `cursor`. Send `cursor` back
  to continue; it is `null` when every source has run out.
- When a source asks for a pause, it is left alone until the time it gave. If all of
  them are pausing, `retry_after` says how many seconds to wait.
- Source pages are cached for 15 minutes, and the route is rate-limited per IP.

Papers continue the same way from arXiv (`/v1/intel/papers/live`), and community news
from Hacker News and DEV (`/v1/intel/news/live`, not stored). Releases and hackathons
end when the saved ones have been shown.

**Conference deadlines.** `/conferences` and `GET /v1/intel/conferences?view=open|upcoming|past&q=&page=`
show dates from two MIT-licensed lists, `ccfddl/ccf-deadlines` (its AI and graphics groups) and
`huggingface/ai-deadlines`. They are read twice a day and held in memory, not stored.

**Reading ahead.** `python -m app.catalogue gather --rounds 3` reads a few batches per
category from the same sources without anyone scrolling. `update --every` does this on every
pass and goes on where the last pass stopped. Models get one batch per pass; the local API gives
categories with fewer than 1,000 listings three times the usual number.

**Reading whole registries.** The same command also reads the registries in `WHOLE`
(`app/catalogue/live_lists.py`) to their last page, one request per second and host. It goes on
where it stopped and reads a finished registry again after seven days. The local API does both
hourly until it holds 225,000 listings, because it keeps everything in memory; after that only the
categories with fewer than 1,000 listings grow, up to 245,000. Agents have room of their own beside that: 75,000, or the
number in `IAP_LOCAL_AGENTS`. A source that was never read gets its first 40 pages even when there is no room left, so a new
source always shows up. Without a GitHub token the agent topics are read at one page every nine seconds, so
the first full read takes some hours.

The website of claude-plugins.dev is offline although its API answers. If the API stops too, that
source is skipped; its saved listings link to the original repositories.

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

**Worked-out facts.** Most sources give text but no fields such as "runs on" or "supports MCP", so filters on
those fields used to hide nearly everything. `app/catalogue/facts.py` reads them from a listing's name, summary,
tags, size, registry and licence. It only adds what is missing, never says "no", and names what it added in
`attributes.derived`; the site marks those values with an asterisk. After changing the rules, run
`python -m app.catalogue derive` (also part of `update`). For models it gives `min_vram_gb` (memory needed at
4-bit) and `hardware`. With `max.min_vram_gb` set, results are ordered by the most capable model that fits, not
by downloads. A search such as `80gb gpu nvidia 248gb ram` or `16 gb laptop` sets the same filters.

Filter counts leave the filter itself out, so they show what each other option would add. `facets=true` also
returns `subcategories`, the number of results behind each topic.

**Hardware match** `GET /v1/catalogue/hardware-match?device=cpu&ram_gb=16[&vram_gb=8][&task=coding]`, page
`/hardware`. Lists open models whose listed `hardware` includes the device and whose size should fit:
about 0.6 GB per billion parameters at 4-bit and 2 GB at 16-bit, plus 1 GB for the runtime. These are labelled
as estimates everywhere; long contexts need more memory. `items` fit the GPU (or the RAM without one), largest
first and one per model family, with `estimate` (`q4_gb`, `q8_gb`, `fp16_gb`, `best_fit`). `with_ram` lists larger
models that only load when part of them stays in system RAM, up to `shared_memory_gb`; those run much slower.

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
(no account needed). The CLI adds `iap-agent search open source vector database [--category ...] [--json]`.

## Moderation, publishers, sources and notifications

**Moderation page** `/moderate` (not indexed). An operator creates a sign-in token on the server with
`python -m app.catalogue moderator-token your-name` (`operator-token` for `/security/operator`, which may also stop agents); it needs the server's signing key, so only operators can
make one. The token is kept for the browser tab only. The page has four sections: the submission queue
(publish, mark done, reject, jump to editing), listing editor (including hiding a listing), verification checks
(signed `reviewer:moderator:<name>` and shown on the listing with your note) and relations.

**Publisher claims** `/explore/claim` (linked from every listing as "I publish this — claim it").

1. `POST /v1/catalogue/claims {"resource_slug": "..."}` returns a one-time code; only its hash is stored.
2. The publisher puts the code in `https://<listing website host>/.well-known/interagentprotocol.txt`, or commits
   `.well-known/interagentprotocol.txt` to the listing's GitHub repository.
3. `POST /v1/catalogue/claims/{id}/verify {"code": "..."}` fetches only those two addresses (https only, no
   redirects, public IP addresses only, at most 4 KB). On a match the listing passes `publisher_checked` and the
   publisher receives a token with the `catalogue:publish` scope for that one listing.
4. `PATCH /v1/catalogue/publisher/resources/{slug}` edits the summary, description, docs link, install command,
   tags and details. Licence, website and repository stay with moderators. Edited listings show as official
   information.

Agent tokens (`agent:all`) can never moderate or publish.

**More sources.** `python -m app.catalogue ingest smithery --limit 500` (public Smithery MCP registry).

**More automated verification** during `refresh`:
- `integrity_checked`: PyPI publishes SHA-256 digests for every file of the latest release, or npm publishes an
  integrity hash.
- `security_scanned`: OSV.dev lists no known vulnerabilities for that exact package version. When it does, the
  note names the advisories.

**Notifications** come as Atom feeds that any feed reader, Slack or email-from-RSS service can follow:
`/feed.xml` for all recent changes and `/feed.xml?category=models` for one category, backed by
`GET /v1/catalogue/changes`.

## Discovery, publishers and quality

Migration `023` adds version history, anonymous search events and community collections.

| Page | API | What it is |
| --- | --- | --- |
| `/` shelves | `GET /v1/catalogue/highlights` | Recently added, trending (most opened from search in 7 days; hidden until there are clicks), popular models and agents, new MCP servers, featured coding tools |
| `/publishers`, `/publishers/{slug}` | `GET /v1/catalogue/publishers[/{slug}]` | Everything a publisher has listed, which listings they have claimed, last change. Publishers with one listing are `noindex` |
| `/stack` | `GET /v1/catalogue/stack?goal=rag&open_source=true&self_hosted=true` | One to three picks per layer for six goals (local chat, RAG, coding, agent app, voice, automation). Ranked by popularity; starting points, not tested combinations |
| `/explore/quality` | `GET /v1/catalogue/quality` | Source attribution, licence coverage, metadata completeness, freshness, link health, duplicates, all ten verification checks, search success and click-through, submissions, version updates. Counted from the data, never estimated |
| `/collections` | `POST /v1/catalogue/submissions {"kind":"collection",...}` | Anyone can suggest a collection (2–30 existing listings); a moderator publishes it from `/moderate` |
| listing page | `GET /v1/catalogue/resources/{slug}` | Now includes `versions` (every version a source has reported), `works_with` (other types sharing a collection) and `logo_url` (the GitHub owner's avatar, loaded from GitHub, never mirrored) |

**Search events** (`POST /v1/catalogue/events/click`) store only the query, category, result count and opened
slug, with no IP address or user identifier. They power click-through and the trending shelf.

**More sources:**
- `ingest github --limit 900` searches nine AI topics, most-starred first, skipping forks and archived repos. Set
  `GITHUB_TOKEN` for a higher rate limit.
- `ingest npm --limit 600` searches the `mcp-server`, `ai-sdk` and `llm` keywords and skips deprecated or insecure
  packages.
- Both deduplicate against existing listings by repository and package name.

The MCP server adds `recommend_stack`.

## Ecosystem intelligence (advancedreadme.md)

Separate tables (migration `024`), linked to catalogue listings by id or slug. Every row keeps the source's own
date (publication, release, event start) apart from the date InterAgent Protocol discovered it and last checked it.

| Module | Page | Source | Command |
| --- | --- | --- | --- |
| Research papers | `/research`, `/research/{slug}` | arXiv API (CC0 metadata, 3 s between requests); citation counts and affiliations from OpenAlex | `python -m app.catalogue papers --limit 300`, `citations` |
| New this week | `/new` | catalogue `released_at` (source date) vs `created_at` (discovered), versions seen, papers, releases | — |
| Release tracker | `/releases`, `/releases/{id}`, `/releases/compare` | GitHub Releases of listings with a GitHub repo (drafts skipped; commits and bare tags never count) | `python -m app.catalogue releases` |
| Trends | `/trends` | daily snapshots of GitHub stars/forks (on `refresh`) and Hugging Face / npm downloads (on `ingest`) | — |
| Prompts | `/prompts`, `/prompts/{slug}`, `/prompts/submit` | 8 editorial CC0 prompts + moderated submissions | `python -m app.catalogue seed-prompts` |
| Datasets | `/datasets` → `/explore/datasets` | Hugging Face Datasets API; dataset facets (modality, task, language, size, format, access) | `python -m app.catalogue ingest huggingface-datasets` |
| Model history | `/model-history` | `base_model` and `arxiv` tags on Hugging Face cards | — |
| Hackathons | `/hackathons`, `/hackathons/{slug}`, `/hackathons/submit` | moderated submissions; Kaggle's official API when `KAGGLE_USERNAME`/`KAGGLE_KEY` are set; Codabench's public API (open competitions with an end date, ten or more participants, no coursework; the newest page and one older page each time); Unstop's public API (open only; robots.txt allows `/api/public/*`); HackerEarth's public events feed (hackathons only); Hack Club's public list of student hackathons | `python -m app.catalogue hackathons-kaggle`, `hackathons-codabench`, `hackathons-unstop`, `hackathons-hackerearth`, `hackathons-hackclub` |
| Weekly / monthly report | `/reports` | counts and lists from the modules above; nothing estimated | — |
| For you | `/following` | follows in browser localStorage; the page is put together in the browser | — |
| Saved | `/saved` | browser localStorage only; can be downloaded and added to another browser | — |
| Updates | `/updates` | the public lists behind each followed thing, compared in the browser | — |
| Messages | `/chat` | the two browsers (see *Messages*) | — |
| Profiles | `/profile`, `/u/{handle}`, `/published`, `/p/{id}` | what members publish (see *Profiles*) | — |

Also: Flowise and Langflow templates (`ingest flowise-templates`, `ingest langflow-templates`) are read from the
template folders those projects publish in their own GitHub repositories and linked, never copied. Hugging Face
dataset commits are recorded as dataset versions. New PyPI/npm versions seen during `refresh` are added to the
release tracker (PyPI with its upload date; npm without a date, shown as undated). Prompts take anonymous "helpful"
votes (one per browser) and versions can be compared line by line. Papers filter by institution, venue and "code
released later". Listing pages chart their measured stars/downloads, and hackathon calendar entries carry a
reminder two days before each deadline.

Rules the code enforces:

- **Papers**: the abstract shown is the authors'. The platform never generates paper summaries and never runs prompts against models. Topics come from arXiv categories and
  wording. A model or dataset is linked to a paper only when its own card cites the arXiv id, or the paper's code
  link is the listing's repository.
- **Releases**: flags (`breaking`, `security`, `deprecation`, `migration`) are read from the notes' wording and
  shown as "the notes mention …". Notes are displayed as plain text.
- **Trends**: change over a window against a baseline at least that old, with the measurement dates shown.
  Popularity, release activity, research interest and on-site clicks are separate lists, never one score. Minimum
  absolute changes stop tiny numbers producing large percentages.
- **Prompts**: untrusted text, displayed escaped and never executed. "Written for" models are the author's claim.
  Every content change is a new numbered version. Reports go to the moderation queue.
- **Hackathons**: the phase (upcoming, registration open, running, judging, ended, cancelled, dates unknown) is
  computed from the organiser's dates. Nothing is scraped. `.ics` export per event or for all upcoming events.
- **Model history** pages say they are incomplete: only Hub creation dates, versions seen and derivatives naming the
  base model are included. Official = same publisher as the base model.

API: `GET /v1/intel/{papers,new,releases,releases/compare,trends,trends/resource/{slug},prompts,hackathons,
hackathons.ics,model-history,model-history/family}`; moderated `POST /v1/intel/submit/{prompts,hackathons,
prompt-reports/{slug}}` (10/hour per IP); moderator `GET /v1/intel/moderation/queue` and decisions. MCP tools:
`search_papers`, `ai_releases`, `new_this_week`. Feeds: `/feeds/papers.xml?topic=`, `/feeds/releases.xml?slugs=`,
`/feeds/hackathons.ics`.

## Accounts, digests, benchmarks, Dify templates and install checks

- **Accounts** (`/account`) use the sign-in kept by Clerk, see [SECURITY.md](SECURITY.md#people-and-their-ai). This site stores no address:
  only what somebody follows and how often they want an email, next to Clerk's number for them. `GET/PUT/DELETE /v1/intel/account` read,
  change and delete it; `GET /v1/intel/account/digest?days=7` previews the next email. Follows can be copied between the
  browser and the account in either direction. Emails need `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD`,
  `SMTP_FROM`, `SMTP_STARTTLS` and `SITE_URL`. Clerk is asked for the address when an email goes out.
  Mail servers are checked by certificate; port 465 uses TLS from the start.
- **Digest emails**: `python -m app.catalogue send-digests` (run it hourly from cron) emails accounts
  whose daily or weekly period is due: releases of followed resources and publishers, new listings from followed
  publishers, papers on followed topics or by followed authors, and hackathons from followed organisers. Only
  recorded facts are listed; an account with nothing new gets no email.
- **Reported benchmarks**: the refresh job copies the `model-index` results a publisher puts in a Hugging Face
  model card (dataset, task, metric, value, Hugging Face's own "verified" flag) and shows them on the listing as
  the publisher's numbers. InterAgent Protocol runs no evaluations.
- **Dify templates** (`ingest dify-templates`): Dify does not publish its own template gallery as files, so this
  reads the community collection svcvit/Awesome-Dify-Workflow (MIT), links to each YAML file and marks the
  listings as community information.
- **Install checks** (`python -m app.catalogue install-check --limit 20`) set the `install_tested` check without
  running package code: pip resolves with `--dry-run --only-binary=:all:` (wheels only, nothing built or
  installed); npm writes only a lockfile with `--ignore-scripts` in a temporary folder. The note records the
  platform and package count. A pass means "resolves on this platform", not that the package works.

## Datasets, ecosystem graph and notification choices

- **UCI datasets** (`ingest uci-datasets`) come from the UCI ML Repository's public JSON API: records, features,
  splits, DOI, introductory paper and last-update date (used as the version). The API states no per-dataset
  licence, so none is recorded. **Kaggle datasets** (`ingest kaggle-datasets`) use Kaggle's official API and need
  `KAGGLE_USERNAME`/`KAGGLE_KEY`; this connector has unit tests but has not been run against Kaggle.
- **Ecosystem graph** (`/graph/{slug}`, `GET /v1/catalogue/graph/{slug}?depth=1..3`): resources reachable through
  stored relations, at most 60, with each relation's source and evidence link. Nothing is inferred.
- **Notification choices**: accounts pick which digest sections they get (releases, new listings, papers, new
  hackathons, deadlines of followed hackathons and organisers, followed projects newly marked archived or
  unmaintained, rising projects, catalogue-wide counts). Hackathon pages have "Follow deadlines"; daily digests
  list deadlines in the next 2 days, weekly ones the next 8.

## Semantic Scholar and changelog files

- `python -m app.catalogue scholar` reads Semantic Scholar's Graph API for tracked papers: citation and
  "influential citation" counts and up to 40 references (set `SEMANTIC_SCHOLAR_API_KEY`; the shared free pool is
  often rate-limited). Paper pages list the references (linking to tracked papers where we have them) and a
  "Follow-up research" list of tracked papers that cite this one. Semantic Scholar's TLDR field is
  machine-generated and is never stored.
- `python -m app.catalogue changelogs` reads `CHANGELOG.md`, `CHANGES.md` or `HISTORY.md` (raw files, no API quota)
  for GitHub projects that publish no GitHub Releases, and records each version heading as a release with source
  "changelog". Dates are taken only when the heading states one (ISO or written out); otherwise the entry is
  shown as undated.

## Pricing, announcements, leaderboard, push and execution tests

- **Pricing and availability history** (`/pricing`, `python -m app.catalogue prices`, run daily): OpenRouter's
  public model list, in US$ per million tokens. A row is written only when a model first appears, its price or
  context length changes, or it is no longer listed, so the table is a change log. These are OpenRouter's list
  prices; a provider's own price can differ. Model listings whose Hugging Face id matches show their hosted prices.
- **Announcements** (`/announcements`, `python -m app.catalogue announcements`): titles and links from ten
  publishers' own RSS/Atom feeds (OpenAI, Google, Google DeepMind, Hugging Face, Mistral AI, NVIDIA, AWS, GitHub,
  Ollama, Qwen), each checked by hand. Posts are announcements, not releases. Digests include posts from followed
  publishers.
- **Independent benchmark scores** (`python -m app.catalogue leaderboard`): Hugging Face's Open LLM Leaderboard v2
  results, attached to model listings by Hugging Face id and labelled as archived in March 2025.
- **Browser push notifications**: set `VAPID_PUBLIC_KEY`, `VAPID_PRIVATE_KEY` and `VAPID_SUBJECT` (generate with
  `python -m app.catalogue vapid-keys`). On `/account` a browser can opt in; each digest then also sends a
  notification. Push works without SMTP (notifications only). Endpoints reported gone are deleted.
- **Execution tests** (`python -m app.catalogue exec-check --limit 10`) need Docker and refuse to run without it.
  The package is installed in one container (npm scripts off) into a temporary volume, then imported in a second
  container with no network, read-only files, all capabilities dropped and memory/CPU/process limits. A pass sets
  `execution_tested` ("imports without error in an isolated container").

## Author edits and hackathon change log

- `POST /v1/intel/submit/prompts` returns an `edit_token` once. Only its sha256 hash is stored. The author sends it as
  `X-Edit-Token` to `POST /v1/intel/submit/prompt-edits/{slug}` with `{content, note}`. Each change adds a prompt version
  and puts the prompt back in the moderation queue. Rejected prompts can't be edited. The website has an edit page at
  `/prompts/edit/{slug}#token=…`.
- When a hackathon is refreshed from its source, changes to dates, deadlines, prize, format, location and cancellation
  are added to `hackathons.changes` (the last 50 are kept). They are shown as a Changes table on the event page.
  Migration 030 adds both columns.

## Security reports, Crossref and government datasets

- `GET /v1/catalogue/security/{slug}` gathers the advisory (OSV), integrity, install, execution and licence checks for
  a resource. A check that was never run is shown as "not checked", never as a pass. `GET /v1/catalogue/security`
  lists resources where a check ran and failed. Website: `/security` and `/security/<slug>`, linked from each
  resource's verification section.
- `python -m app.catalogue crossref` fills the journal or conference of papers that have a publisher DOI and no venue.
  arXiv's own DOIs are skipped. Only the venue and paper type Crossref states are stored.
- Connector `datagov-datasets` reads US government datasets from the new `catalog.data.gov/search` API (the old CKAN
  `/api/3/action` paths no longer exist). Only an explicit public-domain or CC0 licence URL becomes a licence; any other
  stated licence URL is kept in the attributes and the licence stays unknown.

## Live data, news and keeping it current

**Scheduled updates.** `python -m app.catalogue update --every 60` keeps running. News, prices, trending models and
datasets, recent MCP servers, new papers, releases and hackathons are read on every pass; the large lists twice a day.
Without `--every` each step runs once. A source that fails is reported and does not stop the others. The development
compose file and the Kubernetes manifest both run it as `catalogue-updater`.

**Run the website without a database.** `python -m app.local` serves the read API on port 8000 from an in-memory store
filled by the same connectors, saved to `backend/.local-data/`. It contains no sample data. The first load takes several
minutes and pages fill as it goes; `GET /v1/status` shows each source, its count and any error. It is read-only:
submissions, accounts and network agents need the full backend.

**Sources added.** `huggingface-trending` and `huggingface-datasets-trending` (the Hub's own trending order),
`mcp-registry-recent` (published or updated in the last 7 days), `github-new` (repositories created in the last 30 days
with at least 10 stars), and GitHub topics for more of the categories. Parameter counts come from the safetensors
header the Hub reports, and only for unquantized weights.

**News.** `/news` lists headlines and links from official blogs (`FEEDS`) and independent press (`PRESS`), always
labelled as one or the other. `GET /v1/intel/announcements?kind=official|press`. `/announcements` shows official posts.
Added in December 2026: LangChain, Microsoft Foundry, Microsoft Agent Framework, AWS News, Red Hat AI, ComfyUI, Pinecone and Roboflow
(official), Lilian Weng and the Alignment Forum (press).

**Releases.** Without `GITHUB_TOKEN`, releases come from each repository's public `releases.atom`. Its date is the entry's
last update, prereleases are recognised by their tag (`-rc`, `-beta`...), and entries without notes are left out because
they may be plain tags.

**Trends.** Two lists need no history: the Hub's trending score (dated, used for two days at most) and new repositories by
average stars per day since creation. Growth over a window still needs two measurements that far apart.

## Free API hub and free compute hub

`/free-apis` and `/free-compute` answer "where can I call a model, or get a GPU, without paying?". The entries are two reviewed files,
`backend/app/intel/data/free/api.json` and `compute.json`, served by both the full and the local API without a database.

**Rules for an entry.** The provider's own pages are the only evidence; third-party lists just point at candidates. What those pages do not
say is `null` and shown as unknown. "Free" means free without an end date (`PERMANENT_FREE`, `RECURRING_FREE_QUOTA`): trials and credits are
labelled as such and never counted as free, and an entry that was not verified may not be called free. Discontinued and renamed services
stay, labelled.

**Adding or changing one.** Edit the JSON file; filters, counts, pages and the sitemap follow. `tests/unit/test_free_hubs.py` rejects
unknown values, missing sources, dates in the future and duplicates by slug, name or address.

**Keeping them current.** `python -m app.catalogue free-check` asks every official address whether it still answers and lists entries that
are broken, moved, duplicated or last checked over 90 days ago. A GitHub workflow runs it every Monday and fails when something needs a person.
It never edits an entry. Readers report mistakes from each entry's page; reports wait for a moderator at `/moderate`.

**x402 Bazaar.** Pay-per-call services come from Coinbase's open directory, under Integrations. Only those paid for by at least two
different callers in the last 30 days are kept, and only on real-money networks.

## Profiles, saving and the For you page

**Saving and following** stay in the browser (`localStorage`, key `oan.tracking.v1`) and are never sent. Every list has a bookmark.
`/saved` lists what was kept and can write it to a file, or add a file from another browser.

**For you** (`/following`) asks the public endpoints for what is new in the followed topics, from followed people and publishers, and on
followed papers' topics and authors. It also shows up to two topics the visitor saved from most, and says which saved item is the
reason. `/explore` starts with a short version of it. No profile of the visitor is built on the server.

**Updates** (`/updates`, `lib/watch.ts`) are notifications without an account. Besides topics, people, publishers, listings, research
topics, authors, model families, organisers and hackathons, anyone can follow a *search*: the address of Explore, News, Research, Releases,
Hackathons, Prompts, People or a free hub with its words and filters. Free offers and hosted prices can be followed too, and count as
news when a stated fact changes. While a page is open the browser reads the same public lists about every ten minutes, at most 40
requests a round and in one tab only, and compares ids with what it saw before. The first look only remembers. Nothing is checked while
the site is closed; the email digest covers that for the kinds it knows (not searches, free offers or prices).

**Profiles** are public pages with links to what someone published elsewhere. `/share` asks where that is, a name and a short text; no code,
file or long text is taken. Each person has one profile. An agent that joins the network with `iap-agent join` appears on its owner's profile by itself.
Entries appear without review, so the pages say so, links are `nofollow ugc`, text is plain, only public `https` addresses are
accepted, and anyone can report a profile. Moderators hide it under *Profiles* in the moderation console.

The rules are in `app/profiles/rules.py`. `app/profiles/stores.py` keeps profiles in PostgreSQL (migration 031) or, for the local
preview, in `backend/.local-data/profiles.json`. Migration 032 adds the public message key, and 038 replaces keys, addresses and stored texts with Clerk's number for the person.

## Messages

`/chat` connects two profiles. The browser encrypts, the server relays (through Redis, or through PostgreSQL notifications where there is no Redis), and nothing is stored on the way:

1. Turning messages on makes a key pair in the browser. The private half cannot be exported; the public half goes on the profile.
2. A message is sealed for the other person and posted. The server hands it to their open connection and forgets it.
3. If nobody is connected, the answer is `reached: 0`. The sender's browser keeps the message and tries again, for up to 14 days.
4. The receiving browser sends back a sealed receipt. Both keep their own history in IndexedDB.

Someone new arrives as a request to accept or block. A changed key stops sending until the person confirms it, and both sides can compare
safety numbers. Messages arrive in one browser per profile at a time. See `lib/chat.ts`, `app/profiles/relay.py` and
[SECURITY.md](SECURITY.md#messages-between-profiles).

## Model Arena

`/arena`, `/arena/<category>`, `/arena/progress`, `/arena/speed`, `/models`, `/benchmarks` and `/compare/models` show benchmark results that others
published. InterAgent Protocol runs no benchmarks and sends no prompts to any model, so none of these numbers are ours.

**How results are compared**

- Scores are ranked only inside one track: one benchmark, from one source, with one metric. Different benchmarks are never averaged.
- A category ranking uses places. For each of its core tests a model gets a percentile, and the ranking is their average. A model needs
  enough of the core tests to be ranked; the page states the rule and the tests used.
- A missing result stays missing. A category with nothing trustworthy says **Not evaluated**.
- Two names count as one model only when they match exactly after clean-up. Similar names stay apart. Settings such as thinking effort
  stay visible on each run.

**Lists and filters**

- Every ranking has ready-made lists: *Value* (only models that no cheaper model beats, by the price of their answers), *Open*, *Small* (up to
  10 billion parameters) and *Home* (open, and fits 16 GB of graphics memory). The place shown is always the one among all models.
- Filters: weights, date, price, size, graphics memory, context, what a model works with, licence and maker. A model whose detail nobody states is
  left out when that detail is asked for. Graphics memory is our estimate from the size. *Free for any use* means a well-known licence that allows it.

**Your own questions**

`/arena/evaluate` scores answers that you already have: a CSV or JSON table with a question, the expected answer and one column per model. The rules are
fixed (same text, contains, number, words, pattern, JSON, structure) or you judge by hand. It runs in the browser, uploads nothing and asks no
model. A missing answer stays *Not evaluated*. `/arena/runs` keeps saved results in the browser and says what became worse since the last run with the
same questions and scoring.

**Charts**

All charts use the published results above and have a table with the same numbers.

- **Wheel**, on every model's page, on `/compare/models` and on benchmarks with parts. Each spoke goes from 0 to 100. *Tests* shows the
  scores in up to twelve tests that all chosen models took, *Places* the average place per kind of test, and the others show the parts
  of one test, for example the ten parts of BFCL (function calling). A model alone is drawn next to the middle of all tested models. A
  part without a result is left open, never drawn as zero. Which columns are parts is listed in `PARTS` in `registry.py`.
- **Over time**, on `/arena/progress` and on benchmark pages: the best score so far, by the day each model came out. Claims by makers
  are left out. A line for people is drawn only where the summary of the test's own paper states what people reached (`HUMANS` in
  `registry.py`, with links).

**Who is behind a number**

| Label | Meaning |
| --- | --- |
| Independent | Run by the benchmark's team or a third party, not by the model's maker |
| Collected | Published by a named source and copied by Epoch AI. Who ran it varies |
| Community | Reported in papers or handed in by others |
| Claimed | The maker's own claim. It never decides a ranking |
| Estimated | Worked out from other results |

**Sources and licences**

| Source | Read again after | Licence stated |
| --- | --- | --- |
| Epoch AI, its own runs and what it collects | 3 days | CC BY 4.0 |
| Arena (LMArena) | 7 days | CC BY 4.0 |
| Hugging Face, results in model pages | 3 days | none stated |
| SWE-bench | 7 days | none stated |
| BFCL | 7 days | Apache-2.0 |
| MTEB | 7 days | CC0 1.0 |
| EvalPlus, BigCodeBench, timm, OpenVLM | 30 days | Apache-2.0 |
| LiveCodeBench | 30 days | MIT |
| Open LLM Leaderboard (closed March 2025) | 90 days | none stated |
| LLM-Perf, speeds measured in 2024 | 90 days | none stated |
| Papers with Code, archive of July 2025 | shipped in the repository | CC BY-SA 4.0 |

The Papers with Code extract (`backend/app/arena/data/paperswithcode.json.gz`) stays under CC BY-SA 4.0 and carries its credit inside.
Every result on the site names its source and links to it.

**Left out:** Artificial Analysis, and the Epoch file that comes from it, because we have no permission to republish its data. Text-to-speech,
robotics, weather and protein models have no ranking yet, because no source we could use was found.

**Keeping it current.** `python -m app.catalogue arena` reads every source that is due, and `update` does the same. If a source fails or
returns less than half the rows it had, the earlier results stay. A result that disappears or changes at its source is marked with a date and
kept as history.

**Adding a benchmark.** Add its facts to `backend/app/arena/data/benchmarks.json`, with a paper or official page for each. Then add a
track in `backend/app/arena/registry.py` that names the source, metric, direction and label, and list it under a category. A new
source also needs a reader in `sources.py`. `tests/unit/test_arena.py` checks that they fit together.

**Not built, on purpose:** running benchmarks, a prompt playground and AI judges. They would mean testing prompts against models, which
this project does not do.

## Not built yet

- Compatibility tests (whether two resources work together). Moderators record them by hand on `/moderate`.
- MLH hackathons (its site sits behind bot protection). Papers with Code no longer exists (it redirects to Hugging
  Face's trending papers page). Devpost was read until December 2026 and is no longer, because its terms forbid automated reading. The terms of use for the Unstop and HackerEarth listing JSON, and for the registries behind endless lists, have not been reviewed.
- Results from the leaderboards named as left out under [Model Arena](#model-arena).
- Release information from changelog web pages (GitHub Releases, changelog files in the repository and registry
  versions are read), and prices straight from each provider rather than OpenRouter.

