"""Serve stored crawl results read-only on loopback.

Run with python dashboard/serve.py [--port 8765] [--results-dir results]."""

from __future__ import annotations

import argparse
import errno
import json
import sqlite3
import sys
from datetime import datetime, timezone
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path
from typing import Any
from urllib.parse import unquote, urlparse

if __package__:
    from . import reader
else:
    import reader  # python dashboard/serve.py

STATIC = Path(__file__).parent / "static"


class Handler(SimpleHTTPRequestHandler):
    """Dashboard assets, plus a small read-only API."""

    results_dir = Path("results")

    def __init__(self, *args: Any, **kw: Any) -> None:
        super().__init__(*args, directory=str(STATIC), **kw)

    def do_GET(self) -> None:
        path = urlparse(self.path).path
        if not path.startswith("/api/"):
            super().do_GET()
            return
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

    def _json(self, payload: dict[str, Any], status: int = 200) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        # Results are re-read on every request: a run that is still
        # going should not be shown from a cache that predates it.
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, fmt: str, *args: Any) -> None:
        stamp = datetime.now(timezone.utc).strftime("%H:%M:%S")
        sys.stderr.write(f"{stamp} {fmt % args}\n")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--results-dir", default="results", help="Where run directories live (default: results)")
    ap.add_argument("--port", type=int, default=8765)
    args = ap.parse_args()

    results = Path(args.results_dir)
    if not results.is_dir():
        print(f"no results directory at {results}", file=sys.stderr)
        return 2
    Handler.results_dir = results

    n = len(reader.list_runs(results))
    # Loopback only.  A run database holds whatever a logged-in session
    # could see, so this is not something to expose on a network.
    try:
        server = ThreadingHTTPServer(("127.0.0.1", args.port), Handler)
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
    print(f"dashboard on http://127.0.0.1:{server.server_port}  ({n} runs in {results})")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nbye")
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
