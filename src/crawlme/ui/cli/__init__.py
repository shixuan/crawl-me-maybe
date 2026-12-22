"""Parse CLI arguments and dispatch crawl, inspection and stored-result commands."""

from __future__ import annotations

import argparse
import asyncio
import logging
import os
import signal
import sys
from pathlib import Path
from typing import TYPE_CHECKING

from crawlme.config import DEFAULTS
from crawlme.errors import Error
from crawlme.logging.config import LOG_LEVELS
from crawlme.platforms import FEED_NAMES
from crawlme.ui.cli import session

if TYPE_CHECKING:
    from crawlme.ui.cli.report import Report


def main() -> None:
    # No logging setup here: the command implementations configure
    # after flags are applied.
    parser = argparse.ArgumentParser(prog="crawl", description="LLM-driven goal-directed crawler")
    sub = parser.add_subparsers(dest="command")

    # run -------------------------------------------------------------
    run_p = sub.add_parser("run", help="Start a crawl task")
    run_p.add_argument("prompt", nargs="?", help="Crawl goal description (overrides the preset prompt)")
    run_p.add_argument(
        "--print-start", action="store_true", help="Print the task ID and run directory as a JSON event before startup"
    )
    run_p.add_argument("--preset", metavar="NAME", help="Start from a saved preset and override it with run options")
    saving = run_p.add_mutually_exclusive_group()
    saving.add_argument("--update-preset", action="store_true", help="Overwrite the preset selected with --preset")
    saving.add_argument(
        "--save-preset", metavar="NAME", help="Save resolved task options as a new preset before crawling"
    )
    run_p.add_argument(
        "--max-relevant",
        type=int,
        default=None,
        help="Stop once this many pages have been judged relevant (0 = no target). "
        "May overshoot slightly: analysis lags fetching",
    )
    run_p.add_argument(
        "--page-budget", "--max-pages", type=int, dest="max_pages", help="Pages this run may read (0 = unlimited)"
    )
    run_p.add_argument(
        "--token-budget", "--max-tokens", type=int, dest="max_tokens", help="LLM tokens this run may spend"
    )
    run_p.add_argument(
        "--time-budget", "--max-duration", type=int, dest="max_duration", help="Seconds this run may take"
    )
    run_p.add_argument("--depth-limit", type=int, help=f"Max depth from seed (default: {DEFAULTS.depth_limit})")
    run_p.add_argument("--draining", action="store_true", help="Crawl until frontier drained (ignores --max-pages)")
    run_p.add_argument(
        "--seeds",
        help="Comma-separated seed URLs, or the path to a JSON file holding a list of them. "
        "A feed URL is an ordinary seed: whichever adapter recognises the document reads it",
    )
    run_p.add_argument(
        "--allowed-domains",
        help="Comma-separated registrable domains the crawl may not leave",
    )
    run_p.add_argument("--result-dir", help=f"Result directory (default: {DEFAULTS.result_dir})")
    run_p.add_argument(
        "--dedup",
        choices=["on", "off"],
        help=f"Group equivalent results (default: {'on' if DEFAULTS.dedup_enabled else 'off'})",
    )
    run_p.add_argument(
        "--analysis",
        choices=["on", "off"],
        default=None,
        help="Per-page relevance analysis and field extraction",
    )
    run_p.add_argument(
        "--analyzer-max-chars",
        type=int,
        default=None,
        help=f"Page text sent to the analyzer per page, in characters (default: {DEFAULTS.analyzer_max_chars})",
    )
    run_p.add_argument(
        "--since",
        default=None,
        help="Time window, e.g. '1 week' or '2026-08-01'. Skips candidates already "
        "dated outside it; retires each source after consecutive old pages",
    )
    run_p.add_argument(
        "--fetcher",
        choices=["http", "browser"],
        default=None,
        help=(
            "Force one way of fetching. Left alone, each address takes the cheaper "
            "route its platform allows; 'browser' puts the whole run through one"
        ),
    )
    run_p.add_argument(
        "--session",
        "--cookies",  # the name this shipped under
        dest="session",
        nargs="+",
        action="extend",
        default=None,
        help="Session files (default: required logins in .crawlme). Later files override duplicate entries",
    )
    run_p.add_argument(
        "--recall",
        action=argparse.BooleanOptionalAction,
        help="Diagnostic: keep what the ranker rejected, ranked last, so a run can "
        "measure whether the rejections were right. Spends the tail of the budget "
        "on them, so leave it off when you want results rather than an answer "
        "about the ranker",
    )
    run_p.add_argument(
        "--expand-seeds",
        action=argparse.BooleanOptionalAction,
        help="Let the model name more sources of the same kind, verified before use",
    )
    run_p.add_argument(
        "--platform",
        help=f"Comma-separated platforms to search without seeds ({', '.join(sorted(FEED_NAMES))}). "
        "Enables seed expansion; supplied seeds take precedence",
    )
    run_p.add_argument("--ignore-robots", action=argparse.BooleanOptionalAction, help="Bypass robots.txt checks")
    run_p.add_argument(
        "--domain-budget",
        type=int,
        help=f"Max pages per domain (0 = unlimited, default: {DEFAULTS.domain_budget})",
    )
    run_p.add_argument(
        "--log-level",
        choices=LOG_LEVELS,
        default=None,
        help="Log verbosity (overrides env LOG_LEVEL)",
    )

    list_p = sub.add_parser("list", help="List task IDs, start times and prompts, newest first")
    list_p.add_argument(
        "--result-dir", type=Path, help="Directory containing runs (default: configured result directory)"
    )

    preset_p = sub.add_parser("preset", help="Manage saved crawl configurations")
    actions = preset_p.add_subparsers(dest="action", required=True)
    actions.add_parser("list", help="List saved preset names")
    show = actions.add_parser("show", help="Print a preset as JSON")
    show.add_argument("name")
    save = actions.add_parser("save", help="Save the original configuration of a task")
    save.add_argument("name")
    save.add_argument("--from-task", required=True, metavar="TASK_ID")
    save.add_argument("--result-dir", type=Path, help="Directory containing runs")
    delete = actions.add_parser("delete", help="Delete a preset without deleting any runs")
    delete.add_argument("name")

    # inspect ---------------------------------------------------------
    inspect_p = sub.add_parser("inspect", help="Inspect a task's results")
    inspect_p.add_argument("task_id", help="Task ID")
    inspect_p.add_argument(
        "--goal",
        help="Which goal's analyses to show (default: the task's original goal)",
    )
    inspect_p.add_argument(
        "--during",
        default=None,
        help="Exclude results starting beyond this future cutoff, e.g. '1 week' or '2026-10-01'",
    )
    inspect_p.add_argument("--export", choices=["json", "csv"], help="Dump the pages-and-analyses join to stdout")

    # replay ---------------------------------------------------------
    replay_p = sub.add_parser("replay", help="Re-analyze a completed task's pages")
    replay_p.add_argument("task_id", help="Task ID")
    replay_p.add_argument("--reextract", action="store_true", help="Re-extract saved HTML before re-analysis")
    replay_p.add_argument("--dedup", choices=["on", "off"], default="on", help="Group results after replay")
    replay_p.add_argument("--prompt", help="New goal statement; analyses are stored under a new goal row")
    replay_p.add_argument("--limit", type=int, help="Re-analyze at most N pages (default: all)")
    replay_p.add_argument("--max-tokens", type=int, help="Token budget for this replay (default: unlimited)")
    replay_p.add_argument(
        "--analyzer-max-chars",
        type=int,
        default=None,
        help=f"Page text sent to the analyzer per page, in characters (default: {DEFAULTS.analyzer_max_chars})",
    )
    replay_p.add_argument(
        "--force",
        action="store_true",
        help="Re-analyze pages that already have an identical analysis",
    )
    replay_p.add_argument(
        "--log-level",
        choices=LOG_LEVELS,
        default=None,
        help="Log verbosity (overrides env LOG_LEVEL)",
    )

    dedup_p = sub.add_parser("dedup", help="Group an existing task's analyzed results without re-analyzing pages")
    dedup_p.add_argument("task_id", help="Task ID")
    dedup_p.add_argument("--goal", help="Goal ID (default: the task's original goal)")
    dedup_p.add_argument("--result-dir", help=f"Result directory (default: {DEFAULTS.result_dir})")
    dedup_p.add_argument("--max-tokens", type=int, help="Token budget for this grouping (default: unlimited)")
    dedup_p.add_argument("--log-level", choices=LOG_LEVELS, default=None)

    resume_p = sub.add_parser("resume", help="Continue an interrupted crawl from its last checkpoint")
    resume_p.add_argument("task_id")
    resume_p.add_argument("--result-dir")
    resume_p.add_argument(
        "--session",
        "--cookies",
        dest="session",
        nargs="+",
        action="extend",
        default=None,
        help="Replace the checkpoint session files with these files; later files override duplicate entries",
    )
    resume_p.add_argument("--log-level", choices=LOG_LEVELS)
    session.add_arguments(sub)

    args = parser.parse_args()
    if args.command == "run" and args.update_preset and not args.preset:
        run_p.error("--update-preset requires --preset NAME")
    if args.command == "run" and args.prompt is None and args.preset is None:
        run_p.error("provide a prompt or --preset NAME")
    if args.command is None:
        parser.print_help()
        sys.exit(1)

    try:
        asyncio.run(_interruptible(args))
    except (KeyboardInterrupt, asyncio.CancelledError):
        print("Interrupted. Use crawl resume <task-id> to continue from the last checkpoint.", file=sys.stderr)
        raise SystemExit(130) from None


