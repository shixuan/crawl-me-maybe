"""Serve the local dashboard or offer first-time installation.

Run with ./bin/dashboard [--port 8765] [--results-dir results]."""

from __future__ import annotations

import argparse
import errno
import json
import os
import re
import secrets
import sqlite3
import sys
from collections.abc import Callable
from datetime import datetime, timezone
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path
from time import monotonic
from typing import Any
from urllib.parse import unquote, urlparse

from crawlme.ui import ENV, ROOT
from crawlme.ui.dashboard import bootstrap
from crawlme.ui.dashboard.jobs import BusyError, Jobs

STATIC = Path(__file__).parent / "static"


class LocalHandler(SimpleHTTPRequestHandler):
    server: ThreadingHTTPServer
    token = secrets.token_urlsafe(32)

    def __init__(self, *args: Any, **kw: Any) -> None:
        super().__init__(*args, directory=str(STATIC), **kw)

    def parse_request(self) -> bool:
        if not super().parse_request():
            return False
        port = self.server.server_address[1]
        suffix = f":{port}" if port != 80 else ""
        if self.headers.get("Host") not in {f"127.0.0.1{suffix}", f"localhost{suffix}"}:
            self.send_error(403)
            return False
        return True

    def end_headers(self) -> None:
        self.send_header("Content-Security-Policy", "frame-ancestors 'none'; base-uri 'none'; script-src 'self'")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Cache-Control", "no-store")
        super().end_headers()

    def _authorized(self) -> bool:
        token = self.headers.get("X-Setup-Token", "")
        if self.headers.get("Origin") != f"http://{self.headers['Host']}" or not secrets.compare_digest(
            token.encode(), self.token.encode()
        ):
            self._json({"error": "Reload this page and try again."}, 403)
            return False
        return True

    def _json(self, payload: dict[str, Any], status: int = 200) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, fmt: str, *args: Any) -> None:
        stamp = datetime.now(timezone.utc).strftime("%H:%M:%S")
        sys.stderr.write(f"{stamp} {fmt % args}\n")


class SetupHandler(LocalHandler):
    installer: bootstrap.Installer

    def do_GET(self) -> None:
        path = urlparse(self.path).path
        if path == "/api/setup":
            self._json({**self.installer.status(), "token": self.token})
        elif path.startswith("/api/"):
            self._json({"error": "no such endpoint"}, 404)
        else:
            super().do_GET()

    def _discard_body(self, length: str) -> None:
        # Closing with unread bytes can reset the connection before the client sees the 400.
        if "Transfer-Encoding" in self.headers or not re.fullmatch(r"[0-9]{1,5}", length):
            return
        remaining = int(length)
        if remaining > 32768:
            return
        timeout = self.connection.gettimeout()
        deadline = monotonic() + 1
        try:
            while remaining and (left := deadline - monotonic()) > 0:
                self.connection.settimeout(left)
                chunk = self.rfile.read1(remaining)
                if not chunk:
                    break
                remaining -= len(chunk)
        except TimeoutError:
            pass
        finally:
            self.connection.settimeout(timeout)

    def do_POST(self) -> None:
        if self.path != "/api/setup":
            self._json({"error": "no such endpoint"}, 404)
            return
        if not self._authorized():
            return
        length = self.headers.get("Content-Length", "0")
        if "Transfer-Encoding" in self.headers or length != "0":
            self._discard_body(length)
            self._json({"error": "no request body expected"}, 400)
            return
        started = self.installer.start()
        self._json(self.installer.status(), 202 if started else 200)


