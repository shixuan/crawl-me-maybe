"""Coordinate a single manual login across local dashboard requests."""

from __future__ import annotations

import asyncio
import secrets
import time
from threading import Lock, Thread
from typing import Any

from crawlme.browser import Browser, login
from crawlme.config.session import session_options
from crawlme.ui import ROOT

_BUSY = {"opening", "waiting", "saving", "cancelling"}


class Sessions:
    def __init__(self) -> None:
        self._lock = Lock()
        self._state = "idle"
        self._source = ""
        self._port: int | None = None
        self._desktop = False
        self._id = ""
        self._error = ""

    def status(self) -> dict[str, Any]:
        with self._lock:
            return {
                "state": self._state,
                "source": self._source,
                "port": self._port,
                "desktop": self._desktop,
                "id": self._id,
                "error": self._error,
                "platforms": session_options(ROOT),
            }

    def handle(self, data: dict[str, Any]) -> None:
        action = data.get("action")
        with self._lock:
            if action == "start":
                self._start(data)
                return
            if data.keys() != {"action", "id"} or data["id"] != self._id:
                raise ValueError("This login has changed. Refresh the page.")
            if action == "save" and self._state == "waiting":
                self._state = "saving"
            elif action == "cancel" and self._state in {"opening", "waiting"}:
                self._state = "cancelling"
            else:
                raise ValueError("This action is unavailable for the current login.")

    def _start(self, data: dict[str, Any]) -> None:
        if self._state in _BUSY:
            raise ValueError("Finish or cancel the current login first.")
        source = data.get("source")
        options = session_options(ROOT)
        if not isinstance(source, str) or source not in options:
            raise ValueError("Choose a supported platform.")
        if data.keys() - {"action", "source", "replace", "port", "desktop"}:
            raise ValueError("Unexpected login option.")
        replace = options[source]["exists"] and data.get("replace") is True
        if options[source]["exists"] and not replace:
            raise ValueError("Confirm replacement of the existing session file.")
        port = data.get("port")
        if "port" in data and (type(port) is not int or not 1 <= port <= 65535):
            raise ValueError("Enter a local debugging port from 1 to 65535.")
        desktop = data.get("desktop", False)
        if not isinstance(desktop, bool) or (desktop and port):
            raise ValueError("Choose one login method.")
        self._desktop = desktop
        self._id = secrets.token_urlsafe(16)
        self._source = source
        self._port = port
        self._error = ""
        self._state = "opening"
        Thread(target=self._run, args=(options[source]["path"], replace), daemon=True).start()

    async def _confirm(self, browser: Browser, page: Any, timeout: float) -> bool:
        deadline = time.monotonic() + timeout
        with self._lock:
            if self._state == "opening":
                self._state = "waiting"
        while time.monotonic() < deadline:
            with self._lock:
                if self._state == "cancelling":
                    raise asyncio.CancelledError
                if self._state == "saving":
                    return True
            if not browser.is_connected() or page.is_closed():
                raise login.SessionError("Login closed.", code="session_unreadable")
            await asyncio.sleep(0.25)
        return False

    def _run(self, path: str, replace: bool) -> None:
        port = self._port
        error = ""
        try:
            asyncio.run(
                login.capture(
                    self._source,
                    ROOT / path,
                    wait=self._confirm,
                    desktop=self._desktop,
                    cdp_url=f"http://127.0.0.1:{port}" if port else None,
                    replace=replace,
                )
            )
        except asyncio.CancelledError:
            pass
        except login.SessionError as exc:
            error = exc.code
        except OSError:
            error = "session_io"
        except Exception:
            # Browser exceptions may contain private navigation URLs.
            error = "session_failed"
        with self._lock:
            if self._state == "cancelling":
                self._state = "cancelled"
            else:
                self._error = error
                self._state = "failed" if error else "saved"


sessions = Sessions()
