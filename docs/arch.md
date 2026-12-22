# Architecture

`crawlme` separates discovery, page processing, analysis and scheduling.
Data models live in their owning packages and are exported through `__init__.py`.
Goals and extraction specifications live in `goals/`; task records and run-wide data live in `runtime/`.
`prompts.py` holds LLM instructions and input formatting.
Stage modules own model calls, retries and response validation.
`goals/enhancer.py` owns goal enhancement and `apply_enhancement`, shared by crawl and replay.
The caller decides whether to preserve an explicit publication cutoff. Importing
`goals` exposes models and specification helpers without loading the enhancer or LLM clients.

## Data ownership

| Location | Types |
|---|---|
| `urls/models.py` | URL identity and raw links |
| `goals/models.py`, `goals/spec.py` | Goals and extraction specifications |
| `runtime/task.py` | Task records |
| `pioneer/models.py` | Candidates and frontier entries |
| `digest/models.py` | Fetch results, pages and retained payloads |
| `analysis/models.py` | Analyses, result items, extracted fields and feedback |
| `discovery/models.py` | Harvest results |
| `platforms/models.py` | Feed entries, listings and content problems |
| `dedup/models.py` | Validated groups and grouping responses |
| `runtime/state.py` | RunState and typed PageState records for unfinished pages |

Component-specific types stay beside their component. Ranking decisions and history
live in `pioneer/ranker.py`; frontier snapshots live in `pioneer/frontier.py`.
RunState and PageState live in `runtime/state.py`. RunState holds the page execution
records, and PagePipeline updates their fetched pages and stage progress. ID helpers
live in `util/ids.py` and date helpers in `util/dates.py`.

Packages export their public types through `__init__.py`. Where loading an
implementation would create an import cycle, the package loads that export when it
is first accessed. Importing a page or analysis model does not load its workers.

## Components

```mermaid
flowchart TB
    subgraph pioneer["1. pioneer/ · candidate selection · coordinated by CrawlPipeline"]
        candidates["Candidate<br>URL, text, source, depth"] --> filter["PreFilter<br>scope, depth, dedup, robots, publication cutoff"]
        filter -->|allowed| buffer["Frontier / RoundRobinBuffer<br>unranked candidates, rotation between sources"]
        buffer -->|rank_pump drains a batch| ranker["pioneer/ranker.py · LLMRanker<br>scheduled by RankingWorker"]
        ranker -->|RankingWorker enqueues kept items| queue["Frontier / PriorityQueue<br>priority, aging, budgets, domain cooldowns"]
        ranker -->|dropped| dropped["No fetch"]
    end

    queue -->|fetch_pump calls pop_next| dispatch["scheduler/pipelines/crawl.py<br>dispatch PagePipeline tasks"]

    subgraph digest["2. digest/ · fetch and extract · coordinated by PagePipeline"]
        fetcher[DispatchingFetcher] -->|HTTP| http[HttpFetcher]
        fetcher -->|rendering| browser["PlaywrightFetcher<br>saved session, selected response payloads"]
        http -->|FetchResult| extractor["TrafExtractor<br>text, Markdown, publication metadata"]
        browser -->|FetchResult| extractor
    end
    dispatch --> fetcher

    subgraph analysis["3. analysis/ · classify pages · scheduled by AnalysisWorker"]
        analyzer["Analyzer<br>relevance, fields, evidence checks"]
        analyzer -->|failed call| retry["Retry queue with limited attempts"]
        retry -. delayed attempt .-> analyzer
    end
    extractor -->|Page| analyzer
    analyzer -->|AnalysisResult via sink| sink["AnalysisWorker.apply<br>persist and tally through Tracker"]

    canonical["urls/Canonicalizer"]
    subgraph discovery["4. discovery/ · find candidates · scheduled by DiscoveryWorker"]
        harvest["Harvester<br>reads saved HTML and payloads"]
        harvest -->|unclaimed page| links[extract_links]
        links --> canonical
    end
    adapters["platforms/ · FeedAdapter<br>Instagram / Reddit / RSS"]
    harvest -->|claimed page| adapters
    adapters -->|listing entries only| canonical
    adapters -. rendering requirements .-> fetcher
    analyzer -->|after initial attempt| harvest
    canonical -. new Candidate objects .-> candidates
```

The numbered stages follow one candidate URL. `rank_pump` and `fetch_pump` run
concurrently across different candidates, sharing the frontier's two queues.
`FetchWorker` returns the fetched response. PagePipeline calls `PersistWorker.save_raw`
before invoking Extractor, then `PersistWorker.save_extracted` before analysis.
Harvesting follows the initial analysis attempt and can proceed while a failed
analysis waits for a retry. Analyzer output goes to its sink. Discovery reads the
saved page inputs. Dashed arrows show delayed work or candidates for a later pass.

