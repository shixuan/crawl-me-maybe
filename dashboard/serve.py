"""Serve the local dashboard or offer first-time installation.

Run with python dashboard/serve.py [--port 8765] [--results-dir results]."""

from __future__ import annotations

import argparse
import errno
import json
import secrets
import sqlite3
import sys
from datetime import datetime, timezone
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path
from typing import Any
from urllib.parse import unquote, urlparse

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from dashboard import bootstrap

STATIC = Path(__file__).parent / "static"


class LocalHandler(SimpleHTTPRequestHandler):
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
            self._json(self.installer.status())
        elif path.startswith("/api/"):
            self.send_error(404)
        else:
            super().do_GET()

    def do_POST(self) -> None:
        if self.path != "/api/setup":
            self._json({"error": "no such endpoint"}, 404)
            return
        token = self.headers.get("X-Setup-Token", "")
        if self.headers.get("Origin") != f"http://{self.headers['Host']}" or not secrets.compare_digest(
            token.encode(), self.installer.token.encode()
        ):
            self._json({"error": "Reload this page to start installation."}, 403)
            return
        if "Transfer-Encoding" in self.headers or self.headers.get("Content-Length", "0") != "0":
            self._json({"error": "no request body expected"}, 400)
            return
        started = self.installer.start()
        self._json(self.installer.status(), 202 if started else 200)


class Handler(LocalHandler):
    """Dashboard assets, plus a small read-only API."""

    results_dir = Path("results")

    def do_GET(self) -> None:
        path = urlparse(self.path).path
        if path == "/api/setup":
            self._json({"state": "ready"})
            return
        if not path.startswith("/api/"):
            super().do_GET()
            return
        from dashboard import reader

        try:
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
                self._json(reader.read_run(self.results_dir, unquote(parts[0]), goal_id))
            else:
                self._json({"error": "no such endpoint"}, status=404)
        except FileNotFoundError:
            self._json({"error": "no such run"}, status=404)
        except (sqlite3.Error, json.JSONDecodeError, IndexError) as e:
            self._json({"error": str(e)}, status=500)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--results-dir", default="results", help="Where run directories live (default: results)")
    ap.add_argument("--port", type=int, default=8765)
    args = ap.parse_args()

    results = Path(args.results_dir)
    if sys.version_info < (3, 10):  # noqa: UP036
        print("The dashboard requires Python 3.10 or newer.", file=sys.stderr)
        return 2
    if results.exists() and not results.is_dir():
        print(f"no results directory at {results}", file=sys.stderr)
        return 2
    Handler.results_dir = results

    ready = bootstrap.installed()
    if not ready and bootstrap.project_ready():
        bootstrap.launch_project(args.port, results)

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
