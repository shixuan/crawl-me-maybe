"""Build and execute a crawl from CLI arguments, then report its results."""

from __future__ import annotations

import argparse
import importlib.util
import json
import logging
from pathlib import Path
from typing import Any

from crawlme.browser import BrowserSession
from crawlme.config import Settings, preset
from crawlme.goals import Goal
from crawlme.logging import setup_logging
from crawlme.platforms import FEEDS, resolve_sessions, session_path
from crawlme.runtime import Task
from crawlme.scheduler.engine import create_engine
from crawlme.scheduler.monitor import create_monitor
from crawlme.scheduler.pipelines.crawl import CrawlInput
from crawlme.scheduler.pipelines.factory import create_crawl
from crawlme.seeds.search import select_search_adapters
from crawlme.seeds.sources import make_candidates, read_seeds
from crawlme.ui.cli.cutoff import read_cutoff
from crawlme.ui.cli.report import Report, make_report, session_advice

logger = logging.getLogger(__name__)


def _settings(args: argparse.Namespace) -> Settings:
    """Resolve explicit run inputs before constructing the goal or starting discovery."""
    values: dict[str, Any] = preset.load(args.preset) if args.preset is not None else {}
    if args.prompt is not None:
        if not args.prompt.strip():
            raise ValueError("Enter a non-empty crawl prompt.")
        values["prompt"] = args.prompt
    for key in (
        "ignore_robots",
        "recall",
        "expand_seeds",
        "result_dir",
        "max_pages",
        "max_tokens",
        "max_relevant",
        "depth_limit",
        "domain_budget",
        "analyzer_max_chars",
        "fetcher",
        "log_level",
    ):
        if (value := getattr(args, key)) is not None:
            values[key] = value
    if args.max_duration is not None:
        values["max_duration_sec"] = args.max_duration
    if args.draining:
        if args.max_pages is not None and args.max_pages > 0:
            raise ValueError("--draining and --max-pages are mutually exclusive")
        values["max_pages"] = 0
    if args.analysis is not None:
        values["analysis_enabled"] = args.analysis == "on"
    if args.dedup is not None:
        values["dedup_enabled"] = args.dedup == "on"
    if args.since is not None:
        values["since"] = args.since or None
    if args.session is not None:
        if "" in args.session and args.session != [""]:
            raise ValueError("Use --session with either file paths or a single empty value.")
        values["browser_storage_state"] = [] if args.session == [""] else args.session
    if args.seeds is not None:
        values["seeds"], domains = read_seeds(args.seeds)
        if domains is not None:
            values["allowed_domains"] = domains
    if args.allowed_domains is not None:
        values["allowed_domains"] = _split(args.allowed_domains) or None
    if args.platform is not None:
        values["search_platforms"] = list(dict.fromkeys(_split(args.platform)))
    if args.platform:
        if args.expand_seeds is False:
            raise ValueError("--platform and --no-expand-seeds are mutually exclusive")
        values["expand_seeds"] = True
    return Settings(**values)