| Location | Responsibility |
|---|---|
| `ui/cli/` | Parse commands, apply settings, build goals, report results |
| `ui/wizard/` | Guide users through model setup, optional dependencies and browser login |
| `ui/install.py` | Check and install project dependencies for the wizard and dashboard |
| `config/` | Define settings, select fields for each configuration source and manage named presets |
| `ui/cli/__init__.py` | Dispatch commands, close LLM clients, emit reports and apply exit codes |
| `ui/cli/report.py` | Format crawl, replay and dedup reports and derive exit codes |
| `scheduler/engine/factory.py` | Create a generic Engine and bind a supplied Pipeline |
| `scheduler/pipelines/factory.py` | Assemble and inject workers and their component dependencies |
| `scheduler/engine/engine.py` | Run lifecycle, stopping and admission policy, checkpoint timing |
| `scheduler/pipelines/crawl.py` | Module calls, pumps, page tasks, retry execution and dedup |
| `scheduler/pipelines/page.py` | Process pages, resume stages, admit candidates and paginate |
| `scheduler/workers/ranking.py` | Rank batches, save decisions and enqueue retained items |
| `scheduler/pipelines/pipeline.py` | Shared execution protocol and callbacks from engine |
| `scheduler/pipelines/dedup.py` | Execute final grouping and retain originals on failure |
| `scheduler/pipelines/replay.py` | Analyze stored pages, drain retries and return replay counts |
| `scheduler/workers/` | Execute stages, persist their results and update stage statistics |
| `scheduler/reporting.py` | Read RunState to build the CLI report |
| `scheduler/stop_conds.py` | Evaluate run stopping conditions |
| `urls/` | URL identity, raw links and canonicalization |
| `pioneer/` | Filter, buffer and rank candidate URLs |
| `seeds/` | Read initial sources and expand them through platform search or verified proposals |
| `goals/` | Define goals and extraction specifications, enhance goals and apply inferred fields |
| `browser/` | Manage Playwright browser lifetimes and load, merge and identify saved sessions |
| `digest/` | Fetch pages and extract text and metadata |
| `discovery/` | Discover candidates and pagination through adapters or ordinary links |
| `platforms/` | Platform recognition, parsing, rendering and session requirements |
| `analysis/` | Classify pages and extract fields with source evidence |
| `dedup/` | Group equivalent relevant analyses and describe their shared topic without fusing source fields |
| `llm/` | Provider calls, retries, JSON parsing and shared token accounting |
| `runtime/tracking.py` | Update RunState, join page verdicts, provide ranking feedback and define source retirement rules |
| `runtime/task.py` | Task lifecycle records |
| `runtime/state.py` | Own run limits, counters, page/source history and seed expansion metadata |
| `runtime/events.py` | Persist crawl events |
| `persist/storage.py` | Storage implementation using SQLite and raw files |
| `persist/read.py` | Open existing databases read-only and load stored results |
| `persist/queries.py` | Share result queries and dedup input mapping across readers |
| `scheduler/workers/persist.py` | Coordinate page file writes and database queuing through Storage |
| `util/dates.py` | Parse event dates and assign result groups |
| `ui/dashboard/serve.py` | Loopback HTTP server, API routes and static file delivery |
| `ui/dashboard/reader.py` | Read-only run queries, snapshot validation and JSON response fields |
| `ui/dashboard/static/` | Browser entry point, JavaScript modules and styles |

Workers are concrete classes with different input and output types, not interchangeable
pipeline steps. They do not receive the engine. Analysis and ranking workers update
state through Tracker. CrawlPipeline owns module calls and task handles. PagePipeline
owns page ordering, candidate admission and cross-stage tracking; RankingWorker applies batches.
CrawlPipeline, PagePipeline, DedupPipeline and ReplayPipeline explicitly implement `Pipeline[Input, Output]`,
with `run(input, context)` and `aclose()`.
PipelineContext carries supervision,
settlement, admission and checkpoint callbacks. Task metadata and events travel in
the pipeline input. Workers use the existing
Fetcher, Extractor and Ranker protocols, and the concrete Analyzer and Harvester stages.

The pipeline factory assembles crawl, replay and dedup pipelines and their workers.
All three builders return a Pipeline. The generic Engine factory creates an Engine,
binds the supplied pipeline, and returns it for `engine.run(input)`. It has no
business-specific branches. CLI commands create their pipeline, pass it to
`create_engine`, then call `run`. The pipeline factory creates shared crawl state,
frontier and budget; the monitor factory uses those same instances through public
properties. Commands do not construct buffers or concrete monitors. Source selection and seed-file parsing stay in `seeds.sources`.
CrawlPipeline retains Checkpointer binding and restoration; Engine receives its save
callback and controls checkpoint timing and shutdown.
CLI commands pass settings and feature switches rather than constructing LLM components.
The pipeline factory assembles SeedSearch and SeedProposer with one seeds-stage client
and the shared token budget. SeedExpander chooses searched posts first and falls back
to verified proposals only when search returns no usable posts. A partial search
result is not topped up with proposals.
SeedSearch owns query generation, platform selection, filtering, allocation and the
search fetcher's lifetime. Session warnings apply only to selected platforms.
Platform adapters build search URLs and parse results. SeedProposer owns proposal
parsing and verification through the supplied probe; it defines Expansion and SeedProbe.

