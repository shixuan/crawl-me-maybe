# Crawl me maybe CLI

Prefer a browser? Open the [dashboard](../README.md#quick-start).

## Quick start

**Run the full setup wizard** from the project folder with Python 3.10 or later.

```bash
./bin/wizard
```

Choose your provider and model, then paste your API key. The wizard saves them in `.env` and installs dependencies. This example only needs web pages, so you can skip **Optional sources**.

**Activate the environment and crawl one page** to extract Python list methods and their descriptions (macOS or Linux).

```bash
source .venv/bin/activate
crawl run "Find Python list methods and describe each one" \
  --seeds https://docs.python.org/3/tutorial/datastructures.html --page-budget 1
```

**Inspect the results.** Copy the task ID from the crawl summary or find it with `crawl list`.

```bash
crawl list
crawl inspect <task-id>
```

## Install

Run `./bin/wizard` for the full setup. To repeat just one step, use one of these options.

```bash
./bin/wizard --model    # Choose a model and save credentials in .env
./bin/wizard --env      # Install dependencies and optional sources
./bin/wizard --session  # Choose platforms and save browser sessions
```

### Manual installation

For manual setup on macOS or Linux, run these commands from the project folder. The last command preserves an existing `.env` file.

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e .
cp -n .env.example .env
```

Set `LLM_MODEL` and `LLM_API_KEY` in `.env`. For a custom endpoint, set `LLM_BASE_URL` as well. Without an API key or endpoint, the crawler can fetch pages but skips model-based search, ranking and extraction.

In Windows PowerShell, run `py bin/wizard` and activate with `.\.venv\Scripts\Activate.ps1`.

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
crawl session --feed instagram
crawl run "Find upcoming events, with dates and locations" \
  --seeds https://www.instagram.com/ACCOUNT/ --page-budget 10
```

**Search both platforms** without supplying seed URLs. Keep the Instagram session from above and create a Reddit session. If login fails, follow the [manual browser guide](cdp-session.md).

```bash
crawl session --feed reddit
crawl run "Toronto events this weekend, with the place and date" \
  --platform instagram,reddit --page-budget 10
```

`--platform` enables seed expansion. With `--seeds`, the seed URLs determine which platforms to search. Adding `--expand-seeds` to the subreddit example enables Reddit search, so save a Reddit session first. A conflicting `--platform` produces a warning.

If search returns no usable posts, the crawler tries model-proposed sources and verifies them. Without seeds, proposals stay on the requested platforms.

### RSS and Atom

Install the `rss` extra if you skipped it in the wizard.

```bash
python -m pip install -e '.[rss]'
crawl run "Rust releases and their new features" --seeds https://blog.rust-lang.org/feed.xml --page-budget 10
```

## View results

The [dashboard](../README.md#quick-start) reads `results/` by default. Use `--port` or `--results-dir` to change its port or results directory.

To inspect or export results in the terminal, replace `<task-id>` with the value printed next to `task` at the end of the run.

```bash
crawl inspect <task-id> --during "1 week"
crawl inspect <task-id> --export json
```

## Command reference

### `crawl list`

Find a task ID by local start time and prompt. Long prompts are shortened to fit one line.

```bash
crawl list
```

If you used a custom results directory, pass the same `--result-dir` to `list`, `preset save` and `resume`.

### Reuse a task or continue it

Save a preset while starting a crawl. This writes `.crawlme/presets/events.json` before crawling begins.

```bash
crawl run "Toronto events this weekend, with the place and date" \
  --seeds https://www.reddit.com/r/askTO/ --page-budget 10 --save-preset events
```

- **Run it again next weekend** with `crawl run --preset events`. You get a new task ID and a fresh budget. Use `crawl run --preset events --page-budget 20` to change the limit for just that run.
- **Continue after an interruption** with `crawl resume 92249d949c08`. Replace the example ID with the one from `crawl list`. The task keeps its ID, progress and remaining budget.

### `crawl preset`

Already ran the crawl without saving a preset? Extract its settings from the latest checkpoint. This command works even for completed tasks with a compatible checkpoint and starts no crawl.

```bash
crawl preset save weekend --from-task 92249d949c08
crawl preset list
crawl preset show weekend
```

Use `crawl preset delete weekend` to remove only the preset. Names must start with a letter or digit and may contain letters, digits, hyphens and underscores. Saving under an existing name fails. To keep a variation, use a new name such as `crawl run --preset events --page-budget 20 --save-preset more-events`.

A preset saves the prompt, resolved seed URLs and domain restrictions, search options, session paths, budgets, fetcher, analysis and grouping options, robots policy, recall and log level. It includes defaults. Editing the original seed file later has no effect. Review prompts, URLs and paths before sharing a preset. API keys and browser cookies stay out of the file.

### `crawl run [prompt]`

Name the fields you want in the prompt, such as “shop, offer and deadline”. A page can yield several independent results, each with its own fields, evidence and dates. Equivalent results are grouped automatically. Use `--dedup off` to skip grouping.

| Flag | Default | Meaning |
|---|---|---|
| `--preset NAME` | none | Load saved task options. A new prompt or explicit flags override the saved values |
| `--save-preset NAME` | none | Save the resolved task options and start the crawl |
| `--seeds` | none | Comma-separated URLs or a JSON file containing a URL list or `{"seeds": [...], "allowed_domains": [...]}` |
| `--allowed-domains` | none | Comma-separated domain scope overriding the seeds file |
| `--expand-seeds` | off | Search seed platforms for posts, falling back to verified source proposals if no usable posts are found |
| `--platform` | none | Comma-separated search platforms (`instagram,reddit`) for runs without seeds. Enables expansion; supplied seeds take precedence, with a warning on conflict |
| `--depth-limit` | `5` | Maximum candidate depth, starting at `0` for seeds |
| `--since` | none | Publication cutoff, e.g. `"2 weeks"` or `2026-08-01`, overriding any cutoff inferred from the prompt |
| `--draining` | off | Disable the page limit. Other budgets and stop conditions still apply |
| `--fetcher` | `auto` | `auto` selects HTTP or browser by URL. `browser` renders everything |
| `--session` | automatic | Load [saved sessions](#using-saved-sessions) for required platforms or supply one or more files |
| `--ignore-robots` | off | Bypass robots.txt rules and requested delays |
| `--max-relevant` | `0` | Relevant-page target before grouping (`0` disables). In-flight analysis may overshoot |
| `--page-budget` | `500` | Maximum pages (`0` means unlimited). A positive value conflicts with `--draining` |
| `--token-budget` | `500000` | Shared LLM token budget |
| `--time-budget` | `3600` | Run duration in seconds, including goal enhancement and seed expansion |
| `--domain-budget` | `0` | Pages per domain (`0` means unlimited) |
| `--recall` | off | Keep LLM-rejected candidates at low priority and disable source retirement. URL filters still apply |
| `--analysis` | `on` | Per-page classification and field extraction (`on` or `off`) |
| `--dedup` | `on` | Group equivalent result items after crawling (`on` or `off`). Requires an LLM |
| `--analyzer-max-chars` | `3000` | Maximum page-text characters sent to the analyzer |
| `--result-dir` | `results` | Parent directory for run output |
| `--log-level` | `INFO` | `DEBUG`, `INFO`, `WARNING`, `ERROR`, `CRITICAL` or `OFF` |

To turn off inherited switches, use `--no-expand-seeds`, `--no-ignore-robots` or `--no-recall`. To clear a saved value, pass an empty string, for example `--since ""` or `--allowed-domains ""`. Check the saved domain restrictions when changing seeds. For a platform-only preset, supply seeds and clear `--platform ""` before disabling expansion.

Use `crawl run --help` for all options and aliases.

### `crawl resume <task-id>`

Ctrl+C cancels active work and exits without draining LLM calls or running dedup. Resume from the latest checkpoint with:

```bash
crawl resume <task-id> --result-dir results
```

The checkpoint stores session file paths. Resume reloads those files and skips seed search. If a file moved or expired, refresh it at the saved path or pass the **full replacement list** with `crawl resume <task-id> --session ./ig-session.json ./reddit-session.json`. Relative paths are resolved from your current directory.

Resume keeps the original goal, settings and recorded budgets. Time spent stopped does not count. Work after the last checkpoint may repeat. Submitted LLM requests may still be billed after cancellation. LLM credentials come from the current environment. Resume requires a checkpoint whose version matches the installed crawler. A second Ctrl+C exits immediately.

### `crawl dedup <task-id>`

Group stored results without fetching or re-analyzing pages. Use `--goal` to select a replay goal. Refresh the dashboard after grouping.

```bash
crawl dedup <task-id>
crawl dedup <task-id> --goal <goal-id> --max-tokens 30000
```

Use `--result-dir` to select the results directory and `--log-level` to change logging verbosity.

### `crawl session [path]`

Run these commands from the directory where you start crawls. With no path argument, the crawler saves and looks up sessions under `.crawlme/`.

| Command | Default file | Required for |
|---|---|---|
| `crawl session --feed instagram` | `.crawlme/ig-session.json` | Instagram fetching and search |
| `crawl session --feed reddit` | `.crawlme/reddit-session.json` | Reddit search |

Public Reddit URLs can be fetched anonymously. To use a login for those requests, pass the file explicitly with `--session`. Session files contain login credentials. Keep them private and out of version control.

Log in in the browser that opens, then press Enter in the terminal to save. Keep the browser open until `saved ...` appears. Requires a desktop display.

If the browser cannot complete login, see [Export a session through CDP](cdp-session.md).

| Flag | Default | Meaning |
|---|---|---|
| `--feed` | `instagram` | Platform to log into (`instagram` or `reddit`) |
| `--cdp-url` | none | Connect to an external browser; see the CDP guide above |
| `--force` | off | Replace an existing session file |
| `--timeout` | `600` | Login timeout in seconds |

#### Using saved sessions

With no configured paths, the crawler loads default files only for operations that require login. A configured list replaces automatic lookup in full. Use `--session ""` on a new run to restore automatic lookup.

For custom paths, pass multiple files after `--session` or repeat the flag.

```bash
crawl run "Toronto events this weekend" --platform instagram,reddit \
  --session ./ig-session.json ./reddit-session.json
```

To set defaults, use `BROWSER_STORAGE_STATE` in `.env` with a single path or a JSON list of paths. An explicit `--session` replaces that list.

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

## Configuration

Set your API key, model and reasoning effort in `.env` (see [`.env.example`](../.env.example)). Use `crawl run` flags for task options such as seeds and budgets. Save a preset to reuse those options.

If you set an option in multiple places, the leftmost source takes priority.

**CLI flags → preset → shell environment → `.env` → built-in defaults**

`crawl run --preset` uses your current model and reasoning settings. `crawl resume` keeps the original ones. Both use your current API credentials.

## Troubleshooting

### Upgrading from 0.9.0

If you need to resume a crawl whose checkpoint uses the old default fetcher (`http`), finish it with the previous version before upgrading. The new version cannot resume those checkpoints or extract presets from them. You can still view saved results.

After pulling the changes, activate your existing virtual environment and run these commands from the project folder to refresh the `crawl` entry point. This also fixes an import error mentioning `crawlme.cli`.

```bash
python -m pip install -e .
crawl --help
```

The automatic fetcher is now called `auto`. It still chooses HTTP or a browser for each URL. Update any explicit uses of the old name.

| Where | Old | New |
|---|---|---|
| Scripts | `--fetcher http` | `--fetcher auto` |
| Shell or `.env` | `FETCHER=http` | `FETCHER=auto` |
| `.crawlme/presets/*.json` | `"fetcher": "http"` | `"fetcher": "auto"` |

Leave `browser` unchanged.
