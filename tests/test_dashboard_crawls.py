"""Dashboard crawl requests without starting a crawler."""

import json
import signal
import sqlite3
from contextlib import closing
from datetime import datetime, timezone
from unittest.mock import patch

import pytest

from crawlme.checkpoint import VERSION
from crawlme.config import DEFAULTS, Settings, preset
from crawlme.goals import Goal
from crawlme.persist import Lock
from crawlme.persist.storage import DDL
from crawlme.platforms import session_path
from crawlme.ui.dashboard.crawls import (
    arguments,
    dedup_arguments,
    manage_preset,
    options,
    replay_arguments,
    resume_arguments,
)
from crawlme.ui.dashboard.jobs import BusyError, Jobs
from crawlme.ui.dashboard.reader import list_runs, read_progress, replay_progress


def test_crawl_args(tmp_path, monkeypatch):
    monkeypatch.setattr("crawlme.ui.dashboard.crawls.ROOT", tmp_path)
    paths = [session_path(name) for name in ("instagram", "reddit")]
    for path in paths:
        (tmp_path / path).parent.mkdir(exist_ok=True)
        (tmp_path / path).touch()
    data = {
        "prompt": "--ignore-robots",
        "platform": ["instagram", "reddit"],
        "expand-seeds": "on",
        "session": ["instagram", "reddit"],
        "page-budget": "20",
        "analysis": "",
    }
    assert arguments(data, tmp_path) == [
        "run",
        "--print-start",
        f"--result-dir={tmp_path}",
        "--platform=instagram,reddit",
        *(f"--session={path}" for path in paths),
        "--page-budget=20",
        "--",
        "--ignore-robots",
    ]


@pytest.mark.parametrize(
    "fields",
    [
        {"seeds": "local.json"},
        {"seeds": "https://example.org/\nfile:///tmp/file"},
        {"session": ["../local.json"]},
        {"platform": ["unknown"]},
        {"result-dir": "../other"},
        {"page-budget": "-1"},
        {"analysis": "invalid"},
        {"ignore-robots": True},
        {"prompt": ""},
    ],
)
def test_crawl_inputs(tmp_path, fields):
    with pytest.raises(ValueError):
        arguments({"prompt": "goal", "seeds": "https://example.org/", **fields}, tmp_path)


@pytest.mark.parametrize(("code", "state"), [(0, "completed"), (1, "failed")])
def test_job_output(tmp_path, code, state):
    jobs = Jobs()
    data = {"prompt": "goal", "seeds": "https://example.org/"}
    with (
        patch("crawlme.ui.dashboard.jobs.subprocess.Popen") as launch,
        patch("crawlme.ui.dashboard.jobs.Thread") as thread,
        patch("crawlme.config.env.read", return_value={"llm_api_key": "private"}),
    ):
        jobs.start(data, tmp_path)
        with pytest.raises(BusyError):
            jobs.start(data, tmp_path)
        launch.assert_called_once()
        launch.return_value.stdout = ["private\n"]
        launch.return_value.returncode = code
        worker = thread.call_args.kwargs
        worker["target"](*worker["args"])
    assert jobs.status() == {"id": 1, "state": state, "prompt": "goal", "lines": ["[redacted]"]}


@pytest.mark.parametrize(
    "content",
    [
        ["https://example.org/a,b"],
        {"seeds": ["https://example.org/"], "allowed_domains": ["example.org"]},
    ],
)
def test_seed_file(tmp_path, content):
    path = tmp_path / "seeds.json"
    args = arguments({"prompt": "goal", "seed-file": content, "expand-seeds": "on"}, tmp_path, path)
    assert f"--seeds={path}" in args
    assert "--expand-seeds" in args
    assert json.loads(path.read_text()) == content


@pytest.mark.parametrize("content", [[], "local.json", ["file:///local"], {"seeds": "invalid"}])
def test_bad_seed_file(tmp_path, content):
    with pytest.raises(ValueError):
        arguments({"prompt": "goal", "seed-file": content}, tmp_path, tmp_path / "seeds.json")


