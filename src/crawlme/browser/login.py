"""Capture Playwright storage state after a caller confirms manual login."""

from __future__ import annotations

import json
import os
import tempfile
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any, cast

from crawlme.errors import Error, Kind
from crawlme.platforms import FEEDS

from .browser import Browser
from .session import BrowserSession

WaitForLogin = Callable[[Browser, Any, float], Awaitable[bool]]


class SessionError(Error):
    """The session could not be captured."""

    source = "session"
    code = "session_failed"
    kind = Kind.INVALID_INPUT


def login_url(feed: str) -> str:
    """Return the platform homepage used for manual login."""
    adapter = FEEDS.get(feed)
    if adapter is None:
        raise SessionError(f"Unknown session platform: {feed}", code="unknown_platform")
    return f"https://www.{adapter.DOMAIN}/"


async def _read_state(context: Any) -> dict[str, Any] | None:
    """The session as it stands, or None if it cannot be read."""
    try:
        return cast("dict[str, Any]", await context.storage_state())
    except Exception:
        return None


async def _browser_state(
    feed: str, timeout_sec: int, *, cdp_url: str | None, desktop: bool, wait: WaitForLogin
) -> dict[str, Any]:
    """Open the platform homepage and collect state when the manual login wait ends."""
    url = login_url(feed)
    try:
        if desktop:
            browser = await Browser.launch_desktop()
        elif cdp_url:
            browser = await Browser.connect(cdp_url)
        else:
            browser = await Browser.launch(headless=False)
    except ImportError as e:  # pragma: no cover - depends on the install
        raise SessionError(
            "playwright is not installed: pip install playwright && playwright install chromium",
            code="dependency_missing",
            kind=Kind.NOT_FOUND,
        ) from e

    except Exception as e:
        if desktop:
            code = "desktop_missing" if isinstance(e, FileNotFoundError) else "desktop_unavailable"
            raise SessionError("Could not start the installed browser.", code=code, kind=Kind.UNAVAILABLE) from e
        if cdp_url:
            message = (
                f"could not connect to the browser ({e}); start Chrome or Edge with "
                "--remote-debugging-port and a separate --user-data-dir"
            )
        else:
            message = (
                f"could not open a browser window ({e}).\n"
                "A visible browser needs a desktop: on WSL that means WSLg, over SSH an X display."
            )
        raise SessionError(message, code="browser_unavailable", kind=Kind.UNAVAILABLE) from e

    try:
        context = browser.context
        page = next((p for p in context.pages if FEEDS[feed].claims_url(p.url)), None) if cdp_url else None
        if page is None:
            page = context.pages[0] if desktop and context.pages else await context.new_page()
            await page.goto(url)
        came = await wait(browser, page, timeout_sec)
        if not came:
            raise SessionError(
                f"nobody finished logging in within {timeout_sec}s, so nothing was saved",
                code="login_timeout",
                kind=Kind.TIMEOUT,
            )
        state = await _read_state(context)
        if state is None:
            raise SessionError(
                "the browser was closed before its session could be read.",
                code="session_unreadable",
                kind=Kind.UNAVAILABLE,
            )
    finally:
        await browser.close()
    if cdp_url or desktop:
        state = BrowserSession(state).filter_by_domain((FEEDS[feed].DOMAIN,)).storage_state
    return state


async def capture(
    feed: str,
    out: Path,
    *,
    wait: WaitForLogin,
    timeout_sec: int = 600,
    cdp_url: str | None = None,
    replace: bool = False,
    desktop: bool = False,
) -> dict[str, Any]:
    """Write browser storage state to *out*, rejecting states without cookies."""
    if desktop and cdp_url:
        raise ValueError("Choose either a new desktop browser or an existing CDP connection.")
    if not replace and out.exists():
        raise SessionError(f"{out} already exists", code="session_exists")
    state = await _browser_state(feed, timeout_sec, cdp_url=cdp_url, desktop=desktop, wait=wait)
    # Cookie presence alone does not verify authentication.
    if not state.get("cookies"):
        raise SessionError("no cookies were found for this session", code="session_empty")
    out.parent.mkdir(parents=True, exist_ok=True)
    # Publish only a complete, private file. A new file may have appeared during login.
    stream = tempfile.NamedTemporaryFile("w", dir=out.parent, encoding="utf-8", delete=False)
    temporary = Path(stream.name)
    try:
        with stream:
            json.dump(state, stream, ensure_ascii=False, indent=2)
        if replace:
            temporary.replace(out)
        else:
            os.link(temporary, out)
    finally:
        temporary.unlink(missing_ok=True)
    return state