async def _interruptible(args: argparse.Namespace) -> None:
    """Cancel the owner first, keeping the local writer alive for cleanup on Python 3.10 too."""
    owner = asyncio.current_task()
    interrupts = 0

    def interrupt(signum: int, frame: object) -> None:
        nonlocal interrupts
        interrupts += 1
        if interrupts == 1 and owner is not None:
            owner.cancel()
        else:
            os._exit(130)

    previous = signal.signal(signal.SIGINT, interrupt)
    try:
        await _dispatch(args)
    finally:
        signal.signal(signal.SIGINT, previous)


async def _run_pipeline(args: argparse.Namespace) -> Report:
    from crawlme.llm import close_litellm_clients

    try:
        if args.command == "run":
            from crawlme.ui.cli.run import cmd_run

            return await cmd_run(args)
        if args.command == "resume":
            from crawlme.ui.cli.resume import cmd_resume

            return await cmd_resume(args)
        if args.command == "replay":
            from crawlme.ui.cli.replay import cmd_replay

            return await cmd_replay(args)
        if args.command == "dedup":
            from crawlme.ui.cli.dedup import cmd_dedup

            return await cmd_dedup(args)
        raise ValueError(f"Unknown command: {args.command}")
    finally:
        await close_litellm_clients()


async def _dispatch(args: argparse.Namespace) -> None:
    try:
        if args.command == "list":
            from crawlme.ui.cli.list import cmd_list

            return await cmd_list(args)
        if args.command == "preset":
            from crawlme.ui.cli.preset import cmd_preset

            return await cmd_preset(args)
        if args.command == "inspect":
            from crawlme.ui.cli.inspect import cmd_inspect

            return await cmd_inspect(args)
        if args.command == "session":
            return await session.cmd_session(args)
        report = await _run_pipeline(args)
    except (Error, ValueError) as exc:
        message = str(exc)
        if isinstance(exc, Error) and exc.source == "session" and exc.code in {"session_missing", "session_invalid"}:
            from crawlme.ui.cli.report import session_advice

            message += "\n  " + session_advice(
                file_path=str(exc.details["path"]), replace=exc.code == "session_invalid"
            )
        print(f"Error: {message}", file=sys.stderr)
        raise SystemExit(1) from exc

    if report.text:
        from crawlme.logging.config import write_report

        print(report.text)
        write_report(report.text)
    logging.getLogger().setLevel(logging.CRITICAL)
    if report.code:
        raise SystemExit(report.code)
