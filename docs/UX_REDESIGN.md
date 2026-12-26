# UX redesign: plain words for everyone

The public site was written for people who already knew what an MCP server, a facet or a manifest is. This redesign
kept every feature and every address, and changes what people read first. No existing API answer changed.

## 1. Audit: what got in the way

| Where | Problem for a newcomer | Weight |
|---|---|---|
| Home | "Agents, networked.", seven protocol primitives and a terminal. The purpose came after the technology | High |
| Menu | Ten equal links, crowded on a laptop. "Hub", "Releases" and "Research" had no explanation | High |
| Explore | 30 categories side by side, many named in jargon ("RAG Ecosystem", "Harness Engineering") | High |
| Search | The placeholder and every example needed technical knowledge | High |
| Filters | Up to a dozen open groups such as "License type", "Transport", "Quantization" | High |
| Listing page | No main action. Install commands and benchmark tables came before price and permission to use | High |
| Share | Asked for a handle, version, endpoint, tags and capabilities; spoke of Ed25519, DID and manifests | High |
| Hub | Input was raw JSON, trust was "0.94", and five code tabs sat beside the one way to try an agent | High |
| Errors | "The catalogue API is not reachable. Run `python -m app.catalogue seed`" | High |
| Introductions | Explained our data sources instead of what the page is for | Medium |
| Loading | A plain spinner, and no sign at all while the next page was on its way | Medium |

## Since then: one word

Names of topics, menu entries and buttons are now one word where one word is enough. This replaces the longer names in sections 2 to 5.

| Place | Words |
|---|---|
| Menu | Start, Explore, Free, News, Connect, **More** (Fresh, Tools, Network), **Publish** |
| Topics | Agents, Apps, Automations, Add-ons, Connectors, Skills, Models, Voice, Browsers, Coding, No-code, Offline |
| Your pages | Following, Updates, Messages, Saved, Profile |
| `/share` | **Publish**: Anything, Agent, By AI. The form is Describe, Abilities, Publish |
| `/connect` | One message to copy. The manual steps are closed |
| `/collaborate` | **Teamwork**: Computers, Agents, Teams |

The home page opens with "Agents, networked." again and its animated letters. The logo (`components/site/Logo.tsx`) is three shining agents joined by arcs; it turns slowly in the header. An entry without a logo
shows a small drawing of its kind instead of a letter. The page that listed people is gone; `/published` lists what was published.

## 2. The simplified flow

```
Home ─ "Find the right AI for the job"
 ├─ says what they need ──► Results ──► One listing ──► "Open the official website"
 ├─ picks a goal (/start) ─► Results      │  price · may I reuse it · kept up to date?
 ├─ wants it for free ─────► Free AI      └─ Technical details (closed)
 └─ made something ────────► Share ─► show it on my page │ let people use it here │ let my AI app do it

Coming back ─► bell (what changed) · messages · For you
```

## 3. Page by page

| Page | What is there now |
|---|---|
| Menu | Start here, Find AI, Free AI, News, People, **More** (three groups, each entry with a line of explanation), bell, messages, For you, **Share yours** |
| `/` | One sentence of purpose, search, six goals, three starting points, how it works in three steps, twelve kinds of AI. The agent network is in a closed "For developers" section |
| `/start` | Ten goals, free search, topic picker, next steps, and eleven words explained |
| `/explore` | Twelve kinds for everyone first. Eighteen developer kinds in one closed section |
| `/explore/<kind>` | Plain name and sentence, with the technical name after it. Up to ten everyday questions as filters, the rest under **More filters** |
| `/r/<name>` | One main button, then *Good to know*: cost, reuse, upkeep. *Technical details* holds installing, scores, prices, specifications and connections |
| `/share` | Three ways to share. The form is *Describe it → What it can do → Check and share*; address name, version and keywords are under **More options** |
| `/hub` | "Try an agent": a text box and an answer in words. Exact input, exact data, code and identity are one click away |
| Free AI, news, research, updates, trends and others | Introductions say what the page is for |
| Errors | Say whose fault it is, what is safe and what to do next. Unknown addresses get a page with a search |

### Shared pieces

