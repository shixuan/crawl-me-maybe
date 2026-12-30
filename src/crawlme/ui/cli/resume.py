"""Resume an interrupted crawl from its last committed checkpoint."""

from __future__ import annotations

import argparse
import logging
from pathlib import Path

from crawlme.browser import BrowserSession
from crawlme.checkpoint import decode_checkpoint
from crawlme.config import Settings
from crawlme.goals import Goal
from crawlme.logging import setup_logging
from crawlme.persist import Lock, Storage
from crawlme.persist.read import find_run_dir
from crawlme.platforms import FEEDS, resolve_sessions, session_path
from crawlme.runtime import Task
from crawlme.runtime.task import RESUMABLE
from crawlme.scheduler.engine import create_engine
from crawlme.scheduler.monitor import create_monitor
from crawlme.scheduler.pipelines.crawl import CrawlInput
from crawlme.scheduler.pipelines.factory import create_crawl
from crawlme.ui.cli.report import Report, make_report


async def cmd_resume(args: argparse.Namespace) -> Report:
    cfg = Settings()
    root = Path(args.result_dir) if args.result_dir else cfg.result_dir
    run_dir, _ = await find_run_dir(root, args.task_id)
    storage = Storage(str(run_dir / "db" / "crawl.db"), str(run_dir / "raw"))
    lock = Lock(storage.db_path)
    pipeline = None
    try:
        lock.acquire()
        await storage.start()
        task_row = await storage.get_task(args.task_id)
        if task_row is None or task_row["state"] not in RESUMABLE:
            raise ValueError("only interrupted or failed runs can be resumed")
        raw = await storage.get_checkpoint(f"{args.task_id}-latest")
        if raw is None:
            raise ValueError("no recovery checkpoint; start a new crawl")
        payload, cfg = decode_checkpoint(raw, args.task_id)
        cfg.result_dir = root
        if args.log_level:
            cfg.log_level = args.log_level
        setup_logging(cfg, force=True)
        storage.attach_log_file()
        goal = Goal.model_validate(payload["goal"])
        task = Task.model_validate(payload["task"])
        if task.goal_id != goal.goal_id:
            raise ValueError("checkpoint does not match this task and goal")
        task.stopping_reason = None
        task.end_at = None
        if (payload["ranking"] or payload["analysis"]) and not (cfg.llm_api_key or cfg.llm_base_url):
            raise ValueError("configure LLM credentials before resuming this run")
        cfg.analysis_enabled = payload["analysis"]
        if args.session is not None:
            cfg.browser_storage_state = args.session
        elif not cfg.browser_storage_state:
            required = resolve_sessions(cfg.seeds, search_platforms=[])
            cfg.browser_storage_state = [path for path in map(session_path, required) if Path(path).is_file()]
            if cfg.browser_storage_state:
                logging.getLogger(__name__).info("using saved sessions: %s", ", ".join(cfg.browser_storage_state))
        session = BrowserSession.load(cfg.browser_storage_state)
        pipeline = create_crawl(
            cfg,
            goal=goal,
            session=session,
            ranking_enabled=payload["ranking"],
            storage=storage,
            dedup_enabled=payload["dedup"],
        )
        engine = create_engine(pipeline, monitor=create_monitor(pipeline), checkpoint=pipeline.save_checkpoint)
        print(f"resuming: {task.task_id} ({run_dir})")
        await engine.run(CrawlInput(goal, task, checkpoint=payload, lock=lock))
        summary = pipeline.summary()
        if adapter := FEEDS.get(summary.get("refused_platform", "")):
            summary["session_files"], summary["shared_session"] = session.files_for_domain(adapter.DOMAIN)
        return make_report(summary)
    finally:
        try:
            if pipeline is None:
                await storage.close()
        finally:
            lock.release()