async def cmd_run(args: argparse.Namespace) -> Report:
    """Run one crawl task from the parsed command arguments."""
    cfg = _settings(args)
    setup_logging(cfg, force=True)
    platforms = cfg.search_platforms
    unknown = set(platforms) - FEEDS.keys()
    if unknown:
        raise ValueError(f"Unknown search platforms: {', '.join(sorted(unknown))}. Choose from: {', '.join(FEEDS)}")
    seeds = cfg.seeds
    search: list[str] = []
    if cfg.expand_seeds:
        search = [a.PLATFORM for a in select_search_adapters(FEEDS.values(), seeds, cfg.search_platforms)]
        if platforms and seeds and set(platforms) != set(search):
            logger.warning(
                "--platform %s conflicts with supplied seeds; using seed platforms (%s)",
                ",".join(platforms),
                ",".join(sorted(search)) or "no platform search; source proposals only",
            )
    if not cfg.expand_seeds_count or not (cfg.llm_api_key or cfg.llm_base_url):
        search = []
    required = resolve_sessions(seeds, search)
    if not cfg.browser_storage_state:
        cfg.browser_storage_state = [path for path in map(session_path, required) if Path(path).is_file()]
        if cfg.browser_storage_state:
            logger.info("using saved sessions: %s", ", ".join(cfg.browser_storage_state))
    session, missing = BrowserSession.prepare(cfg.browser_storage_state, required)
    if missing:
        raise ValueError(session_advice(missing, cfg.browser_storage_state))
    _check_extras(cfg, explicit_session=bool(args.session))
    goal = Goal.from_settings(cfg)
    if cfg.since is not None:
        goal.since = read_cutoff(cfg.since, flag="--since")

    name = args.preset if args.update_preset else args.save_preset
    if name is not None:
        path = preset.save(name, cfg, overwrite=args.update_preset)
        print(f"Saved preset {name} to {path}")

    task = Task(goal_id=goal.goal_id)
    pipeline = create_crawl(
        cfg,
        goal=goal,
        session=session,
        ranking_enabled=cfg.ranking_enabled,
        dedup_enabled=cfg.dedup_enabled,
    )
    if args.print_start:
        event = {"event": "task_started", "task_id": task.task_id, "run_dir": str(pipeline.run_dir)}
        print(json.dumps(event), flush=True)
    engine = create_engine(pipeline, monitor=create_monitor(pipeline), checkpoint=pipeline.save_checkpoint)
    # The run dir exists now: log to its file from here on, so the
    # Goal Enhancer's early lines land in the file too.
    pipeline.attach_log_file()

    candidates = make_candidates(cfg.seeds)
    await pipeline.startup(
        goal,
        candidates,
        preserve_since=cfg.since is not None,
    )
    logger.info("looking for: %s", cfg.prompt)

    await engine.run(CrawlInput(goal, task))
    summary = pipeline.summary()
    if adapter := FEEDS.get(summary.get("refused_platform", "")):
        summary["session_files"], summary["shared_session"] = session.files_for_domain(adapter.DOMAIN)
    return make_report(summary)


# Map missing dependencies to install instructions.
_EXTRAS = {
    "feedparser": ("rss", "reading feeds"),
    "playwright": ("browser", "crawling with a browser"),
}


def _check_extras(cfg: Settings, *, explicit_session: bool = False) -> None:
    """Reject explicitly requested features with missing dependencies before startup."""
    wanted: list[tuple[str, str]] = []
    if any(_looks_like_a_feed(u) for u in cfg.seeds):
        wanted.append(("feedparser", "a feed among the seeds"))
    # Explicit browser use can be checked before creating a run.
    if cfg.browser_storage_state:
        wanted.append(("playwright", "--session" if explicit_session else "saved browser session"))
    elif cfg.fetcher == "browser":
        wanted.append(("playwright", "--fetcher browser"))
    missing = [(m, flag) for m, flag in wanted if importlib.util.find_spec(m) is None]
    if not missing:
        return
    lines = []
    for module, flag in missing:
        extra, purpose = _EXTRAS[module]
        lines.append(f"{flag} needs {module}, which is not installed.")
        lines.append(f"  {purpose} is an optional extra:  pip install 'crawl-me-maybe[{extra}]'")
        if module == "playwright":
            lines.append("  then fetch the browser itself:  playwright install chromium")
    raise ValueError("\n".join(lines))


def _looks_like_a_feed(url: str) -> bool:
    """Recognize common feed URL shapes for an early dependency check."""
    return any(hint in url.lower() for hint in ("rss", "atom", "/feed", "feed.xml", "feeds/"))


def _split(value: str | None) -> list[str]:
    """Comma-separated, the way every list-shaped flag here is spelled."""
    return [s.strip() for s in (value or "").split(",") if s.strip()]