```mermaid
flowchart LR
    factory["scheduler factory"] --> search["seeds/search.py · SeedSearch"]
    factory --> proposals["seeds/proposals.py · SeedProposer"]
    crawl["CrawlPipeline"] --> expander["seeds/expander.py · SeedExpander"]
    expander -->|search first| search
    expander -->|no usable posts| proposals
    proposals -->|probe| page["PagePipeline"]
```
PagePipeline provides verification using the same FetchWorker, PersistWorker
and DiscoveryWorker as crawling. It obeys robots rules and cooldowns, saves HTML
and payloads, and discovers candidates without publishing an unextracted Page row.
`create_crawl(..., fetcher=stub)` overrides a component.
`create_crawl(..., ranker=stub)` supplies the ranker used by RankingWorker.

## Run configuration

[Settings](../src/crawlme/config/settings.py) defines the defaults and scope of each field.
The environment reader, preset writer and checkpoint writer derive their field sets
from these annotations. Unmarked fields stay local to the settings instance.

| Annotation | Read from shell or `.env` | Save in preset | Save in checkpoint | Example |
|---|---|---|---|---|
| `EnvOnly` | Yes | No | No | `llm_api_key` |
| `TaskOption` | No | Yes | Yes | `max_pages` |
| `RuntimeOption` | Yes | No | Yes | `llm_model` |
| `SharedOption` | Yes | Yes | Yes | `log_level` |

For a new task, the CLI overlays explicit arguments on the preset before constructing
`Settings`. The shell, then `.env`, then built-in defaults supply missing values.
Loading a preset leaves both the process environment and `.env` unchanged.

`--save-preset` saves all preset fields after resolving seed inputs and session paths.
`crawl preset save NAME --from-task TASK_ID` selects the same fields from the latest
compatible checkpoint. Only resume restores execution state, including the frontier
and budget usage.

## Crawl lifecycle

1. The CLI applies flags, validates dependencies and session settings, and creates
   a goal, task, crawl pipeline and shared `TokenBudget`.
2. `GoalEnhancer` derives the goal statement, fields and optional publication
   cutoff. An explicit `--since` overrides the inferred cutoff.
3. Optional seed expansion searches platforms inferred from seeds, or those selected
   by `--platform` when seeds are absent. Seeds take precedence over conflicting
   platform flags, with a warning. `EXPAND_SEEDS_COUNT` sets the total target;
   unique eligible search results share it proportionally across queries. If search
   returns no usable posts, SeedExpander proposes source URLs and verifies that
   fetched pages yield candidates. Without seeds, proposals are restricted to the
   selected platforms. Accepted expansion seeds receive a smaller share of candidate rotation.
4. Seeds are canonicalized, filtered and queued at priority `1.0`, depth `0`.
5. CrawlPipeline runs `fetch_pump` and `rank_pump` concurrently. Engine enforces admission
   and stopping decisions supplied by StopMonitor. The monitor reads queues, limits,
   progress and token usage from their owners.
6. On normal completion, the scheduler settles page tasks and analysis retries, then
   optionally groups results and closes resources. Ctrl+C cancels active work without
   draining or grouping. Stage boundaries and a periodic timer save recovery checkpoints.

Without LLM configuration, enhancement and analysis are absent and candidates are
queued without LLM ranking. Deterministic URL filtering still runs.

### Fetching and discovery

For a discovered candidate, ranking precedes dispatch, fetching and analysis.
Seeds and listing continuation URLs bypass ranking after filtering. Each dispatched
item is fetched, saved as raw HTML, extracted to a `Page`, and persisted before
analysis. The harvester then reads the saved HTML and payloads to discover new
candidate URLs, which return to the unranked buffer through the pre-filter.

- `DispatchingFetcher` chooses Playwright for enabled adapters that require
  rendering and HTTP otherwise. `--fetcher browser` forces Playwright everywhere.
- Playwright starts lazily, shares a browser context and opens a page per fetch.
  Adapters select response payloads to retain and whether to scroll.
- `TrafExtractor` uses trafilatura for text and Markdown, with BeautifulSoup as a
  fallback. Publication dates come from declared metadata, JSON-LD or time tags.
- `Harvester` asks adapters in order. A recognized post is a leaf. A listing
  supplies post candidates and optional pagination. An unclaimed page supplies links.
- Pagination keeps the listing's depth and has a per-listing cap. Discovered posts
  and ordinary links increment depth.
- Pre-filtering applies URL, scope, depth, duplication, robots and publication rules
  before candidates enter the unranked buffer. Seeds bypass some traversal filters.

| Adapter | Recognition and content |
|---|---|
| Instagram | Host-based, requiring a session and rendering. Listing payloads provide captions and timestamps, with DOM fallback |
| Reddit | Host and rendered markup. Public seed URLs can be fetched without login. Platform search requires a session |
| RSS/Atom | Document root. Entries provide content, links and publication dates. Requires `feedparser` |

Adapters parse saved inputs and perform no network requests.

The extractor asks the first URL-matching adapter for attributed passages through
`extract_sources(FetchResult)`. Reddit keeps listing cards, post bodies and individual
comments with their original permalink, author and publication time. Nested replies
are separate passages. When no passages are available, `extract_text(FetchResult)`
provides page text. Instagram matches the requested post in captured payloads or inline
JSON and merges its caption with distinct carousel captions. Missing adapter text falls
back to generic HTML extraction. This reads fetched data, not `Candidate.text` from ranking.
The selected text is saved in `Page.plain_text` and `markdown`. Adapter text records
its platform in `metadata.text_source`. Analysis still applies its character limit.
`Page.sources` retains passage text and attribution, persisted inside page metadata.

