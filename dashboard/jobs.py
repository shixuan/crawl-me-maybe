"""Launch a crawl outside the HTTP process and retain its latest output."""

from __future__ import annotations

import os
import subprocess
import sys
from collections import deque
from contextlib import ExitStack
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Lock, Thread

from scripts.wizard import ROOT, settings


class BusyError(Exception):
    pass


class Jobs:
    def __init__(self) -> None:
        self._lock = Lock()
        self._state = "idle"
        self._id = 0
        self._lines: deque[str] = deque(maxlen=200)
        self._prompt = ""

    def status(self) -> dict:
        with self._lock:
            return {"id": self._id, "state": self._state, "prompt": self._prompt, "lines": list(self._lines)}

    def start(self, data: dict, results: Path) -> None:
        from dashboard.crawls import arguments

        keys = {settings.read().get("llm_api_key"), os.getenv("LLM_API_KEY")}
        secrets = tuple(key for key in keys if key)
        with self._lock, ExitStack() as resources:
            if self._state == "running":
                raise BusyError("A crawl is already running. Open jobs to follow it.")
            seed_path = None
            if "seed-file" in data:
                seed_path = Path(resources.enter_context(TemporaryDirectory())) / "seeds.json"
            args = arguments(data, results, seed_path)
            process = subprocess.Popen(  # noqa: S603
                [sys.executable, "-u", "-c", "from crawlme.cli import main; main()", *args],
                cwd=ROOT,
                env={**os.environ, "NO_COLOR": "1", "PYTHONIOENCODING": "utf-8"},
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                encoding="utf-8",
                errors="replace",
            )
            self._id += 1
            self._lines.clear()
            self._prompt = data["prompt"]
            self._state = "running"
            Thread(
                target=self._watch, args=(process, secrets, resources.pop_all()), name="dashboard-crawl", daemon=True
            ).start()

    def _watch(self, process: subprocess.Popen[str], secrets: tuple[str, ...], resources: ExitStack) -> None:
        state = "failed"
        try:
            with resources, process:
                if process.stdout is not None:
                    for line in process.stdout:
                        for secret in secrets:
                            line = line.replace(secret, "[redacted]")
                        with self._lock:
                            self._lines.append(line.rstrip()[:2000])
            if process.returncode == 0:
                state = "completed"
        finally:
            with self._lock:
                self._state = state
