"""Resume a real CLI process with page extraction and scripted LLM stages."""

from __future__ import annotations

import json
import os
import re
import signal
import sqlite3
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

import pytest

from crawlme.checkpoint import VERSION


@pytest.mark.parametrize("legacy", [False, True], ids=["current-db", "legacy-db"])
@pytest.mark.parametrize("interrupt", [signal.SIGINT, signal.SIGKILL, None], ids=["sigint", "sigkill", "remote-error"])
def test_checkpoint_resume(tmp_path, interrupt, legacy):
    entered, release = threading.Event(), threading.Event()
    requests, calls = [], []

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            requests.append(self.path)
            link = '<a href="/second">Compiler optimization techniques</a>' if self.path == "/first" else ""
            self.send_body(
                (
                    "<html><head><title>Compiler design</title></head><body><article>"
                    + "<p>Compiler design involves parsing, optimization and code generation.</p>" * 20
                    + link
                    + "</article></body></html>"
                ).encode(),
                "text/html",
            )

        def do_POST(self):
            messages = json.loads(self.rfile.read(int(self.headers["Content-Length"])))["messages"]
            prompt = messages[-1]["content"]
            if "## Candidate links" in prompt:
                calls.append("ranking")
                body = {
                    "rankings": [
                        {"id": name, "priority": 0.9, "rationale": "compiler tooling"}
                        for name in re.findall(r"^(c\d+):", prompt, flags=re.MULTILINE)
                    ],
                    "candidates_to_drop": [],
                }
            elif prompt.startswith("{"):
                calls.append("dedup")
                rows = json.loads(prompt)["results"]
                body = {
                    "groups": [{"members": [r["ref"] for r in rows], "overview": "Compiler design"}],
                    "singletons": [],
                }
            elif "## Page\n" in prompt:
                page = prompt.split("## Page\n", 1)[1].splitlines()[0]
                path = urlsplit(page).path
                calls.append(path)
                if path == "/second":
                    entered.set()
                    if interrupt is None and not release.is_set():
                        self.send_body(
                            b'{"error":{"code":"service_unavailable","message":"Service is busy"}}',
                            "application/json",
                            status=503,
                        )
                        return
                    if not release.wait(20):
                        self.send_error(504)
                        return
                body = {
                    "classification": "RELEVANT",
                    "relevance_score": 0.9,
                    "items": [
                        {
                            "summary": f"Compiler design at {path}",
                            "relevance_score": 0.9,
                            "evidence": ["Compiler design involves parsing, optimization and code generation."],
                        }
                    ],
                }
            else:
                calls.append("goal")
                body = {"goal_statement": "compiler design", "keywords": ["compiler", "design"]}
            self.send_body(
                json.dumps(
                    {
                        "id": "local",
                        "object": "chat.completion",
                        "created": 0,
                        "model": "gpt-4o-mini",
                        "choices": [
                            {
                                "index": 0,
                                "message": {"role": "assistant", "content": json.dumps(body)},
                                "finish_reason": "stop",
                            }
                        ],
                        "usage": {"prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15},
                    }
                ).encode(),
                "application/json",
            )

        def send_body(self, body, content_type, status=200):
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            try:
                self.wfile.write(body)
            except (BrokenPipeError, ConnectionResetError):
                pass

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    site = f"http://127.0.0.1:{server.server_port}"
    env = {
        "PATH": os.environ["PATH"],
        "HOME": str(tmp_path),
        "PYTHONPATH": str(Path(__file__).resolve().parents[2] / "src"),
        "LLM_API_KEY": "local-test",
        "LLM_BASE_URL": site + "/v1",
        "LLM_MODEL": "openai/gpt-4o-mini",
        "LLM_DEDUP_REASONING_EFFORT": "",
        "LITELLM_LOCAL_MODEL_COST_MAP": "True",
        "LLM_CONCURRENCY": "1",
        "FETCH_CONCURRENCY": "1",
        "ANALYSIS_ENABLED": "true",
        "FETCHER": "auto",
        "EXPAND_SEEDS": "false",
        "HTTP_PROXY": "",
        "HTTPS_PROXY": "",
        "ALL_PROXY": "",
        "NO_PROXY": "127.0.0.1",
    }
    command = [sys.executable, "-c", "from crawlme.ui.cli import main; main()"]
    root = tmp_path / "results"
    process = None
    try:
        process = subprocess.Popen(  # noqa: S603
            [
                *command,
                "run",
                "compiler design",
                "--seeds",
                site + "/first",
                "--dedup",
                "on",
                "--ignore-robots",
                "--max-pages",
                "0",
                "--max-tokens",
                "300",
                "--max-duration",
                "60",
                "--result-dir",
                str(root),
                "--log-level",
                "WARNING",
            ],
            cwd=tmp_path,
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
        )
        if not entered.wait(15):
            process.kill()
            output, _ = process.communicate(timeout=5)
            pytest.fail(f"Crawl did not reach the second page analysis:\n{output}")
        db_path = next(root.glob("*/db/crawl.db"))
        with sqlite3.connect(db_path) as db:
            task_id, goal_id = db.execute("SELECT task_id, goal_id FROM tasks").fetchone()
            saved = json.loads(db.execute("SELECT checkpoint_json FROM checkpoints").fetchone()[0])
            first_analysis = db.execute("SELECT analysis_id, structured_data FROM page_analyses").fetchone()
        assert first_analysis is not None
        assert saved["version"] == VERSION
        assert "work" not in saved
        assert saved["state"]["progress"]["pages_fetched"] == 1
        assert saved["budget"]["used"] == 45
        assert saved["budget"]["by_stage"]["analysis"]["calls"] == 1
        assert saved["goal"]["max_tokens"] == 300
        assert len(saved["state"]["page_states"]) == 1
        assert saved["state"]["page_states"][0]["page"]["url"]["canonical"] == site + "/second"
        assert not saved["state"]["page_states"][0].get("analysis_processed")
        assert saved["ranking"] and saved["analysis"]
        before = list(calls)

        if interrupt is not None:
            process.send_signal(interrupt)
        output, _ = process.communicate(timeout=10)
        assert process.returncode == (
            1 if interrupt is None else 130 if interrupt == signal.SIGINT else -signal.SIGKILL
        ), output
        if interrupt is not None:
            assert calls == before, "interruption must not start another LLM call"
        else:
            assert calls.count("/second") == 3
            assert "dedup" not in calls
        if interrupt is None:
            assert "Service is busy" in output
            assert "503" in output
            assert f"crawl resume {task_id}" in output
            with sqlite3.connect(db_path) as db:
                assert db.execute("SELECT state FROM tasks").fetchone()[0] == "FAILED"
        if interrupt == signal.SIGINT:
            with sqlite3.connect(db_path) as db:
                assert db.execute("SELECT state FROM tasks").fetchone()[0] == "INTERRUPTED"

        if legacy:
            with sqlite3.connect(db_path) as db:
                db.execute("ALTER TABLE checkpoints RENAME TO frontier_snapshots")
                db.execute("ALTER TABLE frontier_snapshots RENAME COLUMN checkpoint_id TO snapshot_id")
                db.execute("ALTER TABLE frontier_snapshots RENAME COLUMN checkpoint_json TO snapshot_json")

        release.set()
        resumed = subprocess.run(  # noqa: S603
            [*command, "resume", task_id, "--result-dir", str(root), "--log-level", "INFO"],
            cwd=tmp_path,
            env=env,
            capture_output=True,
            text=True,
            timeout=20,
        )
        assert resumed.returncode == 0, resumed.stdout + resumed.stderr
        header = f"crawl finished: {task_id} (FRONTIER_DRAINED)"
        assert resumed.stdout.count(header) == 1
        report = resumed.stdout[resumed.stdout.index(header) :].strip()
        assert "(state=COMPLETED)" in report
        assert f"  task:       {task_id}" in report
        saved_log = (db_path.parent.parent / "log").read_text()
        assert report in saved_log
        assert saved_log.count(header) == 1
        assert "crawl totals: 2 pages and 75 tokens" in saved_log
        assert "75 (50 in / 25 out), 5 calls" in report
        assert "2 RELEVANT" in report
        assert requests.count("/first") == requests.count("/second") == 1
        assert calls.count("goal") == calls.count("ranking") == calls.count("/first") == 1
        assert calls.count("/second") == (4 if interrupt is None else 2)
        assert calls.count("dedup") == 1
        assert len(list(root.glob("*/db/crawl.db"))) == 1
        with sqlite3.connect(db_path) as db:
            checkpoint = json.loads(db.execute("SELECT checkpoint_json FROM checkpoints").fetchone()[0])
            assert checkpoint["version"] == VERSION
            assert "page_states" in checkpoint["state"] and "work" not in checkpoint["state"]
            tasks = db.execute("SELECT task_id, goal_id, state, counters FROM tasks").fetchall()
            assert len(tasks) == 1
            restored_id, restored_goal, state, counters = tasks[0]
            assert (restored_id, restored_goal, state) == (task_id, goal_id, "COMPLETED")
            totals = json.loads(counters)
            duration = totals.pop("duration_sec")
            assert type(duration) is int and duration >= 0
            assert totals == {"pages_fetched": 2, "tokens_used": 75}
            command, usage = db.execute("SELECT command, usage_json FROM token_usage").fetchone()
            assert command == "resume"
            assert json.loads(usage)["used"] == totals["tokens_used"]
            assert db.execute("SELECT COUNT(*) FROM pages").fetchone()[0] == 2
            assert db.execute("SELECT COUNT(*) FROM page_analyses").fetchone()[0] == 2
            assert db.execute("SELECT COUNT(*) FROM dedup_groups").fetchone()[0] == 1
            assert db.execute("SELECT COUNT(*) FROM dedup_group_members").fetchone()[0] == 2
            assert (
                db.execute(
                    "SELECT analysis_id, structured_data FROM page_analyses WHERE analysis_id = ?", (first_analysis[0],)
                ).fetchone()
                == first_analysis
            )
            assert db.execute("SELECT COUNT(*) FROM rank_decisions WHERE ranker = 'llm'").fetchone()[0] == 1
            assert db.execute("SELECT COUNT(*) FROM events WHERE type = 'TASK_RESUMED'").fetchone()[0] == 1
            assert (
                db.execute(
                    "SELECT name FROM sqlite_master WHERE type = 'table' AND name = 'frontier_snapshots'"
                ).fetchone()
                is None
            )
    finally:
        release.set()
        if process is not None and process.poll() is None:
            process.kill()
            process.communicate(timeout=5)
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)