### Browser sessions

`crawl run` resolves session requirements from seed URLs and active search platforms.
When the configured path list is empty, the CLI looks under `.crawlme/` for the
default files of platforms requiring login. Explicit paths replace the entire list.
`BrowserSession.prepare()` loads the files once and checks the required domains
for a cookie that has not expired or a nonempty localStorage entry. A site can still
reject the login. Search and page fetching share the merged browser state.

Checkpoints store session paths. `crawl resume` reloads those files or the list
provided with `--session`. It skips seed expansion and does not infer requirements
from queued URLs.

When a page triggers a run-wide refusal, `Harvest` carries the adapter name to
`Tracker`. `Progress` records the first refusal and its platform. The CLI matches
that platform’s domain to the original files. The report receives matching paths
and a flag indicating whether a file contains other domains. It suggests
`--force` only for a single matching file dedicated to that domain.

### Adding a platform

1. Implement `FeedAdapter` and register it in `ADAPTERS` in
   [platforms/__init__.py](../src/crawlme/platforms/__init__.py). The first matching adapter wins.
2. Add its platform ID, label and installation extras to
   [platforms/meta.json](../src/crawlme/platforms/meta.json). For saved logins,
   set `session.filename` and list the operations requiring login in
   `session.required_for` (`fetch`, `search` or both). The wizard reads this metadata. New dependency groups also need a label in `ui/install.py` (`COMPONENTS`).
3. For platform search, implement `SearchAdapter` and register it in `FEEDS`.
   The current login command also looks up `FEEDS` and opens `https://www.<DOMAIN>/`.
   A fetch-only platform with login, a different login URL or multiple unrelated
   login domains would require changes to that lookup.

### Ranking and analysis

`RoundRobinBuffer` rotates candidate batches between seeds. `LLMRanker` uses the
enhanced goal, requested fields, candidate text and previous analysis results.
It splits calls by candidate count and text size. Truncated batches are subdivided.
Omitted candidates receive neutral priority. Unrecoverable errors propagate to
CrawlPipeline through supervised work. Engine freezes checkpoint writes before
canceling active work; CrawlPipeline cancels remaining tasks and records failure.
Unexpected page-task exceptions also stop the run and produce a FAILED task.
Checkpoint recovery creates a new run owner from saved state; see the
[Engine execution](engine.md). `--recall` retains rejected candidates at low priority.

`Analyzer` requests a page relevance verdict and an `items` array. Each item is
an independently useful answer to the goal, with a summary, score, source quotes,
tags, declared fields and optional dates. The page itself may be the single item.
Irrelevant pages return an empty items array and a short rejection reason in `summary`.
Attributed passages receive request-local string references. Each item cites its
supporting passages; unknown, duplicate or unsupported references are rejected.
Quotes and extracted fields are checked against the cited passage text visible to
the model. Valid references are resolved to original URLs, authors and publication
times in `ResultItem.sources`, stored in `result_items.sources_json` and passed to
dedup. A passage author may quote several independent reports, so a shared source
reference does not establish one answer identity. That distinction remains a semantic
judgement by the model.
Analyzer distinguishes coherent source content from aggregated entries using the
content and goal. A coherent source entry stays one item with its details and
conditions. Aggregated entries are split when they independently answer the goal.
Page URLs, publishers, names and paragraph boundaries do not determine item count.
Fields, evidence and dates remain attached to the source entry they describe.
Each field contains a value and a verbatim evidence span.
The parser normalizes whitespace and checks evidence against `plain_text`. This
does not independently verify the value. Fields without matching evidence are omitted.
Failed analyses enter a retry queue with a limit on attempts per page. Successful
results reach the scheduler through a sink, including successes from delayed retries.

`result_items` stores application-assigned IDs linked to their parent analysis.
Parent and item writes are atomic. A null `page_analyses.item_count` denotes a legacy
single-result record; zero denotes a new analysis with no items. Readers select the
latest page analysis before expanding its items, so an empty replay supersedes old
results. Legacy analyses remain single rows until replayed. Relevant-page limits
and source-retirement votes remain page-based; reports count items separately.

`AnalysisWorker` limits initial calls and checks the result target after acquiring
its slot. AnalysisWorker owns the retry queue; PagePipeline owns its preparation, retry
startup, draining and shutdown. CrawlPipeline coordinates PagePipeline lifecycle.

Analysis feeds relevant-page summaries back to ranking. It does not nominate links
or bypass the harvester. Platform posts are leaves in the current traversal.

### Event dates

Publication time controls `--since` and source retirement. Known old candidates are
filtered before ranking. If the date becomes available only after fetching, the same
cutoff skips analysis while preserving the page and link discovery. Unknown dates
remain eligible. Event dates describe what a page announces and affect result grouping only.

