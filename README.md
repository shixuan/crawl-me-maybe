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

## Quick start

**Run the full setup wizard** from the project folder with Python 3.10 or later.

```bash
python3 scripts/wizard.py
```

Choose your provider and model, then paste your API key. The wizard saves them in `.env` and installs dependencies. This example only needs web pages, so you can skip **Optional sources**.

**Activate the environment and crawl one page** to extract Python list methods and their descriptions (macOS or Linux).

```bash
source .venv/bin/activate
crawl run "Find Python list methods and describe each one" \
  --seeds https://docs.python.org/3/tutorial/datastructures.html --page-budget 1
```

**View the results.** Once the crawl finishes, start the dashboard.

```bash
python dashboard/serve.py
```

Open [the dashboard](http://127.0.0.1:8765) and select the latest run to see the methods, descriptions and source page.

## Install

Run `python3 scripts/wizard.py` for the full setup. To repeat just one step, use one of these options.

```bash
python3 scripts/wizard.py --model    # Choose a model and save credentials in .env
python3 scripts/wizard.py --env      # Install dependencies and optional sources
python3 scripts/wizard.py --session  # Choose platforms and save browser sessions
```

For manual setup on macOS or Linux, run these commands from the project folder. The last command preserves an existing `.env` file.

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e .
cp -n .env.example .env
```

Set `LLM_MODEL` and `LLM_API_KEY` in `.env`. For a custom endpoint, set `LLM_BASE_URL` as well. Without an API key or endpoint, the crawler can fetch pages but skips model-based search, ranking and extraction.

In Windows PowerShell, run `py scripts/wizard.py` and activate with `.\.venv\Scripts\Activate.ps1`.

## Source examples

| Source | Extra | Session for a seed URL | Session for platform search |
|---|---|---|---|
| Web pages | None | No | — |
| RSS / Atom | `rss` | No | — |
| Reddit | `browser` | No | Required |
| Instagram | `browser` | Required | Required |

Platform search needs a configured model and a positive `EXPAND_SEEDS_COUNT` (default `12`).

### Reddit and Instagram

If you skipped these sources in the wizard, install browser support in your active environment.

```bash
python -m pip install -e '.[browser]'
playwright install chromium
```

**Read a subreddit** directly without a session.

```bash
crawl run "Toronto events this weekend, with the place and date" \
  --seeds https://www.reddit.com/r/askTO/ --page-budget 10
```

**Read an Instagram profile** with a saved login. Replace `ACCOUNT` with the profile name. After logging in, return to the terminal and press Enter while the browser is still open.

```bash
crawl session ./ig-session.json --feed instagram
crawl run "Find upcoming events, with dates and locations" \
  --seeds https://www.instagram.com/ACCOUNT/ --session ./ig-session.json --page-budget 10
```

**Search both platforms** without supplying seed URLs. Keep the Instagram session from above and create a Reddit session. If login fails, follow the [manual browser guide](docs/cdp-session.md).

```bash
crawl session ./reddit-session.json --feed reddit
crawl run "Toronto events this weekend, with the place and date" \
  --platform instagram,reddit --session ./ig-session.json ./reddit-session.json --page-budget 10
```

`--platform` enables seed expansion. With `--seeds`, the seed URLs determine which platforms to search. Adding `--expand-seeds` to the subreddit example enables Reddit search, so include `--session ./reddit-session.json`. A conflicting `--platform` produces a warning.

If search returns no usable posts, the crawler tries model-proposed sources and verifies them. Without seeds, proposals stay on the requested platforms.

### RSS and Atom

Install the `rss` extra if you skipped it in the wizard.

```bash
python -m pip install -e '.[rss]'
crawl run "Rust releases and their new features" --seeds https://blog.rust-lang.org/feed.xml --page-budget 10
```

## View results

The [dashboard](#quick-start) reads `results/` by default. Use `--port` or `--results-dir` to change its port or results directory.

To inspect or export results in the terminal, replace `<task-id>` with the value printed next to `task` at the end of the run.

```bash
crawl inspect <task-id> --during "1 week"
crawl inspect <task-id> --export json
```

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
| `--session` | none | One or more [saved sessions](#using-saved-sessions), merged in order. Sets the domain budget to unlimited unless explicitly set |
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

The checkpoint stores session file paths. Resume reloads those files and skips seed search. If a file moved or expired, refresh it at the saved path or pass the **full replacement list** with `crawl resume <task-id> --session ./ig-session.json ./reddit-session.json`. Relative paths are resolved from your current directory.

Resume keeps the original goal, settings and recorded budgets. Time spent stopped does not count. Work after the last checkpoint may repeat. Submitted LLM requests may still be billed after cancellation. LLM credentials come from the current environment. Older runs without recovery checkpoints cannot resume. A second Ctrl+C exits immediately.

### `crawl dedup <task-id>`

Group stored results without fetching or re-analyzing pages. Use `--goal` to select a replay goal. Refresh the dashboard after grouping.

```bash
crawl dedup <task-id>
crawl dedup <task-id> --goal <goal-id> --max-tokens 30000
```

Use `--result-dir` to select the results directory and `--log-level` to change logging verbosity.

### `crawl session <path>`

Choose any filename. Session files contain login credentials. Keep them private and out of version control.

```bash
crawl session ./reddit-session.json --feed reddit
```

Log in in the browser that opens, then press Enter in the terminal to save. Keep the browser open until `saved ...` appears. Requires a desktop display.

If the browser cannot complete login, see [Export a session through CDP](docs/cdp-session.md).

| Flag | Default | Meaning |
|---|---|---|
| `--feed` | `instagram` | Platform to log into (`instagram` or `reddit`) |
| `--cdp-url` | none | Connect to an external browser; see the CDP guide above |
| `--force` | off | Replace an existing session file |
| `--timeout` | `600` | Login timeout in seconds |

#### Using saved sessions

Pass multiple files after `--session` or repeat the flag. To set defaults, use `BROWSER_STORAGE_STATE` in `.env` with a single path or a JSON list of paths. An explicit `--session` replaces that list.

```dotenv
BROWSER_STORAGE_STATE='["./ig-session.json", "./reddit-session.json"]'
```

The crawler merges files in memory and leaves the originals unchanged. Later files override cookies with the same name, domain, path and partition key, and localStorage entries with the same origin and name.

#### If a session fails

- **Missing platform.** Follow the printed `crawl session` command, then rerun your original command with all required files. The crawler checks cookie and localStorage domains before startup. A matching domain alone cannot prove you are logged in.
- **Missing, invalid or expired file.** Check the path named in the error. Supply a valid file with `--session` or log in again. Use `--force` only if you intend to replace the entire file.
- **Login requested during a crawl.** The report identifies the platform when available. If several files match, or a file also contains other sites, save a separate session and pass it last. A run marked `COMPLETED` needs a new `crawl run`.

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

See [`.env.example`](.env.example) for credentials and model settings. See [Settings](src/crawlme/config.py) for all options. Precedence is defaults → `.env` → environment → CLI.

Set `EXPAND_SEEDS_COUNT` in `.env` to the target number of extra seeds (default `12`, `0` disables expansion). `EXPAND_SEARCH_COUNT` sets the maximum number of search queries (default `3`, positive integer). The same queries are used on each selected platform. Search results share the `EXPAND_SEEDS_COUNT` total in proportion to each query’s unique eligible candidates. Fewer candidates may be returned when results or verified proposals are insufficient.

Set `NO_COLOR=1` to disable terminal logging colors. File logs, JSON and redirected output stay plain.

- Browser and feed support require their optional dependencies. Automatic dispatch falls back to HTTP with a warning if Playwright is absent.
- Platform adapters depend on site markup and responses, which may change. Login or rate-limit refusals during page discovery stop the run. If platform search is refused, seed expansion can still try other sources.
- The analyzer reads a bounded text prefix. Extracted evidence is checked, but relevance and field values remain model judgments.
- Event-date parsing supports explicit English month names and ISO dates. Relative phrases such as “tomorrow” are not resolved.

## License

[MIT](LICENSE).