def test_limit_defaults(monkeypatch):
    monkeypatch.setenv("DOMAIN_BUDGET", "19")
    monkeypatch.setenv("ANALYZER_MAX_CHARS", "700")
    data = options()
    assert data["limits"]["domain-budget"]["default"] == DEFAULTS.domain_budget
    assert data["limits"]["analyzer-max-chars"]["default"] == 700
    assert data["limits"]["domain-budget"]["minimum"] == 0
    assert data["limits"]["domain-budget"]["type"] == "integer"
    assert data["limits"]["analyzer-max-chars"]["minimum"] is None


def test_choice_defaults(monkeypatch):
    monkeypatch.setenv("FETCHER", "browser")
    monkeypatch.setenv("ANALYSIS_ENABLED", "false")
    monkeypatch.setenv("LOG_LEVEL", "warning")
    monkeypatch.setenv("DEDUP_ENABLED", "false")  # Task-only settings ignore the environment.
    assert options()["choice_defaults"] == {
        "fetcher": "browser",
        "analysis": "off",
        "dedup": "on",
        "log-level": "WARNING",
    }


def test_disabled_switches(monkeypatch, tmp_path):
    monkeypatch.setenv("EXPAND_SEEDS", "true")
    switches = options()["switches"]
    assert switches["expand-seeds"]
    fields = {"prompt": "news", "seeds": "https://example.org"}
    args = arguments({**fields, **dict.fromkeys(switches, "off")}, tmp_path)
    assert not switches["ignore-robots"]
    assert "recall" not in switches
    for flag in ("expand-seeds", "ignore-robots"):
        assert f"--no-{flag}" in args
    assert "--no-draining" not in args


def test_disabled_search(tmp_path):
    with pytest.raises(ValueError, match="requires seed expansion"):
        arguments({"prompt": "news", "expand-seeds": "off", "platform": ["reddit"]}, tmp_path)