Goal Enhancer independently sets `time_policy` to describe the relevant validity
window, or null for timeless/uncertain goals. This does not require a user-requested
date field. Analyzer returns separate `time` endpoints for each item with source evidence in the
same call, with publication date supplied as extraction context. Analyzer does not
classify temporal status; inspect and the dashboard compare the extracted dates
with the current UTC date.
Evidence must match source text after whitespace and Unicode compatibility
normalization. Expanded endpoints may be supported by a compressed source range;
unsupported, ambiguous or inverted dates remain unknown. Legacy goals
can still use `extraction_spec.time_field`. The parser
reads ISO dates and English month names. Explicit years take precedence. Omitted
years are resolved near publication, or against the current year when publication
is unknown. Relative phrases are not resolved.

`group_of()` assigns `undated`, `over`, `open` or `later`. An end date before today
is `over`. A start after today is always `later`. The UI labels are Past, Upcoming,
Ongoing and Validity unknown. A past start without an end does not establish
ongoing validity. Topic relevance remains separate from expiry. All temporal states are visible
initially; the dashboard filters them only when the reader selects a filter.
Inspect and the dashboard first select the latest analysis for each goal and URL
(by analysis time, then insertion order for ties). Older replay revisions remain
in storage but cannot override the current dates or verdict.
Dashboard and inspect apply `during` as a future-start cutoff,
not a change of status. Dashboard hides time controls for non-temporal goals.

Public types are exported from package entry points, including `runtime.RunState`,
`runtime.Tracker`, `persist.Lock`, `persist.Results`, `scheduler.Engine`, and
`llm.Client`, `llm.LLMResponse` and `llm.TokenBudget`. Analyzer, Harvester and Frontier are
concrete classes exported by `analysis`, `discovery` and `pioneer`; each has one
implementation. Class implementations inherit their protocols explicitly; platform
adapters implement `FeedAdapter` as modules.

## State and concurrency

The scheduler connects stage outputs to shared services. These are coordination
and data dependencies, rather than additional steps in the candidate path above.

```mermaid
flowchart LR
    ranker[LLMRanker] --> clients["llm/Client<br>provider calls and retries"]
    analyzer[Analyzer] --> clients
    clients --> budget["Shared TokenBudget<br>usage by stage"]

    analyzer -->|successful analysis, including retries| sink["AnalysisWorker.apply"]
    sink --> tracker[Tracker]
    tracker -->|update| state["RunState<br>limits, counters, page/source history, ranking feedback"]
    state -->|batch feedback snapshot via tracker and RankingWorker| ranker
    budget -->|recorded usage| monitor
    frontier[Frontier] -->|queue counts| monitor
    budget -. decorated mutations .-> notify["util.observer<br>instance subscriptions"]
    frontier -. decorated mutations .-> notify
    state -. decorated mutations .-> notify
    monitor -->|subscribe to selected values| notify
    notify -->|notifications| monitor
    state -->|progress and limits| monitor[StopMonitor]
    monitor --> policies["stop_conds<br>pure run stopping checks"]
    monitor -->|stop reasons| control["Engine<br>stop dispatch and settle work"]
    retirement["runtime.tracking<br>source policy"] -->|PagePipeline applies| frontier

    ranker -->|decisions via RankingWorker| storage["persist/storage.py · Storage"]
    sink -->|analyses| storage
    scheduler["PagePipeline"] -->|links and page events| storage
    engine["Engine"] -->|checkpoint callback| pipeline["CrawlPipeline"]
    pipeline -->|save / restore| cp["Checkpointer"] -->|snapshots| storage
    engine -->|execution controls| pipeline
    pipeline --> dedup["DedupPipeline"]
    scheduler --> persistence[PersistWorker]
    persistence -->|pages| storage
    persistence -->|HTML and payload bytes| raw["raw/ files"]
    state -->|read only| report["reporting.summary"]
    budget -->|token count via CrawlPipeline| report
```

CrawlPipeline exposes `run_state`. `RunState` owns run-wide data:

- `Limits` holds immutable run budgets and goal constraints.
- `Progress` holds runtime-owned counters used by stopping policies. TokenBudget owns token usage.
- `Stats` holds reporting statistics.
- `page_states` holds unfinished pages and their execution progress.
- `seeds` holds per-source counters, retirement history and pagination counts.
- `pages`, `page_contexts` and `relevant_pages` hold page associations and ranking feedback.
- Seed expansion metadata records proposed and rejected sources.

Startup reset clears execution history and counters while preserving prepared seed
URLs, proposal metadata and recorded pre-run token usage. It retains the RunState
object's identity. Resume restores checkpoint data after this initialization.

`Tracker` holds only a reference to RunState and updates it synchronously on the
event loop. AnalysisWorker applies initial and retried results, then notifies PagePipeline
to check source keys with `why_retire` and retire queued work through Frontier.
Reporting reads RunState directly. RankingWorker receives
a snapshot of recent relevant pages and the current batch's source contexts, so
later analysis updates affect later batches.

Frontier owns queue internals, CrawlPipeline owns pump and page task handles, and TokenBudget owns token
accounting. These resources are not duplicated in RunState. The single-page path
passes `FrontierItem`, `FetchedPage`, `Page` and `Harvest` between stages. Delayed
analysis results join run-wide records by page identity.

`PageBook` joins each page's seed, listing status and analysis verdict. These may
arrive in different orders because analysis can retry. A completed non-listing
record contributes one relevance vote to its seed. PagePipeline retains page records and
contexts while page tasks, analysis retries or waiting/active ranking batches need
them, then releases them. PagePipeline observes Frontier context-key changes to
release completed ranking inputs without a cleanup call from CrawlPipeline. Dispatched
PageState records protect pages that have not started yet. Bounded relevant-page summaries
remain separate.

