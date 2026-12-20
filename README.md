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

Tell Crawl me maybe what to find and which details to collect. It searches websites, Reddit, Instagram and RSS feeds, then groups matching results with links to the original sources.

All features are now accessible through an intuitive, point-and-click UI.

Prefer to kick it old school? Check out the [CLI guide](docs/cli.md).

## Quick start

From the project folder, start the dashboard with Python 3.10 or later.

```bash
python3 dashboard/serve.py
```

On Windows, use `py dashboard/serve.py`. Keep the terminal open and visit [http://127.0.0.1:8765](http://127.0.0.1:8765). If prompted, click **Install**, then **Refresh** when installation finishes.

1. Open the menu on the right and go to **Settings → Model**. Choose a provider and model, paste your API key and click **Save**.
2. Open **New crawl**. In **Goal**, describe what you want to find and which details to collect.
3. Under **Seed URLs**, paste one URL per line or upload a JSON file. To start without URLs, enable **Expand seeds** and choose the platforms to search.
4. Adjust the page, token or time limits under **Budgets and limits** if needed, then click **Start crawl**.
5. Follow progress in **Jobs**. When the crawl finishes, click **View results** to review the findings and their sources.

## Add more sources

Open **Settings → Dependencies** to install support for Instagram, Reddit or RSS. Open **Settings → Sessions** to sign in before crawling Instagram or searching Reddit. Keep the login window open while you save the session. Public Reddit URLs work without a login.

## Work with saved runs

| I want to… | Where to go |
|---|---|
| Run the same search again with fresh data | **New crawl → Save a preset from a previous run** |
| Continue an interrupted crawl | **Jobs → Resume a crawl** if a checkpoint is available |
| Compare two runs | **Dashboard → Runs**, then **Compare with** |
| Try a different goal on saved pages | **Dashboard → Actions → Replay** |
| Regroup existing results without analysing pages again | **Dashboard → Actions → Dedup** |

Results and checkpoints live in `results/` by default. Keep `.env` and `.crawlme/` private. They can contain API keys and login sessions.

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

See [Architecture](docs/arch.md) for component boundaries and [Changelog](docs/CHANGELOG.md) for releases.

## Limitations

- Browser and feed support require optional dependencies. Without Playwright, automatic fetching falls back to HTTP.
- Site changes can break platform support. Login prompts or rate limits during page discovery can stop a crawl.
- The analyzer reads only the beginning of each page. Review the source evidence to verify extracted details.
- Date parsing supports English month names and ISO dates. Relative dates such as “tomorrow” may be missed.

## License

[MIT](LICENSE)
