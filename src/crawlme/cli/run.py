"""Build and execute a crawl from CLI arguments, then report its results."""

from __future__ import annotations

import argparse
import importlib.util
import logging
from pathlib import Path

from crawlme.browser import BrowserSession
from crawlme.cli.cutoff import read_cutoff
from crawlme.cli.report import Report, make_report, session_advice
from crawlme.config import Settings
from crawlme.goals import Goal
from crawlme.logging import setup_logging
from crawlme.platforms import FEEDS, resolve_sessions
from crawlme.runtime import Task
from crawlme.scheduler.engine import create_engine
from crawlme.scheduler.monitor import create_monitor
from crawlme.scheduler.pipelines.crawl import CrawlInput
from crawlme.scheduler.pipelines.factory import create_crawl
from crawlme.seeds.search import select_search_adapters
from crawlme.seeds.sources import make_candidates, read_seeds

logger = logging.getLogger(__name__)


async def cmd_run(args: argparse.Namespace) -> Report:
    """Run one crawl task from the parsed ``crawl run`` arguments."""
    cfg = Settings()
    # Flags override env/defaults (see config.py for the layering).
    if args.result_dir is not None:
        cfg.result_dir = Path(args.result_dir)
    if args.ignore_robots:
        cfg.ignore_robots = True
    if args.recall:
        cfg.recall = True
    if args.analysis == "off":
        cfg.analysis_enabled = False
    if args.analyzer_max_chars is not None:
        cfg.analyzer_max_chars = args.analyzer_max_chars
    if args.fetcher is not None:
        cfg.fetcher = args.fetcher
    if args.expand_seeds:
        cfg.expand_seeds = True
    if args.session is not None:
        # A session supplies browser state without forcing browser fetching for every URL.
        cfg.browser_storage_state = args.session
    if args.log_level is not None:
        cfg.log_level = args.log_level
    # Apply final CLI settings even if logging was already configured.
    setup_logging(cfg, force=True)
    platforms = list(dict.fromkeys(_split(getattr(args, "platform", None))))
    unknown = set(platforms) - FEEDS.keys()
    if unknown:
        raise ValueError(f"Unknown search platforms: {', '.join(sorted(unknown))}. Choose from: {', '.join(FEEDS)}")
    if platforms:
        cfg.expand_seeds = True
        cfg.search_platforms = platforms
    if args.seeds is not None:
        cfg.seeds, cfg.allowed_domains = read_seeds(args.seeds)
    if args.allowed_domains:
        cfg.allowed_domains = _split(args.allowed_domains)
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
    session, missing = BrowserSession.prepare(cfg.browser_storage_state, required)
    if missing:
        raise ValueError(session_advice(missing, cfg.browser_storage_state))
    _check_extras(cfg, explicit_session=bool(args.session))
    goal = Goal(prompt=args.prompt)
    if args.draining:
        if args.max_pages is not None and args.max_pages > 0:
            raise ValueError("--draining and --max-pages are mutually exclusive")
        goal.max_pages = 0
    elif args.max_pages is not None:
        goal.max_pages = args.max_pages
    goal.recall = cfg.recall
    if args.max_relevant is not None:
        goal.max_relevant = args.max_relevant
    if args.max_tokens is not None:
        goal.max_tokens = args.max_tokens
    if args.max_duration is not None:
        goal.max_duration_sec = args.max_duration
    # Disable the default domain ceiling for session-based runs on a shared host.
    if args.session and args.domain_budget is None:
        args.domain_budget = 0
        logger.debug("run.platform domain_budget=%d", args.domain_budget)
    if args.depth_limit is not None:
        goal.depth_limit = args.depth_limit
    if args.domain_budget is not None:
        goal.domain_budget = args.domain_budget
    if args.since is not None:
        goal.since = read_cutoff(args.since, flag="--since")

    task = Task(goal_id=goal.goal_id)
    pipeline = create_crawl(
        cfg,
        goal=goal,
        session=session,
        ranking_enabled=True,
        dedup_enabled=getattr(args, "dedup", "on") == "on",
    )
    engine = create_engine(pipeline, monitor=create_monitor(pipeline), checkpoint=pipeline.save_checkpoint)
    # The run dir exists now: log to its file from here on, so the
    # Goal Enhancer's early lines land in the file too.
    pipeline.attach_log_file()

    candidates = make_candidates(cfg.seeds)
    await pipeline.startup(
        goal,
        candidates,
        allowed_domains=set(cfg.allowed_domains) if cfg.allowed_domains is not None else None,
        preserve_since=args.since is not None,
    )

    logger.info(
        "looking for: %s",
        args.prompt,
    )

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
        wanted.append(("playwright", "--session" if explicit_session else "BROWSER_STORAGE_STATE"))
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
