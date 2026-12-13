# Crawl me maybe

[![ci](https://github.com/shixuan/crawl-me-maybe/actions/workflows/ci.yml/badge.svg)](https://github.com/shixuan/crawl-me-maybe/actions/workflows/ci.yml)
[![license](https://img.shields.io/badge/license-MIT-750014)](LICENSE)

> Hey, I just met you,
>
> And this is crazy,
>
> But here's my sources,
>
> So crawl me, maybe?

An LLM-powered crawler that turns a plain-language goal into structured results with source evidence. It evaluates pages for relevance, prioritizes promising links, and extracts the fields you ask for across websites and social feeds, with configurable page, token, and time budgets.

Currently supported sources include Instagram, Reddit, websites, and RSS feeds.

## Install

Requires Python 3.10 or later. For guided setup, run `python3 scripts/wizard.py` from this checkout.

For manual setup:

```bash
pip install -e .
```

Optional formats and browser support:

```bash
pip install -e '.[rss,browser]'
playwright install chromium
```

Configure the LLM using [`.env.example`](.env.example). Without an API key or base URL, the crawler fetches pages but skips goal enhancement, LLM ranking and analysis.

## Quick start

**Instagram** requires the `browser` extra and a saved login session:

Create a login session file by using `crawl session`
```bash
crawl session ./ig-session.json --feed instagram
```

```bash
crawl run "merchants giving something away, with the shop, offer and deadline" \
  --seeds "seeds.json" \
  --session ig-session.json \
  --max-relevant 40 --page-budget 150 --since "2 weeks" \
  --ignore-robots
```

**Reddit** requires the `browser` extra.

```bash
crawl run "Toronto events this weekend, with the place and date" \
  --seeds "https://www.reddit.com/r/askTO/" \
  --max-relevant 20 --page-budget 60 \
  --ignore-robots
```

**RSS** requires the `rss` extra.

```bash
crawl run "language features shipped this year, with the version that carries each" \
  --seeds "https://blog.rust-lang.org/feed.xml,https://go.dev/blog/feed.atom" \
  --max-relevant 20
```

**Web pages**

```bash
crawl run "recent funding news for AI startups" \
  --seeds "https://news.ycombinator.com,https://techcrunch.com" \
  --max-relevant 40 --page-budget 200
```

**Start without seeds** by choosing platforms to search. `--platform` enables seed expansion and requires the `browser` extra. Instagram also needs a saved session.

```bash
crawl run "Toronto merchants giving away free samples" \
  --platform instagram,reddit --session ./ig-session.json \
  --since "2 weeks" --page-budget 100
```

With `--seeds`, expansion uses the platforms inferred from those URLs. A conflicting `--platform` is ignored with a warning. Search falls back to verified model-proposed sources if it returns no usable posts; without seeds, those proposals stay on the requested platforms.

**Read results** using the task ID printed by the run:

```bash
crawl inspect <task-id> --during "1 week"
crawl inspect <task-id> --export json
```

Alternatively, you can simply launch the dashboard and manage everything from there:
```bash
python dashboard/serve.py
```

The dashboard opens at `http://127.0.0.1:8765`. Use `--port` or `--results-dir` to change its port or results directory.

## CLI

### `crawl run "<prompt>"`

Name the fields you want in the prompt, such as “shop, offer and deadline”. A page can yield several independent results, each with its own fields, evidence and dates. Equivalent results are grouped automatically. Use `--dedup off` to skip grouping.

| Flag | Default | Meaning |
|---|---|---|
| `--seeds` | none | Comma-separated URLs or a JSON file containing a URL list or `{"seeds": [...], "allowed_domains": [...]}` |
| `--allowed-domains` | none | Comma-separated domain scope overriding the seeds file |
| `--expand-seeds` | off | Search seed platforms for posts, falling back to verified source proposals if no usable posts are found |
| `--platform` | none | Comma-separated search platforms (`instagram,reddit`) for runs without seeds. Enables expansion; supplied seeds take precedence, with a warning on conflict |
| `--depth-limit` | `5` | Maximum candidate depth, starting at `0` for seeds |
| `--since` | none | Publication cutoff, e.g. `"2 weeks"` or `2026-08-01`, overriding any cutoff inferred from the prompt |
| `--draining` | off | Disable the page limit. Other budgets and stop conditions still apply |
| `--fetcher` | per URL | `http` uses HTTP with automatic platform rendering. `browser` renders everything |
| `--session` | none | One or more Playwright storage-state files, merged in order; later files win conflicts. Defaults the domain budget to unlimited |
| `--ignore-robots` | off | Bypass robots.txt rules and requested delays |
| `--max-relevant` | `0` | Relevant-page target before grouping (`0` disables). In-flight analysis may overshoot |
| `--page-budget` | `500` | Maximum pages (`0` means unlimited). A positive value conflicts with `--draining` |
| `--token-budget` | `500000` | Shared LLM token budget |
| `--time-budget` | `3600` | Run duration in seconds, including goal enhancement and seed expansion |
| `--domain-budget` | `50` | Pages per domain (`0` means unlimited) |
| `--recall` | off | Keep LLM-rejected candidates at low priority and disable source retirement. URL filters still apply |
| `--analysis` | `on` | Per-page classification and field extraction (`on` or `off`) |
| `--dedup` | `on` | Group equivalent result items after crawling (`on` or `off`). Requires an LLM |
| `--analyzer-max-chars` | `3000` | Maximum page-text characters sent to the analyzer |
| `--result-dir` | `results` | Parent directory for run output |
| `--log-level` | `INFO` | `DEBUG`, `INFO`, `WARNING`, `ERROR`, `CRITICAL` or `OFF` |

Use `crawl run --help` for all options and aliases.

### `crawl resume <task-id>`

Ctrl+C cancels active work and exits without draining LLM calls or running dedup. Resume from the latest checkpoint with:

```bash
crawl resume <task-id> --result-dir results
```

Resume reloads the session files saved in the checkpoint. To replace the file list, use `crawl resume <task-id> --session ./ig-session.json`.

Resume keeps the original goal, settings and recorded budgets; time spent stopped does not count. Work after the last checkpoint may repeat. Submitted LLM requests may still be billed after cancellation. Credentials come from the current environment. Older runs without recovery checkpoints cannot resume. A second Ctrl+C exits immediately.

### `crawl dedup <task-id>`

Group stored results without fetching or re-analyzing pages. Use `--goal` to select a replay goal. Refresh the dashboard after grouping.

```bash
crawl dedup <task-id>
crawl dedup <task-id> --goal <goal-id> --max-tokens 30000
```

Use `--result-dir` to select the results directory and `--log-level` to change logging verbosity.

To use separate login files together:

```bash
crawl run "<prompt>" --platform instagram,reddit \
  --session ./ig-session.json ./reddit-session.json
```

Files are merged in memory; the originals are unchanged. Repeating `--session` also works. Cookies are matched by name, domain, path and partition key; localStorage entries are matched by origin and name. Later files override matching entries. Every file is read and validated once during run setup, before search or browser startup. An invalid file aborts setup. Checkpoints store only file paths; resuming reloads the session files. `BROWSER_STORAGE_STATE` accepts either a single path or a JSON list of paths.

### `crawl session <path>`

```bash
crawl session ./session.json --feed <platform>
```

Log in in the browser that opens, then press Enter in the terminal to save. Keep the browser open until `saved ...` appears. Requires a desktop display.

If the browser cannot complete login, see [Export a session through CDP](docs/cdp-session.md).

| Flag | Default | Meaning |
|---|---|---|
| `--feed` | `instagram` | Platform to log into (`instagram` or `reddit`) |
| `--cdp-url` | none | Connect to an external browser; see the CDP guide above |
| `--force` | off | Replace an existing session file |
| `--timeout` | `600` | Login timeout in seconds |

### `crawl inspect <task-id>`

Shows the goal, crawl counts and relevant results grouped by event dates.

| Flag | Default | Meaning |
|---|---|---|
| `--goal` | original goal | Select another stored goal's analyses |
| `--during` | none | Exclude results starting beyond this future cutoff, e.g. `"1 week"` or `2026-10-01` |
| `--export` | none | `json` includes extracted fields and evidence. `csv` exports fixed columns |

`--since` filters publication dates during crawling. `--during` filters event dates in results. Past and undated results remain visible. Topic relevance does not imply an event is still active.

Inspect and the dashboard show the latest analysis for each page. Export includes all latest analyses for the selected goal.

### `crawl replay <task-id>`

Analyzes stored page text without fetching pages, then groups equivalent results. Existing matching analyses are skipped unless `--force` is set.

| Flag | Default | Meaning |
|---|---|---|
| `--prompt` | original prompt | Analyze under another goal |
| `--limit` | all pages | Maximum pages to analyze |
| `--max-tokens` | unlimited | Shared analysis and grouping token budget |
| `--dedup` | `on` | Group results after replay (`on` or `off`) |
| `--analyzer-max-chars` | `3000` | Maximum page-text characters per analysis |
| `--force` | off | Re-analyze pages even when matching analyses exist |
| `--reextract` | off | Re-extract saved HTML and re-analyze it, preserving page IDs; requires saved HTML |
| `--log-level` | `INFO` | Logging level |

## How it works

```mermaid
flowchart LR
    candidates[Discovered candidate URLs] --> filter[URL filters]
    filter --> buffer[Unranked buffer]
    buffer --> rank[LLM ranking]
    rank -->|kept| queue[Priority queue]
    queue --> fetch[Fetch and extract]
    fetch --> analyze[Analyze current page]
    analyze --> results[Results with evidence]
    analyze --> harvest[Discover URLs on current page]
    harvest -. next candidates .-> candidates
```

Results and checkpoints are saved under `results/<timestamp>/`.

See [Architecture](docs/arch.md) for component boundaries and [Changelog](docs/CHANGELOG.md) for releases.

## Configuration and limitations

Copy [`.env.example`](.env.example) to `.env` for credentials and model settings. See [Settings](src/crawlme/config.py) for all options. Precedence is defaults → `.env` → environment → CLI.

Set `EXPAND_SEEDS_COUNT` in `.env` to the target number of extra seeds (default `12`, `0` disables expansion). `EXPAND_SEARCH_COUNT` sets the maximum number of search queries (default `3`, positive integer). The same queries are used on each selected platform. Search results share the `EXPAND_SEEDS_COUNT` total in proportion to each query’s unique eligible candidates. Fewer candidates may be returned when results or verified proposals are insufficient.

Set `NO_COLOR=1` to disable terminal logging colors. File logs, JSON and redirected output stay plain.

- Browser and feed support require their optional dependencies. Automatic dispatch falls back to HTTP with a warning if Playwright is absent.
- Platform adapters depend on site markup and responses, which may change. Login or rate-limit refusals stop the run.
- The analyzer reads a bounded text prefix. Extracted evidence is checked, but relevance and field values remain model judgments.
- Event-date parsing supports explicit English month names and ISO dates. Relative phrases such as “tomorrow” are not resolved.

## License

[MIT](LICENSE).