The frontier owns both the scored queue and unranked buffer. CrawlPipeline waits for ranking
through `wait_for_ranking` and signals changes through `wake_ranker`. Queue counts
are public, and the buffer stays private. Scored work is gated
by domain budgets and cooldowns. Ranking in progress and cooling items count as
remaining work, so an empty immediate pop does not imply a drained frontier.

`Buffer.has_seen` queries recorded history, including drained, evicted and
capacity-rejected candidates. `Frontier.has_seen` combines that history
with visited and queued URLs. `Frontier.contains` covers settled outcomes
and scored work, including cooling and fetching URLs; it excludes buffer history.
Frontier visited keys record settled outcomes; duplicate outcome delivery does not
charge budgets twice. Queue membership includes waiting, cooling and in-flight URLs.
These histories prevent repeat admission and grow with distinct URLs. Retirement
blocks late ranking results as well as new candidates. Snapshots retain retired
sources and unfinished ranking batches; restored batches return to waiting.

Frontier owns the domain limit and completed-page counts. Both prefilter admission
and queue dispatch use `Frontier.domain_exhausted`. The prefilter context keeps a
live callback to this policy instead of copying counters and reading a second limit
from Goal. Its deduplication sets remain snapshots. `get_prefilter_context` accepts
only `allow_fetch` and `allowed_domains` as explicit keyword arguments. A zero domain
limit disables the cap. Failed outcomes do not spend it, and in-flight work does not
reserve capacity.

PagePipeline bounds the combined fetch, extraction and persistence work with page slots.
FetchWorker also bounds network fetching. Analysis has separate slots and does not
hold a page slot. Dispatch counts in-flight pages against the page budget. The result
target and other run limits are checked through an engine callback after acquiring
an analysis slot; already-running calls may overshoot the target.
Blocking extraction runs in worker threads. Digest operations using libxml2 share
`LXML_LOCK`. Extraction timeouts bound the await, not the lifetime of a running thread.

## Stopping and checkpoints

`RunState.progress` holds only run-owned counters. The monitor factory creates StopMonitor
with RunState, Frontier and TokenBudget. Monitor reads queue counts and token usage
directly from their owners and passes numbers alongside Progress and Limits to
`check_stop()`. RunState does not bind owners or proxy their counts.

Mutation methods carry only `@notify`. RunState, Frontier and TokenBudget do
not bind listeners, store callbacks or select watched values. StopMonitor subscribes
to those values through `util.subscribe()`. The notification tool compares them
before and after a method, including partial mutations before an exception or
cancellation, and invokes the callback synchronously.

Monitor owns its revision and Event. It waits for notifications and deadlines,
then reevaluates stopping policies. Ordinary progress does not wake Engine. Engine
waits for a stop result or pipeline completion. Revisions preserve updates between
checking conditions and starting the wait. Subscriptions are isolated by object
identity, hold weak references to owners and bound callback receivers, and are
removed when Engine closes Monitor.

Monitor also supervises settlement. Pages may finish after fetch exhaustion or meeting
the result target. Token/time exhaustion, platform refusal and fatal errors cancel
remaining page work. Analysis retries may run after fetch exhaustion, but stop on the
result target or a hard limit. Page and retry settlement share a deadline.
Admission checks guard newly dispatched work and newly acquired analysis slots.
Fetch dispatch retains its scheduling poll. Checkpoint intervals, domain cooldowns and
ranking batch timers remain separate scheduling concerns.

Task lifecycle has one owner, CrawlPipeline, and one value, `Task.state`.
`task.stopping_reason` records the stop decision for reporting; policy does not read it.
Ctrl+C cancels the run directly and records `INTERRUPTED` with `USER_REQUESTED`.
There is no separate programmatic stop interface.

| Reason | Trigger |
|---|---|
| `BUDGET_PAGES`, `BUDGET_TOKENS`, `BUDGET_TIME` | A run budget is exhausted |
| `MAX_RELEVANT` | The relevant-result target is met |
| `FRONTIER_DRAINED` | No queued, buffered, scoring or in-flight work remains |
| `DOMAIN_BUDGET` | A drained run refused candidates at a domain ceiling |
| `RATE_LIMITED`, `LOGIN_REQUIRED` | An adapter reports a run-level refusal |
| `ADAPTER_EMPTY` | A drained run read at least three listings and all yielded no candidates |
| `FATAL` | A component reports an unrecoverable error |

The policy in `runtime.tracking` retires sources after fewer than two relevant results in a full
20-page window, or five consecutive dated pages older than `since`. Listings do
not vote on relevance. Undated pages neither advance nor reset the age streak.
Retirement removes that seed's pending candidates. `--recall` disables retirement.

`crawl resume <task-id>` starts a new scheduler in the original run directory.
Checkpoints contain the goal, non-secret settings, frontier, source history, counters,
token usage, incomplete page stages and analysis retries. Page text stays in the
existing page rows. Resume does not enhance the goal or expand seeds again. It restores
elapsed execution time, excluding time spent stopped. Credentials come from the
current environment; an OS file lock excludes another crawl owner for the same run.

