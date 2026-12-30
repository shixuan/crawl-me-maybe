"""What the dashboard hands the page about when a result runs."""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest

from crawlme.ui.dashboard import reader

WITH_DATES = "starts_on TEXT DEFAULT '', ends_on TEXT DEFAULT '',"


def _run_db(root: Path, *, dates: bool) -> Path:
    db = root / "20260101_000000" / "db" / "crawl.db"
    db.parent.mkdir(parents=True)
    con = sqlite3.connect(db)
    con.executescript(
        "CREATE TABLE goals (goal_id TEXT, prompt TEXT, extraction_spec TEXT, created_at TEXT);"
        "CREATE TABLE tasks (task_id TEXT, goal_id TEXT, start_at TEXT);"
        "CREATE TABLE pages (url_key TEXT, url_json TEXT, title TEXT, plain_text TEXT, "
        "markdown TEXT, published_at TEXT);"
        "CREATE TABLE page_analyses (url_key TEXT, goal_id TEXT, classification TEXT, "
        f"relevance_score REAL, {WITH_DATES if dates else ''} summary TEXT, "
        "tags_json TEXT, extracted_json TEXT, model TEXT, analyzed_at TEXT);"
    )
    con.execute("INSERT INTO goals VALUES ('g1', 'find things', '{}', '2026-01-01')")
    con.execute("INSERT INTO tasks VALUES ('t1', 'g1', '2026-01-01')")
    con.execute("INSERT INTO pages VALUES ('k1', '{\"canonical\": \"https://x/1\"}', 'One', '', '', '')")
    if dates:
        con.execute(
            "INSERT INTO page_analyses VALUES ('k1', 'g1', 'RELEVANT', 0.9, '', '2099-01-01', "
            "'s', '[]', '{}', 'm', '2026-01-01')"
        )
    else:
        con.execute(
            "INSERT INTO page_analyses VALUES ('k1', 'g1', 'RELEVANT', 0.9, 's', '[]', '{}', 'm', '2026-01-01')"
        )
    con.commit()
    con.close()
    return db


@pytest.mark.parametrize("dates", [True, False])
def test_a_run_reads_whether_or_not_it_stored_dates(tmp_path: Path, dates: bool) -> None:
    """A run from before the dates were stored must still open."""
    _run_db(tmp_path, dates=dates)
    rows = reader.read_run(tmp_path, "20260101_000000")["rows"]
    assert len(rows) == 1
    assert rows[0]["when"] == ("open" if dates else "undated")


def test_an_end_alone_is_carried_as_running(tmp_path: Path) -> None:
    _run_db(tmp_path, dates=True)
    row = reader.read_run(tmp_path, "20260101_000000")["rows"][0]
    assert row["starts_on"] == ""
    assert row["ends_on"] == "2099-01-01"
    assert row["when"] == "open"


def test_the_verdicts_come_out_in_declared_order(tmp_path: Path) -> None:
    """Relevant leads whatever the counts are, as it does in the report."""
    _run_db(tmp_path, dates=True)
    order = reader.read_run(tmp_path, "20260101_000000")["classifications"]
    assert order.index("RELEVANT") < order.index("IRRELEVANT")


@pytest.mark.parametrize("same_time", [False, True])
def test_replay_replaces_display(tmp_path, same_time):
    db = _run_db(tmp_path, dates=True)
    with sqlite3.connect(db) as con:
        con.execute(
            "INSERT INTO page_analyses VALUES ('k1', 'g1', 'RELEVANT', 0.2, '', '2020-01-01', "
            "'new dates', '[]', '{}', 'm', ?)",
            ("2026-01-01" if same_time else "2026-01-02",),
        )
    rows = reader.read_run(tmp_path, "20260101_000000")["rows"]
    assert len(rows) == 1
    assert rows[0]["when"] == "over"
    assert rows[0]["summary"] == "new dates"
    with sqlite3.connect(db) as con:
        assert con.execute("SELECT count(*) FROM page_analyses").fetchone()[0] == 2


def test_latest_analysis_sets_default_goal(tmp_path):
    db = _run_db(tmp_path, dates=True)
    run = db.parent.parent.name
    with sqlite3.connect(db) as con:
        con.execute("INSERT INTO goals VALUES ('g2', 'replay', '{}', '2026-01-02')")
        con.execute("INSERT INTO goals VALUES ('g3', 'unused', '{}', '2026-01-03')")
        con.execute(
            "INSERT INTO page_analyses VALUES ('k1', 'g2', 'RELEVANT', 0.9, '', '', "
            "'second', '[]', '{}', 'm', '2026-01-02')"
        )
    result = reader.read_run(tmp_path, run)
    assert result["goal_id"] == "g2"
    assert result["rows"][0]["summary"] == "second"
    assert [g["analyzed_at"] for g in result["goals"]] == ["2026-01-02", "2026-01-01", None]
    assert reader.read_run(tmp_path, run, "g1")["goal_id"] == "g1"
    with sqlite3.connect(db) as con:
        con.execute("UPDATE page_analyses SET analyzed_at = '2026-01-04' WHERE goal_id = 'g1'")
    assert reader.read_run(tmp_path, run)["goal_id"] == "g1"
