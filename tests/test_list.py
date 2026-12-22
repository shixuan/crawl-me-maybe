"""Run listing against read-only task and goal data."""

import sqlite3
import sys
from contextlib import closing
from datetime import datetime

from rich.cells import cell_len

from crawlme.ui.cli import main


def _run(root, name, task, started, prompt):
    folder = root / name / "db"
    folder.mkdir(parents=True)
    with closing(sqlite3.connect(folder / "crawl.db")) as db:
        db.execute("CREATE TABLE tasks(task_id, start_at, goal_id)")
        db.execute("CREATE TABLE goals(goal_id, prompt)")
        db.execute("INSERT INTO tasks VALUES (?, ?, 'original')", (task, started))
        db.execute("INSERT INTO goals VALUES ('replay', 'different')")
        db.execute("INSERT INTO goals VALUES ('original', ?)", (prompt,))
        db.commit()


def test_list_runs(tmp_path, monkeypatch, capsys):
    started = "2026-11-02T14:45:00+00:00"
    _run(tmp_path, "b", "111111111111", "2026-11-01T14:45:00Z", "one\n  two")
    _run(tmp_path, "a", "222222222222", started, "東京" * 40)
    broken = tmp_path / "c" / "db"
    broken.mkdir(parents=True)
    (broken / "crawl.db").write_bytes(b"invalid")
    monkeypatch.setenv("COLUMNS", "60")
    monkeypatch.setattr(sys, "argv", ["crawl", "list", "--result-dir", str(tmp_path)])
    main()
    header, first, second = capsys.readouterr().out.splitlines()
    assert "TASK ID" in header
    assert first.startswith("222222222222")
    assert datetime.fromisoformat(started).astimezone().strftime("%Y-%m-%d %H:%M:%S") in first
    assert first.endswith("…")
    assert cell_len(first) <= 60
    assert second.startswith("111111111111")
    assert second.endswith("one two")


def test_list_empty(tmp_path, monkeypatch, capsys):
    root = tmp_path / "missing"
    monkeypatch.setenv("RESULT_DIR", str(root))
    monkeypatch.setattr(sys, "argv", ["crawl", "list"])
    main()
    assert "No runs found" in capsys.readouterr().out
    assert not root.exists()