The scheduler saves an initial checkpoint before dispatch, after page stages and
ranking batches, and every two seconds. Results enter the writer queue before their
checkpoint. Recovery reads only committed snapshots; a failed write prevents a new
checkpoint from being committed. Work newer than the snapshot can repeat. Stable
analysis and result-item IDs replace repeated outputs for the same task and URL.
This does not guarantee exactly-once requests or billing. Usage not present in the
checkpoint cannot be reconstructed from an interrupted provider request.

Ctrl+C cancels page, ranking and retry tasks immediately, then closes local resources.
It does not wait for model responses or run dedup. The task becomes `INTERRUPTED`;
a hard-killed task can still say `RUNNING`, but the OS releases its lock. A second
Ctrl+C exits immediately. Recovery does not depend on a final checkpoint during exit.

The factory assembles `Checkpointer` with explicit dependencies. Each participant
inherits `Checkpointable` and implements `dump()` and `restore()`. The analyzer's
goal is bound before startup and recovery. `RunState` holds the `page_states`
dictionary of typed `PageState` records alongside counters, source history and
PageBook. PagePipeline registers and updates each page’s execution progress; Tracker
updates statistics and history. PagePipeline does not implement `Checkpointable`.
RunState saves and restores its page records with the rest of its state. Frontier
saves its queue and buffer. Checkpoints store page progress at `state.page_states`,
using the PageState field names directly.
Snapshots carry format version 2. CLI resume and Checkpointer reject missing or
different versions before reading recovery state. No older formats are converted.

Engine owns checkpoint timing and execution controls. CrawlPipeline owns recovery and crawl task records. Checkpointer
captures component state before awaiting, removes page text from snapshots, restores
it from stored page rows and serializes writes. CrawlPipeline emits the saved event only
after persistence succeeds.

```mermaid
flowchart LR
  subgraph Process["Running process"]
    CLI["CLI"] --> EF["Engine factory"]
    EF --> Engine
    CLI --> Factory["Pipeline factory"]
    Factory --> CP["Checkpointer"]
    Engine["Engine · execution and checkpoint timing"] -->|save callback| Pipeline["CrawlPipeline"]
    Pipeline -->|save / restore| CP
    CP -->|dump / restore| States["frontier · runtime · analysis<br/>budget · robots"]
    CP -->|save_checkpoint / flush| Writer["SQLite writer"]
  end
  Writer -->|commit| DB[("Run database")]
  DB -->|page text| CP
  subgraph New["Recovery process"]
    Resume["crawl resume"] --> Restored["factory + engine + Checkpointer"]
  end
  DB -->|checkpoint| Resume
```

## Persistence and inspection

Task records are stored in `tasks`, and goal definitions in `goals`.

