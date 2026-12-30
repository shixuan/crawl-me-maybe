"""Launch a crawl outside the HTTP process and retain its latest output."""

from __future__ import annotations

import json
import os
import signal
import subprocess
import sys
from collections import deque
from contextlib import ExitStack
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Lock, Thread
from typing import Any

from crawlme.ui import ENV, ROOT


def _startup(line: str, root: Path) -> tuple[str, Path] | None:
    """Accept only the CLI's startup event for a direct child of the results directory."""
    if not line.startswith("{"):
        return None
    try:
        event = json.loads(line)
        if event.get("event") != "task_started":
            return None
        task_id, folder = event["task_id"], Path(event["run_dir"]).resolve()
        if isinstance(task_id, str) and task_id and folder.parent == root:
            return task_id, folder
    except (ValueError, KeyError, TypeError, OSError, RuntimeError):
        pass
    return None


class BusyError(Exception):
    pass


class Jobs:
    def __init__(self) -> None:
        self._lock = Lock()
        self._state = "idle"
        self._id = 0
        self._lines: deque[str] = deque(maxlen=200)
        self._prompt = ""
        self._process: subprocess.Popen[str] | None = None
        self._task: tuple[str, Path] | None = None
        self._action: tuple[str, str, datetime] | None = None
        self._finished: datetime | None = None

    def status(self) -> dict[str, Any]:
        with self._lock:
            task, action, finished = self._task, self._action, self._finished
            status = {"id": self._id, "state": self._state, "prompt": self._prompt, "lines": list(self._lines)}
        if task:
            from crawlme.ui.dashboard.reader import read_progress, replay_progress

            task_id, folder = task
            status["task_id"] = task_id
            if action:
                command, goal_id, start = action
                end = finished or datetime.now(timezone.utc)
                status.update(command=command, goal_id=goal_id, seconds=max(0, int((end - start).total_seconds())))
                if command == "replay":
                    status.update(replay_progress(folder, goal_id, start, end))
            else:
                status["task_state"] = "CREATED"
                status.update(read_progress(folder, task_id))
        return status

    def stop(self, job_id: int) -> None:
        with self._lock:
            if self._process is None or self._id != job_id or self._state != "running":
                raise BusyError("This job is no longer running.")
            # Only the first interrupt is graceful. Reject repeated or stale clicks.
            self._process.send_signal(signal.SIGINT)
            self._state = "stopping"

    def start(self, data: dict[str, Any], results: Path, *, command: str = "run") -> None:
        from crawlme.config import env as config_env
        from crawlme.ui.dashboard.crawls import arguments, dedup_arguments, replay_arguments, resume_arguments

        keys = {config_env.read(ENV).get("llm_api_key"), os.getenv("LLM_API_KEY")}
        secrets = tuple(key for key in keys if key)
        with self._lock, ExitStack() as resources:
            if self._process is not None:
                raise BusyError("A job is already running. Open jobs to follow it.")
            root = results.resolve()
            env = {**os.environ, "FORCE_COLOR": "1", "PYTHONIOENCODING": "utf-8"}
            action = None
            saved = {"resume": resume_arguments, "replay": replay_arguments, "dedup": dedup_arguments}
            if command in saved:
                args, run = saved[command](data, root)
                if command == "replay":
                    # Replay reads its results directory through Settings.
                    env["RESULT_DIR"] = str(root)
                if command != "resume":
                    action = (command, run["goal_id"], datetime.now(timezone.utc))
                prompt = run["prompt"]
                task = (run["task_id"], root / run["run"])
            elif command == "run":
                seed_path = None
                if "seed-file" in data:
                    seed_path = Path(resources.enter_context(TemporaryDirectory())) / "seeds.json"
                args = arguments(data, root, seed_path)
                prompt = data["prompt"]
                task = None
            else:
                raise ValueError("Unknown job command.")
            process = subprocess.Popen(  # noqa: S603
                [sys.executable, "-u", "-c", "from crawlme.ui.cli import main; main()", *args],
                cwd=ROOT,
                env=env,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                encoding="utf-8",
                errors="replace",
            )
            self._id += 1
            self._lines.clear()
            self._prompt = prompt
            self._process = process
            self._task = task
            self._action = action
            self._finished = None
            self._state = "running"
            Thread(
                target=self._watch,
                args=(process, secrets, resources.pop_all(), root),
                name="dashboard-crawl",
                daemon=True,
            ).start()

    def _watch(
        self, process: subprocess.Popen[str], secrets: tuple[str, ...], resources: ExitStack, root: Path
    ) -> None:
        state = "failed"
        try:
            with resources, process:
                if process.stdout is not None:
                    for line in process.stdout:
                        if self._task is None and (task := _startup(line, root)):
                            with self._lock:
                                self._task = task
                            continue
                        for secret in secrets:
                            line = line.replace(secret, "[redacted]")
                        with self._lock:
                            self._lines.append(line.rstrip()[:2000])
            if process.returncode == 0:
                state = "completed"
            elif process.returncode in (130, -signal.SIGINT):
                state = "interrupted"
        finally:
            with self._lock:
                self._process = None
                self._finished = datetime.now(timezone.utc)
                self._state = state
