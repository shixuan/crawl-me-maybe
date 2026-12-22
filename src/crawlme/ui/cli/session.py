"""Open a browser for manual login and save Playwright storage state."""

from __future__ import annotations

import argparse
import asyncio
import select
import sys
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

from crawlme.platforms import SOURCES, session_path

# How often to ask whether the login window is still there.
_CLOSE_POLL_SECONDS = 0.5


def _typed_enter() -> bool:
    """Whether a line is waiting on stdin, without blocking for one.

    Not a thread: cancelling a task does not stop the read inside it,
    and the interpreter then hangs at exit waiting to join it.
    """
    try:
        ready, _, _ = select.select([sys.stdin], [], [], 0)
    except (OSError, ValueError):
        # No selectable stdin (a pipe on some platforms, or none at
        # all). The window is still a way out, so this is not fatal.
        return False
    if not ready:
        return False
    # An empty read is end of input, not a keypress.
    return bool(sys.stdin.readline())


async def _wait_for_a_person(closed: Callable[[], bool], timeout_sec: float) -> bool:
    """Wait for Enter or tab/browser closure; return False on timeout.

    This does not verify login. Poll because closing a tab need not close the browser.
    Avoid reading storage state during login because it can open tabs.
    """
    deadline = time.monotonic() + timeout_sec
    while time.monotonic() < deadline:
        if _typed_enter():
            return True
        try:
            if closed():
                return True
        except Exception:
            return True
        await asyncio.sleep(_CLOSE_POLL_SECONDS)
    return False


async def cmd_session(args: argparse.Namespace) -> None:
    """The ``crawl session`` command: capture a logged-in session."""
    out = Path(args.path or session_path(args.feed))
    if out.exists() and not args.force:
        print(f"Error: {out} already exists (use --force to replace it)", file=sys.stderr)
        sys.exit(1)
    from crawlme.browser.session import BrowserSession, SessionError

    cdp_url = getattr(args, "cdp_url", None)

    async def wait(url: str, closed: Callable[[], bool]) -> bool:
        if cdp_url:
            print(f"\nConnected to your browser for {args.feed}")
            print("Log in in that browser, then press Enter here to save the session.")
            print("The browser and its tabs will remain open.\n")
        else:
            print(f"\nA browser window is open at {url}")
            print("  1. log in there, the way you normally would")
            print("  2. return here and press Enter; keep the browser open until saved appears")
            print("Nothing is read from the page: only the session your login produced.\n")
        try:
            return await _wait_for_a_person(closed, args.timeout)
        except (KeyboardInterrupt, asyncio.CancelledError):
            print("\ninterrupted; keeping the session the login produced", file=sys.stderr)
            return True

    try:
        state = await BrowserSession.capture(args.feed, out, wait=wait, cdp_url=cdp_url)
    except SessionError as e:
        if e.code == "login_timeout":
            print(f"Error: nobody finished logging in within {args.timeout}s, so nothing was saved", file=sys.stderr)
        else:
            print(f"Error: {e}", file=sys.stderr)
        if e.code == "session_unreadable":
            print("  Press Enter here while the browser is still open.", file=sys.stderr)
        sys.exit(1)
    hosts = sorted({c.get("domain", "") for c in state.get("cookies", [])})
    print(f"saved {out}  ({len(state['cookies'])} cookies from {', '.join(h for h in hosts if h)})")
    if out == Path(session_path(args.feed)):
        print(f"crawl run uses this file when {args.feed} requires login and no session is configured.")
    else:
        print(f'use it with:  crawl run "<prompt>" --seeds <url> --session {out}')


def add_arguments(sub: Any) -> None:
    """Register the session subcommand on the top-level parser."""
    p = sub.add_parser("session", help="Log in through a browser and save the session for later runs")
    p.add_argument("path", nargs="?", help="Output file (defaults to the platform session under .crawlme/)")
    platforms = sorted(name for name, source in SOURCES.items() if "session" in source)
    p.add_argument("--feed", choices=platforms, default="instagram", help="Which platform")
    p.add_argument(
        "--cdp-url", help="Connect to an existing Chrome/Edge debugging endpoint, e.g. http://127.0.0.1:9222"
    )
    p.add_argument("--force", action="store_true", help="Replace an existing session file")
    p.add_argument("--timeout", type=int, default=600, help="Seconds to wait for the login (default: 600)")