| Piece | File | Use |
|---|---|---|
| Plain words | `frontend/src/lib/plain.ts` | The only place for display names of topics, filters and options, the goals and the glossary |
| Closed depth | `.s-under` on a native `<details>` | Every "Technical details" looks and works the same |
| Hint | `components/site/Hint.tsx` | A question mark that explains one word on hover, focus and tap |
| Loading | `components/site/Loader.tsx` | The logo turns faster and its three agents light up one after another. It stands still for visitors who asked for less motion. `RouteProgress` shows it only when a page takes longer than 0.2 s |
| Skeletons | `Skeletons` in `components/site/Loader.tsx` | The outlines of the next cards or rows, inside every list without an end, in the places the real ones will take. Screen readers hear the sentence beside them instead |
| Scrolling | `ScrollEffects` in `components/site/Effects.tsx`, "scrolling" in `site.css` | Entries rise into place once as they come into view. The header steps aside while reading on and returns on the way back. The home page's heading sinks away, and a thin line shows how far down the page is (not on lists without an end) |
| One by one | `ListBones` and `FilterBones` in `Loader.tsx`, `s-come` in `site.css` | Find AI shows its heading and search box at once. Results follow, then the filters with their counts, because counting takes longer than finding. The first entries come up one after another, and new results appear source by source |
| Empty and failed | `components/catalogue/Unavailable.tsx`, `(site)/error.tsx`, `(site)/not-found.tsx` | One voice for trouble |

## 4. Before and after

| Before | After |
|---|---|
| Agents, networked. | Find the right AI for the job. |
| Search models, agents, MCP servers, tools… or describe what you need | What do you want to do? |
| Try: *3B open-weight coding models that run on CPU* | For example: *remove the background from a photo* |
| License type: Open weights | Am I free to reuse it? Partly, limits apply |
| Pricing: Usage based | Price: Pay as you go |
| Trust 0.94 | Trust 94 of 100 |
| Input (JSON) → Send task | Your text → Send |
| Identity → Capabilities → Publish | Describe it → What it can do → Check and share |
| Endpoint, *where tasks are delivered* | Web address, *where we send the tasks* |
| Save your private key now | Save your key file |
| No MCP Servers match these filters, here or at the sources | Nothing matches all of these choices. Remove one, or start again |
| Gathering more from public sources | Looking for more across the web |

## 5. Replaced terms

| Was | Is now (technical name stays beside it) |
|---|---|
| MCP servers | App connectors |
| Workflows & automation templates | Ready-made automations |
| Plugins & extensions | Add-ons |
| Agent skills | Skills for assistants |
| Local inference | Run AI on your computer |
| Low-code platforms | Build without code |
| Coding agents | Coding assistants |
| RAG | Answers from documents |
| Vector databases | Search by meaning |
| Observability | Watching AI at work |
| Evaluation & benchmarks | Tests and scores |
| Agent harnesses | Safe places to run agents |
| Datasets | Data collections |
| Publisher | Maker |
| Releases | Software updates |
| Hardware match | Will it run on my computer? |
| Stack builder | Plan a project |
| Catalogue quality | How good is our data? |
| Capabilities | What it can do |
| Handle | Address name |
| Alternatives | Similar things |

## 6. Notes for implementation

- The API keeps its own names. Translate on display with `topicName`, `oneOf`, `FILTERS` and `plainValue`; an unknown value falls back
  to the general label, so a new category or option never breaks a page.
- Page titles for search engines carry both names, as in "App connectors (MCP servers)".
- Never write a claim the data does not support. "The maker does not say" is an answer.
- Do not add a `loading.tsx` to `(site)`: streaming starts before `notFound()` runs, so missing pages would answer 200 instead of 404.
- Closed sections are native `<details>`. They work without JavaScript, by keyboard and with find-in-page.
- Animations stop when the visitor asks for less motion.
- Scroll effects never hide anything beforehand: without JavaScript every entry is simply there. The line and the sinking heading are
  CSS only and need a browser that knows scroll-driven animations; others show the page without them.

### Writing rules

1. Say what someone can do, then how. 2. One idea per sentence. 3. Use "you" and "we". 4. Name a button after its result.
5. A technical word is welcome when it is explained or when only developers will meet it. 6. In an error, say what to do next.

## 7. Acceptance checklist

| Check | How it is met |
|---|---|
| The purpose is clear in 10 seconds | Heading, one sentence and a search box on the first screen |
| The main task works without docs | Goal or search → listing → official website |
| No needless jargon on first screens | Home, start, explore, listing, share and hub read without technical words outside closed sections |
| Advanced details are there, not forced | *Technical details*, *More filters*, *More options*, *Use it elsewhere*, *For developers* |
| Clean and trustworthy | One layout, one main button per page, every listing says who provided the details |
| Everything still works | All addresses kept, filters are still plain links, developer snippets and exact JSON are still there |

These were checked by us in a browser at desktop and phone width. They have not been tested with newcomers yet; watching five people
who do not work in software find an AI for a task of their own is the next step worth taking.