def test_task_preset(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    cfg = Settings(
        prompt="news",
        seeds=["https://example.org/a,b", "https://example.org/c"],
        allowed_domains=["example.org"],
        browser_storage_state=["custom.json"],
        max_pages=12,
        dedup_enabled=False,
        llm_api_key="private",
    )
    with patch("crawlme.checkpoint.load_settings", return_value=cfg) as load:
        saved = manage_preset({"action": "save", "task": "old", "name": "daily"}, tmp_path)
        load.assert_awaited_once_with(tmp_path, "old")
    assert options()["presets"] == ["daily"]
    form = manage_preset({"action": "load", "name": "daily"}, tmp_path)
    assert form == saved["form"]
    assert "private" not in json.dumps(form)
    assert form["session"] == ["custom.json"]
    assert form["seeds"].splitlines() == cfg.seeds
    assert form["page-budget"] == 12
    assert form["dedup"] == "off"
    manage_preset({"action": "delete", "name": "daily"}, tmp_path)
    assert preset.names() == []


def test_preset_overrides(tmp_path):
    data = {"preset": "daily", "prompt": "news", "platform": ["reddit"], "save-preset": "weekly"}
    args = arguments(data, tmp_path)
    assert "--preset=daily" in args
    assert "--save-preset=weekly" in args
    assert "--seeds=" in args
    assert not any(arg.startswith("--session") for arg in args)
    args = arguments({**data, "session": [], "since": "", "allowed-domains": ""}, tmp_path)
    assert {"--session=", "--since=", "--allowed-domains="} <= set(args)


def test_update_preset(tmp_path):
    data = {"prompt": "news", "seeds": "https://example.org", "update-preset": "on"}
    with pytest.raises(ValueError):
        arguments(data, tmp_path)
    data["preset"] = "daily"
    assert "--update-preset" in arguments(data, tmp_path)
    with pytest.raises(ValueError):
        arguments({**data, "save-preset": "copy"}, tmp_path)


def test_preset_seed_domains(tmp_path):
    content = {"seeds": ["https://example.org"], "allowed_domains": ["example.org"]}
    data = {"preset": "daily", "prompt": "news", "seed-file": content, "allowed-domains": ""}
    args = arguments(data, tmp_path, tmp_path / "seeds.json")
    assert "--platform=" in args
    assert "--allowed-domains=" not in args


def test_stop_once(tmp_path):
    jobs = Jobs()
    with (
        patch("crawlme.ui.dashboard.jobs.subprocess.Popen") as launch,
        patch("crawlme.ui.dashboard.jobs.Thread") as thread,
        patch("crawlme.config.env.read", return_value={}),
    ):
        fields = {"prompt": "news", "seeds": "https://example.org"}
        jobs.start(fields, tmp_path)
        worker = thread.call_args.kwargs
        child = launch.return_value
        child.stdout = []
        child.returncode = 130
        try:
            with pytest.raises(BusyError):
                jobs.stop(0)
            jobs.stop(1)
            assert jobs.status()["state"] == "stopping"
            with pytest.raises(BusyError):
                jobs.stop(1)
            with pytest.raises(BusyError):
                jobs.start(fields, tmp_path)
            child.send_signal.assert_called_once_with(signal.SIGINT)
        finally:
            worker["target"](*worker["args"])
        assert jobs.status()["state"] == "interrupted"


def test_resume_options(tmp_path, monkeypatch):
    monkeypatch.setattr("crawlme.ui.dashboard.crawls.ROOT", tmp_path)
    path = tmp_path / session_path("reddit")
    path.parent.mkdir()
    path.touch()
    runs = [{"task_id": "abc", "prompt": "news"}]
    with patch("crawlme.ui.dashboard.reader.list_runs", return_value=runs):
        args, run = resume_arguments({"task": "abc"}, tmp_path)
        assert args == ["resume", "abc", f"--result-dir={tmp_path}"]
        assert run["prompt"] == "news"
        args, _ = resume_arguments({"task": "abc", "session": ["reddit"], "log-level": "INFO"}, tmp_path)
        assert args[-2:] == [f"--session={session_path('reddit')}", "--log-level=INFO"]
        for data in ({"task": "missing"}, {"task": "abc", "session": ["../file"]}, {"task": "abc", "seeds": ""}):
            with pytest.raises(ValueError):
                resume_arguments(data, tmp_path)


def test_recovery_list(tmp_path):
    db = tmp_path / "run" / "db" / "crawl.db"
    db.parent.mkdir(parents=True)
    cfg = Settings(browser_storage_state=[])
    snapshot = {"version": VERSION, "task": {"task_id": "abc"}, "settings": cfg.checkpoint_dump()}
    with closing(sqlite3.connect(db)) as con:
        con.executescript(DDL)
        con.execute("INSERT INTO tasks(task_id, goal_id, state, start_at) VALUES ('abc', 'goal', 'RUNNING', '')")
        con.commit()
        assert not list_runs(tmp_path, resumable_only=True)
        con.execute("INSERT INTO checkpoints VALUES ('abc-latest', 'abc', ?, '')", (json.dumps(snapshot),))
        con.commit()
        lock = Lock(str(db))
        lock.acquire()
        try:
            assert not list_runs(tmp_path, resumable_only=True)
        finally:
            lock.release()
        run = list_runs(tmp_path, resumable_only=True)[0]
        assert run["task_id"] == "abc"
        assert run["sessions"] == []
        saved = tmp_path / "saved.json"
        saved.write_text("private")
        missing = tmp_path / "missing.json"
        snapshot["settings"]["browser_storage_state"] = [str(saved), str(missing)]
        con.execute("UPDATE checkpoints SET checkpoint_json = ?", (json.dumps(snapshot),))
        con.commit()
        assert list_runs(tmp_path, resumable_only=True)[0]["sessions"] == [
            {"path": str(saved), "exists": True},
            {"path": str(missing), "exists": False},
        ]
        assert "sessions" not in list_runs(tmp_path)[0]
        con.execute("UPDATE tasks SET state = 'COMPLETED'")
        con.commit()
        assert not list_runs(tmp_path, resumable_only=True)
        con.execute("UPDATE tasks SET state = 'INTERRUPTED'")
        con.execute("UPDATE checkpoints SET checkpoint_json = '{}'")
        con.commit()
        assert not list_runs(tmp_path, resumable_only=True)


def test_job_progress(tmp_path):
    run = tmp_path / "run"
    db = run / "db" / "crawl.db"
    assert not read_progress(run, "abc")
    db.parent.mkdir(parents=True)
    with closing(sqlite3.connect(db)) as con:
        con.executescript(DDL)
        con.execute("INSERT INTO tasks(task_id, goal_id, state, start_at) VALUES ('abc', 'goal', 'RUNNING', '')")
        con.commit()
        assert not read_progress(run, "abc")
        counters = {"pages_fetched": 2, "tokens_used": 30, "duration_sec": 42}
        con.executemany(
            "INSERT INTO events(ts, task_id, type, payload_json) VALUES ('', ?, ?, ?)",
            [
                ("abc", "CHECKPOINT_SAVED", "{}"),
                ("abc", "CHECKPOINT_SAVED", json.dumps(counters)),
                ("other", "CHECKPOINT_SAVED", "{}"),
                ("abc", "FETCH_COMPLETED", "{}"),
            ],
        )
        con.commit()
        assert read_progress(run, "abc") == {
            "task_state": "RUNNING",
            "seconds": 42,
            "pages_fetched": 2,
            "tokens_used": 30,
        }
        counters.update(duration_sec=55, tokens_used=45)
        con.execute("UPDATE tasks SET state='COMPLETED', counters=?", (json.dumps(counters),))
        con.commit()
        final = read_progress(run, "abc")
        assert final["seconds"] == 55
        assert final["tokens_used"] == 45


def test_job_identity(tmp_path):
    jobs = Jobs()
    with (
        patch("crawlme.ui.dashboard.jobs.subprocess.Popen") as launch,
        patch("crawlme.ui.dashboard.jobs.Thread") as thread,
        patch("crawlme.config.env.read", return_value={}),
    ):
        jobs.start({"prompt": "news", "seeds": "https://example.org"}, tmp_path)
        event = {"event": "task_started", "task_id": "abc", "run_dir": str(tmp_path / "chosen")}
        child = launch.return_value
        child.stdout = [json.dumps(event), "hello"]
        child.returncode = 0
        worker = thread.call_args.kwargs
        worker["target"](*worker["args"])
        with patch("crawlme.ui.dashboard.reader.read_progress", return_value={}) as read:
            status = jobs.status()
            read.assert_called_once_with(tmp_path / "chosen", "abc")
        assert status["task_id"] == "abc"
        assert status["lines"] == ["hello"]


def test_replay_options(tmp_path):
    run = {"task_id": "abc", "state": "COMPLETED", "goal_id": "original", "prompt": "news"}
    with patch("crawlme.ui.dashboard.reader.list_runs", return_value=[run]):
        args, original = replay_arguments({"task": "abc", "prompt": "news"}, tmp_path)
        assert args == ["replay", "abc"]
        assert original["goal_id"] == "original"
        options = {
            "task": "abc",
            "prompt": "--new goal",
            "force": "on",
            "reextract": "on",
            "dedup": "off",
            "limit": "10",
            "max-tokens": "500",
            "analyzer-max-chars": "1200",
            "log-level": "INFO",
        }
        args, replay = replay_arguments(options, tmp_path)
        assert replay["goal_id"] == Goal(prompt="--new goal").goal_id
        assert run["prompt"] == "news"
        assert set(args[2:]) == {
            "--prompt=--new goal",
            "--force",
            "--reextract",
            "--dedup=off",
            "--limit=10",
            "--max-tokens=500",
            "--analyzer-max-chars=1200",
            "--log-level=INFO",
        }
        for invalid in ({"task": "missing"}, {"limit": "-1"}, {"result-dir": ".."}, {"dedup": "yes"}):
            with pytest.raises(ValueError):
                replay_arguments({**options, **invalid}, tmp_path)
        run["state"] = "RUNNING"
        with pytest.raises(ValueError, match="completed"):
            replay_arguments(options, tmp_path)


def test_replay_stats(tmp_path):
    db = tmp_path / "db" / "crawl.db"
    db.parent.mkdir()
    with closing(sqlite3.connect(db)) as con:
        con.executescript(DDL)
        con.executemany(
            "INSERT INTO page_analyses(analysis_id, goal_id, tokens_used, analyzed_at) VALUES (?, ?, ?, ?)",
            [
                ("old", "a", 50, "2026-01-01T10:00:00Z"),
                ("new", "a", 22, "2026-01-01T11:01:00Z"),
                ("other", "b", 30, "2026-01-01T11:02:00Z"),
                ("later", "a", 12, "2026-01-01T12:15:00Z"),
            ],
        )
        con.commit()
    start = datetime(2026, 1, 1, 11, tzinfo=timezone.utc)
    assert replay_progress(tmp_path, "a", start, start.replace(hour=12)) == {"analyzed": 1, "tokens_used": 22}


def test_dedup_job(tmp_path):
    db = tmp_path / "run" / "db" / "crawl.db"
    db.parent.mkdir(parents=True)
    with closing(sqlite3.connect(db)) as con:
        con.executescript(DDL)
        con.execute("INSERT INTO tasks(task_id, goal_id, state, start_at) VALUES ('abc', 'a', 'COMPLETED', '')")
        con.executemany(
            "INSERT INTO goals(goal_id, prompt, created_at) VALUES (?, ?, '')", [("a", "News"), ("b", "Art")]
        )
        con.commit()
    data = {"task": "abc", "goal": "b", "max-tokens": "500", "log-level": "INFO"}
    assert dedup_arguments({"task": "abc"}, tmp_path)[1]["prompt"] == "News"
    for invalid in ({"goal": "unknown"}, {"prompt": "new"}, {"max-tokens": "-1"}, {"result-dir": ".."}):
        with pytest.raises(ValueError):
            dedup_arguments({**data, **invalid}, tmp_path)

    jobs = Jobs()
    with (
        patch("crawlme.ui.dashboard.jobs.subprocess.Popen") as launch,
        patch("crawlme.ui.dashboard.jobs.Thread") as thread,
        patch("crawlme.config.env.read", return_value={}),
    ):
        jobs.start(data, tmp_path, command="dedup")
        assert launch.call_args.args[0][-6:] == [
            "dedup",
            "abc",
            "--goal=b",
            f"--result-dir={tmp_path}",
            "--max-tokens=500",
            "--log-level=INFO",
        ]
        assert jobs.status()["state"] == "running"
        launch.return_value.returncode = 0
        worker = thread.call_args.kwargs
        worker["target"](*worker["args"])
    status = jobs.status()
    assert status["state"] == "completed"
    assert status["command"] == "dedup"
    assert status["goal_id"] == "b" and status["prompt"] == "Art"
    assert "pages_fetched" not in status and "tokens_used" not in status


def test_run_snapshot(tmp_path):
    db = tmp_path / "run" / "db" / "crawl.db"
    db.parent.mkdir(parents=True)
    with closing(sqlite3.connect(db)) as con:
        con.executescript(DDL)
        con.execute("INSERT INTO tasks(task_id, goal_id, state, start_at) VALUES ('abc', 'g', 'COMPLETED', '')")
        con.commit()
        assert list_runs(tmp_path)[0]["dedup_id"] is None
        for snapshot in ("first", "second"):
            con.execute("INSERT INTO dedup_snapshots VALUES (?, 'g', '', '', '', '')", (snapshot,))
            con.commit()
            assert list_runs(tmp_path)[0]["dedup_id"] == snapshot
        con.execute("DROP TABLE dedup_snapshots")
        assert list_runs(tmp_path)[0]["dedup_id"] is None
