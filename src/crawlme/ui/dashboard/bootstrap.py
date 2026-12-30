"""Check the local runtime and run the core installer without runtime dependencies."""

from __future__ import annotations

import os
import platform
import re
import subprocess
import sys
from collections import deque
from collections.abc import Callable
from pathlib import Path
from threading import Lock, Thread

from crawlme.ui import PYTHON, ROOT
from crawlme.ui.install import installed_project


def installed() -> bool:
    if sys.version_info < (3, 10):  # noqa: UP036
        return False
    try:
        if installed_project() is None:
            return False
        from crawlme.ui.dashboard import reader  # noqa: F401
    except (OSError, ValueError, ImportError):
        return False
    return True


def project_ready() -> bool:
    if not PYTHON.is_file() or not (ROOT / ".venv/pyvenv.cfg").is_file():
        return False
    try:
        probe = subprocess.run(  # noqa: S603
            [
                str(PYTHON),
                "-c",
                "from crawlme.ui.dashboard.bootstrap import installed; raise SystemExit(not installed())",
            ],
            cwd=ROOT,
            capture_output=True,
            timeout=30,
        )
    except (OSError, subprocess.TimeoutExpired):
        return False
    return probe.returncode == 0


def use_project(port: int, results: Path) -> bool:
    """Only serve the full dashboard from the environment managed by setup."""
    # Different virtual environments can symlink to the same Python binary.
    if Path(sys.prefix).resolve() == (ROOT / ".venv").resolve():
        return installed()
    if project_ready():
        launch_project(port, results)
    return False


def launch_project(port: int, results: Path) -> None:
    """Run the dashboard with the project interpreter, preserving the chosen address."""
    args = [str(PYTHON), str(ROOT / "bin" / "dashboard"), "--port", str(port), "--results-dir", str(results)]
    os.execv(args[0], args)  # noqa: S606


class Installer:
    """One install per server. Refreshing the page reads the same bounded log."""

    def __init__(self, on_ready: Callable[[], None] | None = None) -> None:
        self._on_ready = on_ready
        self._lock = Lock()
        self._state = "idle"
        self._lines: deque[str] = deque(maxlen=200)

    def status(self) -> dict[str, object]:
        with self._lock:
            return {
                "state": self._state,
                "python": platform.python_version(),
                "lines": list(self._lines),
            }

    def start(self, extras: tuple[str, ...] = ()) -> bool:
        with self._lock:
            if self._state not in {"idle", "failed", "complete"}:
                return False
            self._state = "installing"
            self._lines.clear()
            self._lines.append("Checking the project environment…")
        Thread(target=self._run, args=(extras,), name="dashboard-install", daemon=True).start()
        return True

    def _log(self, line: str) -> None:
        # Private package indexes may include credentials or signed URLs.
        line = re.sub(r"https?://\S+", "[package URL]", line.rstrip(), flags=re.IGNORECASE)
        with self._lock:
            self._lines.append(line[:1000])

    def _run(self, extras: tuple[str, ...]) -> None:
        try:
            with subprocess.Popen(  # noqa: S603
                [sys.executable, "-u", "-m", "crawlme.ui.install", *extras],
                cwd=ROOT / "src",
                env={**os.environ, "PIP_NO_INPUT": "1", "PIP_PROGRESS_BAR": "off", "PYTHONUNBUFFERED": "1"},
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                errors="replace",
            ) as process:
                if process.stdout is not None:
                    for line in process.stdout:
                        self._log(line)
                if process.wait():
                    raise RuntimeError("Installation failed. Check the log above and retry.")
            self._log("Checking the installed dashboard…")
            if not project_ready():
                raise RuntimeError("The project interpreter could not load the dashboard. Check .venv and retry.")
        except (OSError, RuntimeError) as error:
            self._log(str(error))
            with self._lock:
                self._state = "failed"
            return
        with self._lock:
            self._state = "starting" if self._on_ready else "complete"
        if self._on_ready:
            self._on_ready()
