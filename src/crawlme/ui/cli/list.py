"""List local crawl tasks without loading their pages or analyses."""

import argparse
import asyncio
import shutil
from datetime import datetime

from rich.text import Text

from crawlme.config import Settings
from crawlme.persist.read import list_runs


async def cmd_list(args: argparse.Namespace) -> None:
    root = args.result_dir or Settings().result_dir
    runs = await asyncio.to_thread(list_runs, root)
    if not runs:
        print(f"No runs found in {root}.")
        return

    columns = shutil.get_terminal_size().columns
    print(f"{'TASK ID':<12}  {'STARTED (LOCAL)':<19}  PROMPT")
    for run in runs:
        try:
            start = datetime.fromisoformat(run["start_at"].replace("Z", "+00:00"))
            when = start.astimezone().strftime("%Y-%m-%d %H:%M:%S")
        except ValueError:
            when = "unknown"
        prefix = f"{run['task_id']:<12}  {when:<19}  "
        prompt = Text(" ".join((run["prompt"] or "").split()))
        prompt.truncate(max(1, columns - len(prefix)), overflow="ellipsis")
        print(prefix + prompt.plain)