At run completion, the scheduler settles pending Analyzer retries independently
of dedup. Page limits and frontier exhaustion allow already-fetched pages to finish
analysis. Token/time limits, the result target, user stop and run failures cancel
remaining retries. Page and analysis settlement share one 120-second
shutdown deadline. Analysis closes before
optional grouping, so grouping sees a stable set of results.
When dedup is enabled, the scheduler passes relevant items and source evidence to `dedup/grouper.py`.
The grouper sorts inputs by item ID and gives them request-local string references
(`"1"`, `"2"`, ...). The model receives these references instead of storage IDs and
returns duplicate `groups` plus explicit `singletons`. Each duplicate group must
have at least two members. Every input reference must appear exactly once across
both arrays. Duplicate, unknown or missing references invalidate the response and
are reported separately. Only a validated response is mapped back to storage IDs;
singletons reuse their original summaries. The input fingerprint still covers the
original rows and IDs.
The client currently requests JSON mode, not a server-enforced schema. The configured
DeepSeek Chat Completions API documents `text` and `json_object` response formats;
local validation enforces the grouping contract. See the
[provider reference](https://api-docs.deepseek.com/api/create-chat-completion/).
Malformed JSON, schema errors and invalid members trigger at most one correction
request, with the original inputs, failed response and validation feedback. Each
request obeys the token budget and input-size limit. Failed responses are recorded
in the run log without printing their full content to the terminal. Truncated
output is rejected without a correction request. A second invalid response leaves
existing results unchanged. Inputs
over the configured character limit are not submitted. Failure preserves original
results. Grouping decisions do not affect source retirement or crawl stop conditions.

Storage atomically publishes `dedup_snapshots` (input fingerprint and model),
`dedup_groups` (overview), and `dedup_group_members` (item IDs). Original
analyses remain intact. Legacy groups whose members are whole page analyses are
not read. The dashboard reads the latest matching snapshot. A replay
that changes the inputs invalidates it. Replay regroups the selected goal after analysis unless `--dedup off` is set.
`crawl dedup <task-id> --goal <goal-id>` regenerates groups from stored analyses.
Semantic grouping remains open (reviewed 2026-10-06). Model responses can still
merge distinct items, different editions or partially overlapping records despite
the shared-identity rules. The correction attempt validates JSON and member IDs;
it does not validate semantic equivalence. Evaluate explicit identity evidence and
per-member support before treating a successful grouping as semantically verified.

Both automatic and standalone dedup use DedupPipeline for reading inputs, grouping
and publishing results. The shared factory builds Grouper and injects storage,
the token budget and the error handler.
Storage and the dashboard share the input query and row mapping in `persist/queries.py`,
so snapshot validation uses the same evidence as grouping. Analyses join their exact
page version by `page_id`.
Each multi-source card shows an overview, a classification badge, and source
cards with their original fields and dates. Search and field filters can match any
member without hiding other members. Date filters use open if any member is open,
otherwise undated if any is undated, otherwise later if any starts later, and over
only when all members are over. Conflicting dates are not collapsed for end-date
sorting. The overview must acknowledge material disagreements rather than resolve
them. Grouping is model judgment, not a guarantee of semantic equivalence.

The CLI flag `--dedup on/off` defaults to `on`. Reasoning effort is independently
configured with `LLM_DEDUP_REASONING_EFFORT=off`. Model, credentials and token budget
are shared with the other stages. Grouping consumes the remaining budget, so a run
that has exhausted it retains original results. Final reports bypass verbosity
filters for the run file and include dedup's token usage.

Each run has its own directory:

```text
results/<timestamp>/
  db/crawl.db
  raw/<url_key>/<fetch_id>.html
  raw/<url_key>/<fetch_id>.payload.<index>
  log
```

SQLite stores `goals`, `tasks`, `pages`, `url_candidates`, `rank_decisions`,
`page_analyses`, `result_items`, `dedup_snapshots`, `dedup_groups`,
`dedup_group_members`, `checkpoints`, `events`, `errors`, and `robots_cache`.
Most writes use an async queue.
Grouping snapshots use an explicit transaction. Reads use the connection directly.
Events provide an audit trail. Checkpoints restore the frontier.

PagePipeline invokes PersistWorker before and after extraction. The worker calls Storage
to retain HTML before extraction, then saves payloads, attaches their paths to the
Page and queues the Page record. File writes run in threads. Database writes are
queued on the event loop. A failed payload write is logged and omitted from the
saved paths. Storage owns paths and the underlying file and database operations.

`crawl inspect` displays stored results and exports JSON or CSV. It loads results
through `persist/read.py` in a worker thread using a read-only transaction, without
schema setup, a write queue or a run log handler. Run lookup also opens databases
read-only. The dashboard uses the same read-only connection helper and filters
results in the browser.

`crawl replay` uses Engine and ReplayPipeline to analyze stored page text without
refetching. With `--reextract`, it first extracts saved HTML again, preserves page IDs,
and re-analyzes even when an earlier analysis exists. Missing saved HTML is an error.
ReplayPipeline reuses AnalysisWorker for concurrency,
error policy, retries and publishing, then calls DedupPipeline with the same token budget.
CLI commands use one report formatter, which renders the available statistics, and
return report text and an exit code. The shared dispatcher closes
LLM clients, prints and persists reports, and applies exit codes. Resume passes
recovery input to the same CrawlPipeline. Run lookup and stored-model decoding live in
`persist.read`, shared by the commands.
It skips matching `(url_key, goal_id, spec_version, model)` analyses
unless forced. A new goal prompt creates or reuses its content-derived goal ID.
After editing analyzer instructions, use `--force` to reanalyze existing results.
After changing extraction, use `--reextract` to apply it to the saved corpus.
Storage includes a targeted migration for `time_policy`, but no general migration
scheme that guarantees compatibility across versions.

## Dashboard

Run `./bin/dashboard` from the checkout. The loopback server checks the
current interpreter and the project's `.venv` before loading the results UI.
If neither can load the application, the standard-library setup server uses the same
`index.html` as the full application. Its only write endpoint, `POST /api/setup`, requires the local
origin and a per-server token. It accepts no arguments. `bootstrap.py` runs the
shared installer in a subprocess and keeps the latest 200 lines in memory.
The page polls `GET /api/setup` during installation. Once the project interpreter
can load the dashboard, it takes over the same port and serves the results UI.

The results server exposes only
`ui/dashboard/static/` as files. The browser loads native ES modules without a build step.
`reader.py` reads each selected goal and its dedup snapshot in a single SQLite
transaction. The API paths and response fields are independent of the static file layout.

- `js/app.js` registers page initializers with `js/navigation.js`. The drawer links use
  hash routes such as `#/dashboard` and `#/settings/model`. Each route matches a
  `data-page` value in `index.html`. Navigation initializes each page on its first
  visit, keeps its DOM mounted and restores its scroll position on return.
- `js/dashboard.js` owns the selected run, cancels superseded requests and applies filter changes.
- `js/api.js` owns the HTTP paths, timeout and response handling.
- `js/results.js` derives groups, filter counts, visible rows and totals without accessing the DOM.
- `js/runs.js`, `js/filters.js` and `js/cards.js` render the run picker, filters and result cards.
  The picker and filters report changes to the entry point.
- `js/comparison.js` owns baseline requests and the comparison dialog. It publishes the
  baseline URLs and the new-only setting to the same update function as the filters.
- `js/select.js` enhances native selects. `js/format.js` handles shared text and date formatting.

Load `css/base.css` first for theme values and layout, then the component styles.
`css/mobile.css` comes last so narrow screens can override component defaults.