class Handler(LocalHandler):
    """Dashboard assets, read-only results and local settings."""

    results_dir = Path("results")
    installer = bootstrap.Installer()
    jobs = Jobs()

    def _api(self, route: Callable[[str], None], path: str) -> None:
        # Setup must still start before project dependencies are installed.
        from pydantic import ValidationError

        try:
            route(path)
        except BusyError as error:
            self._json({"error": str(error)}, 409)
        except ValidationError as error:
            fields = [str(e["loc"][0]).upper() for e in error.errors(include_input=False) if e["loc"]]
            names = ", ".join(dict.fromkeys(fields)) or "settings"
            self._json({"error": f"Invalid configuration. Check {names} in Preferences or .env."}, 400)
        except (BrokenPipeError, ConnectionResetError):
            return
        except (sqlite3.Error, json.JSONDecodeError):
            self._json({"error": "Could not read saved crawl data."}, 500)
        except (OSError, UnicodeError):
            if path.startswith("/api/jobs") and self.command == "POST":
                message = "Could not control the crawl process."
            elif path == "/api/presets":
                message = "Cannot access saved presets."
            else:
                message = "Could not access project files. Check permissions and UTF-8 encoding."
            self._json({"error": message}, 500)
        except ValueError as error:
            if self.command == "POST":
                self._json({"error": str(error)}, 400)
            else:
                self._json({"error": "Could not read saved data."}, 500)
        except Exception as error:
            self.log_error("Dashboard request failed (%s)", type(error).__name__)
            self._json({"error": "Unexpected dashboard error."}, 500)

    def _settings(self, path: str, data: dict[str, Any] | None = None) -> None:
        from crawlme.config import llm
        from crawlme.ui import install
        from crawlme.ui.dashboard import prefs
        from crawlme.ui.dashboard.sessions import sessions

        if data is None:
            readers = {
                "sessions": sessions.status,
                "model": lambda: llm.current(ENV),
                "catalog": lambda: llm.catalog(ROOT / ".venv"),
                "advanced": lambda: prefs.fields(ENV),
                "sources": install.source_options,
                "env": self.installer.status,
            }
            if path in readers:
                self._json({"data": readers[path](), "token": self.token})
                return
        elif path == "sessions":
            sessions.handle(data)
            self._json({"data": sessions.status()})
            return
        elif path == "env":
            sources = data.get("sources")
            if data.keys() != {"sources"} or not isinstance(sources, list) or not sources:
                raise ValueError("Select at least one source.")
            if self.installer.start(install.extras_for(sources)):
                self._json({"data": self.installer.status()}, 202)
            else:
                self._json({"error": "An installation is already running. Refresh to see its progress."}, 409)
            return
        elif path in {"model", "advanced"}:
            if path == "model":
                llm.save(ENV, data)
                self._json({"data": llm.current(ENV)})
            else:
                prefs.save(ENV, data)
                self._json({"data": prefs.fields(ENV)})
            return
        self._json({"error": "no such endpoint"}, 404)

    def do_POST(self) -> None:
        self._api(self._post, self.path)

    def _post(self, path: str) -> None:
        jobs = {
            "/api/jobs": "run",
            "/api/jobs/resume": "resume",
            "/api/jobs/replay": "replay",
            "/api/jobs/dedup": "dedup",
            "/api/jobs/stop": "stop",
        }
        if path not in jobs and path != "/api/presets" and not path.startswith("/api/settings/"):
            self._json({"error": "no such endpoint"}, 404)
            return
        if not self._authorized():
            return
        if self.headers.get_content_type() != "application/json" or "Transfer-Encoding" in self.headers:
            self._json({"error": "Expected JSON."}, 400)
            return
        try:
            size = int(self.headers.get("Content-Length", "0"))
            limit = 32768 + (1024 * 1024 if path == "/api/jobs" else 0)
            if not 0 < size <= limit:
                raise ValueError
            data = json.loads(self.rfile.read(size))
            if not isinstance(data, dict):
                raise ValueError
        except ValueError:
            self._json({"error": "Invalid JSON request."}, 400)
            return
        if path == "/api/presets":
            from crawlme.ui.dashboard.crawls import manage_preset

            self._json(manage_preset(data, self.results_dir))
            return
        if path in jobs:
            if path == "/api/jobs/stop":
                if type(data.get("id")) is not int:
                    raise ValueError("Missing job ID.")
                self.jobs.stop(data["id"])
            else:
                self.jobs.start(data, self.results_dir, command=jobs[path])
            self._json(self.jobs.status(), 202)
            return
        self._settings(path.removeprefix("/api/settings/"), data)

    def do_GET(self) -> None:
        path = urlparse(self.path).path
        if path.startswith("/api/"):
            self._api(self._get, path)
        else:
            super().do_GET()

    def _get(self, path: str) -> None:
        if path == "/api/setup":
            self._json({"state": "ready"})
            return
        if path == "/api/jobs":
            self._json({**self.jobs.status(), "token": self.token})
            return
        if path == "/api/jobs/resume":
            from crawlme.config.session import session_options
            from crawlme.logging.config import LOG_LEVELS
            from crawlme.ui.dashboard.reader import list_runs

            self._json(
                {
                    "runs": list_runs(self.results_dir, resumable_only=True),
                    "sessions": session_options(ROOT),
                    "levels": LOG_LEVELS,
                    "token": self.token,
                }
            )
            return
        if path == "/api/crawl-options":
            from crawlme.ui.dashboard.crawls import options

            self._json({"data": options(), "token": self.token})
            return
        if path.startswith("/api/settings/"):
            self._settings(path.removeprefix("/api/settings/"))
            return
        from crawlme.ui.dashboard import reader

        if path == "/api/version":
            try:
                installed = version("crawl-me-maybe")
            except PackageNotFoundError:
                installed = None
            self._json({"version": installed})
        elif path == "/api/runs":
            self._json({"runs": reader.list_runs(self.results_dir)})
        elif path.startswith("/api/run/"):
            parts = path.removeprefix("/api/run/").split("/")
            if len(parts) not in (1, 2) or not all(parts):
                self._json({"error": "no such endpoint"}, status=404)
                return
            goal_id = unquote(parts[1]) if len(parts) == 2 else None
            try:
                self._json(reader.read_run(self.results_dir, unquote(parts[0]), goal_id))
            except FileNotFoundError:
                self._json({"error": "no such run"}, 404)
        else:
            self._json({"error": "no such endpoint"}, status=404)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--results-dir", default="results", help="Where run directories live (default: results)")
    ap.add_argument("--port", type=int, default=8765)
    args = ap.parse_args()

    results = Path(args.results_dir).absolute()
    if sys.version_info < (3, 10):  # noqa: UP036
        print("The dashboard requires Python 3.10 or newer.", file=sys.stderr)
        return 2
    if results.exists() and not results.is_dir():
        print(f"no results directory at {results}", file=sys.stderr)
        return 2
    Handler.results_dir = results
    # Resolve project-relative presets in the same directory as crawl jobs.
    os.chdir(ROOT)

    ready = bootstrap.use_project(args.port, results)

    # Loopback only.  A run database holds whatever a logged-in session
    # could see, so this is not something to expose on a network.
    try:
        server = ThreadingHTTPServer(("127.0.0.1", args.port), Handler if ready else SetupHandler)
    except OSError as e:
        if e.errno != errno.EADDRINUSE:
            raise
        # Almost always this same dashboard, still running in another
        # terminal.  A traceback here says nothing a reader can act on.
        print(
            f"port {args.port} is already taken -- another dashboard is probably still running.\n"
            f"  open http://127.0.0.1:{args.port} to use it,\n"
            f"  or start this one elsewhere:  --port {args.port + 1}",
            file=sys.stderr,
        )
        return 2
    port = server.server_port
    if not ready:
        SetupHandler.installer = bootstrap.Installer(server.shutdown)
    print(f"dashboard on http://127.0.0.1:{port}", flush=True)
    with server:
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            print("\nbye")
            return 0
    if not ready:
        bootstrap.launch_project(port, results)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
