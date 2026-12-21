"""Launch an installed browser with a private, short-lived debugging endpoint."""

from __future__ import annotations

import asyncio
import logging
import os
import platform
import re
import shutil
import subprocess
import sys
import tempfile
from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager
from pathlib import Path

logger = logging.getLogger(__name__)


def _windows_browsers(roots: list[Path]) -> Iterator[Path]:
    for path in ("Google/Chrome/Application/chrome.exe", "Microsoft/Edge/Application/msedge.exe"):
        for root in roots:
            yield root / path


def _executable(wsl: bool) -> Path:
    if wsl:
        roots = [Path("/mnt/c/Program Files"), Path("/mnt/c/Program Files (x86)")]
        paths = _windows_browsers(roots)
    elif sys.platform == "win32":
        roots = [
            Path(os.environ[key]) for key in ("ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA") if key in os.environ
        ]
        paths = _windows_browsers(roots)
    elif sys.platform == "darwin":
        paths = (
            root / f"{name}.app/Contents/MacOS/{name}"
            for name in ("Google Chrome", "Microsoft Edge")
            for root in (Path("/Applications"), Path.home() / "Applications")
        )
    else:
        names = ("google-chrome", "google-chrome-stable", "microsoft-edge", "microsoft-edge-stable")
        paths = (Path(exe) for name in names if (exe := shutil.which(name)))
    for path in paths:
        if path.is_file() and os.access(path, os.X_OK):
            return path
    raise FileNotFoundError("Install Google Chrome or Microsoft Edge.")


def _wsl_output(*args: str) -> str:
    return subprocess.check_output(args, timeout=5, text=True, stderr=subprocess.DEVNULL).strip()  # noqa: S603


async def _endpoint(profile: Path, process: subprocess.Popen[bytes]) -> str:
    # Chromium publishes both the OS-assigned port and the browser-specific
    # websocket path here. Never attach to another process on a guessed port.
    marker = profile / "DevToolsActivePort"
    for _ in range(150):
        if process.poll() is not None:
            raise RuntimeError("Browser exited during startup.")
        try:
            lines = marker.read_text(encoding="ascii").splitlines()
        except (FileNotFoundError, PermissionError):
            lines = []
        if len(lines) == 2 and lines[0].isdigit() and re.fullmatch(r"/devtools/browser/[a-fA-F0-9-]{36}", lines[1]):
            return f"ws://127.0.0.1:{int(lines[0])}{lines[1]}"
        await asyncio.sleep(0.1)
    raise TimeoutError("Browser did not publish a local endpoint.")


@asynccontextmanager
async def desktop_endpoint() -> AsyncIterator[str]:
    wsl = sys.platform == "linux" and "microsoft" in platform.release().lower()
    executable = _executable(wsl)
    parent = None
    if wsl:
        # Windows browsers need a Windows-local user data directory.
        temp = _wsl_output("cmd.exe", "/d", "/c", "echo %TEMP%")
        parent = _wsl_output("wslpath", "-u", temp)
    with tempfile.TemporaryDirectory(prefix="crawl-login-", dir=parent, ignore_cleanup_errors=True) as directory:
        profile = _wsl_output("wslpath", "-w", directory) if wsl else directory
        process = subprocess.Popen(  # noqa: S603
            [
                str(executable),
                f"--user-data-dir={profile}",
                "--remote-debugging-address=127.0.0.1",
                "--remote-debugging-port=0",
                "--no-first-run",
                "--no-default-browser-check",
                "about:blank",
            ],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        try:
            yield await _endpoint(Path(directory), process)
        finally:
            # The normal close is via CDP. Reap only the process we started.
            try:
                await asyncio.to_thread(process.wait, timeout=3)
            except subprocess.TimeoutExpired:
                process.terminate()
                try:
                    await asyncio.to_thread(process.wait, timeout=3)
                except subprocess.TimeoutExpired:
                    logger.warning("The login browser did not exit. Close its window manually.")
