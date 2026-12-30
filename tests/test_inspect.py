"""Tests for the inspect command: read-only rendering of a run's data."""

from __future__ import annotations

import argparse
import datetime
import json
import logging
import sqlite3
from pathlib import Path

import pytest

from crawlme.config import Settings
from crawlme.digest import Page
from crawlme.goals import Goal
from crawlme.persist import Storage
from crawlme.runtime import Task
from crawlme.ui.cli.inspect import InspectError, _result_lines, cmd_inspect, inspect_task
from crawlme.urls import URL


def _goal(prompt: str) -> Goal:
    return Goal(prompt=prompt)


def _page(key: str, title: str = "Title") -> Page:
    return Page(
        page_id=f"p-{key}",
        url_key=key,
        url=URL(
            raw=f"https://example.com/{key}",
            canonical=f"https://example.com/{key}",
            url_key=key,
            reg_domain="example.com",
        ),
        title=f"{title} {key}",
        plain_text="hello world",
    )


def _analysis(url_key: str, goal_id: str, classification: str, relevance: float) -> dict:
    return {
        "analysis_id": f"a-{goal_id[:4]}-{url_key}",
        "page_id": f"p-{url_key}",
        "url_key": url_key,
        "goal_id": goal_id,
        "classification": classification,
        "relevance_score": relevance,
        "summary": f"summary of {url_key}",
        "model": "stub-model",
        "tokens_used": 10,
        "analyzed_at": "2026-01-01T00:00:00Z",
    }


async def _write_run(root: Path, ts: str, *, task_id: str = "task1") -> Path:
    """A run with two goals and analyses under each."""
    original = _goal("find rust posts")
    replay_goal = _goal("filter the most valuable articles")
    run_dir = root / ts
    (run_dir / "db").mkdir(parents=True)
    db = Storage(str(run_dir / "db" / "crawl.db"), str(run_dir / "raw"))
    await db.start()
    db.save_goal(original.model_dump(mode="json"))
    db.save_goal(replay_goal.model_dump(mode="json"))
    db.save_task(Task(task_id=task_id, goal_id=original.goal_id).model_dump(mode="json"))
    for key in ("a", "b", "c"):
        db.save_page(_page(key))
    db.save_analysis(_analysis("a", original.goal_id, "RELEVANT", 0.9))
    db.save_analysis(_analysis("b", original.goal_id, "RELEVANT", 0.5))
    db.save_analysis(_analysis("c", original.goal_id, "IRRELEVANT", 0.1))
    db.save_analysis(_analysis("a", replay_goal.goal_id, "IRRELEVANT", 0.0))
    await db.close()
    return run_dir


def _cfg(tmp_path: Path) -> Settings:
    return Settings(llm_api_key="", llm_base_url="", llm_model="", result_dir=tmp_path)


@pytest.mark.asyncio
async def test_goal_default(tmp_path):
    await _write_run(tmp_path, "20260101_000001")
    data = await inspect_task(_cfg(tmp_path), "task1")

    assert data.pages and len(data.pages) == 3
    assert len(data.analyses) == 3  # the original goal's analyses only
    assert data.goal_counts[data.goal_id] == 3
    # The replay goal is listed with its count.
    others = [g for g in data.goals if g["goal_id"] != data.goal_id]
    assert len(others) == 1
    assert data.goal_counts[others[0]["goal_id"]] == 1


@pytest.mark.asyncio
async def test_goal_flag(tmp_path):
    await _write_run(tmp_path, "20260101_000001")
    others = [g for g in (await inspect_task(_cfg(tmp_path), "task1")).goals]
    replay_goal = next(g["goal_id"] for g in others if g["prompt"] != "find rust posts")

    data = await inspect_task(_cfg(tmp_path), "task1", goal_id=replay_goal)

    assert data.goal_id == replay_goal
    assert len(data.analyses) == 1
    assert data.analyses[0]["classification"] == "IRRELEVANT"


@pytest.mark.asyncio
async def test_goal_unknown(tmp_path):
    await _write_run(tmp_path, "20260101_000001")
    with pytest.raises(InspectError, match="not found"):
        await inspect_task(_cfg(tmp_path), "task1", goal_id="nope")


@pytest.mark.parametrize("unknown_goal", [False, True])
async def test_inspect_preserves_run(tmp_path, unknown_goal):
    """Reading an older run must not migrate it or create a run log."""
    run = await _write_run(tmp_path, "20260101_000001")
    for handler in logging.getLogger().handlers[:]:
        if isinstance(handler, logging.FileHandler) and Path(handler.baseFilename) == run / "log":
            logging.getLogger().removeHandler(handler)
            handler.close()
    (run / "log").unlink()
    with sqlite3.connect(run / "db" / "crawl.db") as con:
        con.execute("ALTER TABLE goals DROP COLUMN time_policy")
        con.execute("DROP TABLE dedup_snapshots")

    def files():
        return {p.relative_to(run): (p.read_bytes(), p.stat().st_mtime_ns) for p in run.rglob("*") if p.is_file()}

    before = files()
    handlers = logging.getLogger().handlers[:]
    if unknown_goal:
        with pytest.raises(InspectError, match="not found"):
            await inspect_task(_cfg(tmp_path), "task1", goal_id="missing")
    else:
        data = await inspect_task(_cfg(tmp_path), "task1")
        assert len(data.pages) == len(data.analyses) == 3
        assert all("time_policy" not in goal for goal in data.goals)
    assert files() == before
    assert logging.getLogger().handlers == handlers


@pytest.mark.asyncio
async def test_task_missing(tmp_path):
    with pytest.raises(Exception, match="task1"):
        await inspect_task(_cfg(tmp_path), "task1")


async def test_inspect_escapes_db_path(tmp_path):
    await _write_run(tmp_path, "run ?# %")
    data = await inspect_task(_cfg(tmp_path), "task1")
    assert len(data.pages) == 3


@pytest.mark.asyncio
async def test_cmd_summary(tmp_path, monkeypatch, capsys):
    await _write_run(tmp_path, "20260101_000001")
    monkeypatch.setattr("crawlme.ui.cli.inspect.Settings", lambda: _cfg(tmp_path))

    await cmd_inspect(argparse.Namespace(task_id="task1", goal=None, during=None, export=None))

    out = capsys.readouterr().out
    assert "task:      task1" in out
    assert "pages:     3 fetched" in out
    assert "2 RELEVANT" in out
    # Results are grouped by whether they have run out, not ranked by score.
    assert "Ongoing (" in out or "Validity unknown (" in out
    assert "Title a" in out  # highest relevance first


@pytest.mark.asyncio
async def test_cmd_goal_roles(tmp_path, monkeypatch, capsys):
    await _write_run(tmp_path, "20260101_000001")
    monkeypatch.setattr("crawlme.ui.cli.inspect.Settings", lambda: _cfg(tmp_path))

    await cmd_inspect(argparse.Namespace(task_id="task1", goal=None, during=None, export=None))

    out = capsys.readouterr().out
    assert "(original)" in out  # the selected goal line
    assert "(1, replay)" in out  # the other-goals line


@pytest.mark.asyncio
async def test_cmd_json(tmp_path, monkeypatch, capsys):
    await _write_run(tmp_path, "20260101_000001")
    monkeypatch.setattr("crawlme.ui.cli.inspect.Settings", lambda: _cfg(tmp_path))

    await cmd_inspect(argparse.Namespace(task_id="task1", goal=None, during=None, export="json"))

    rows = json.loads(capsys.readouterr().out)
    assert len(rows) == 3
    assert rows[0]["url"] == "https://example.com/a"
    assert rows[0]["classification"] == "RELEVANT"
    assert rows[0]["title"]


@pytest.mark.asyncio
async def test_cmd_csv(tmp_path, monkeypatch, capsys):
    await _write_run(tmp_path, "20260101_000001")
    monkeypatch.setattr("crawlme.ui.cli.inspect.Settings", lambda: _cfg(tmp_path))

    await cmd_inspect(argparse.Namespace(task_id="task1", goal=None, during=None, export="csv"))

    out = capsys.readouterr().out
    lines = out.strip().splitlines()
    assert lines[0].startswith("url,url_key,title,published_at,goal_id,classification")
    assert len(lines) == 4  # header + 3 analyses
    assert "https://example.com/a" in lines[1]


@pytest.mark.asyncio
async def test_json_evidence(tmp_path, monkeypatch, capsys):
    """The json form is what something other than a person reads.

    A value without the page text behind it is a claim; with it, whoever
    renders this can let the reader check it.
    """
    run_dir = await _write_run(tmp_path, "20260101_000001")
    db = Storage(str(run_dir / "db" / "crawl.db"), str(run_dir / "raw"))
    await db.start()
    db.save_analysis(
        {
            "analysis_id": "a-extracted",
            "page_id": "p-k1",
            "url_key": "k1",
            "goal_id": _goal("find rust posts").goal_id,
            "classification": "RELEVANT",
            "relevance_score": 0.9,
            "extracted": {"merchant_name": {"value": "Molly Tea", "evidence": "Molly Tea is treating you"}},
            "spec_version": "abc123",
            "model": "stub-model",
            "analyzed_at": "2026-01-02T00:00:00Z",
        }
    )
    await db._write_queue.join()
    await db.close()

    monkeypatch.setattr("crawlme.ui.cli.inspect.Settings", lambda: _cfg(tmp_path))
    await cmd_inspect(argparse.Namespace(task_id="task1", goal=None, during=None, export="json"))
    rows = json.loads(capsys.readouterr().out)

    row = next(r for r in rows if r["analyzed_at"] == "2026-01-02T00:00:00Z")
    assert row["extracted"]["merchant_name"]["value"] == "Molly Tea"
    assert row["extracted"]["merchant_name"]["evidence"] == "Molly Tea is treating you"
    assert row["spec_version"] == "abc123"
    assert "url_key" in row and "published_at" in row


@pytest.mark.asyncio
async def test_csv_no_fields(tmp_path, monkeypatch, capsys):
    """Every goal declares its own fields, so there is no stable column
    set; inventing one per export would make two exports disagree."""
    await _write_run(tmp_path, "20260101_000001")
    monkeypatch.setattr("crawlme.ui.cli.inspect.Settings", lambda: _cfg(tmp_path))
    await cmd_inspect(argparse.Namespace(task_id="task1", goal=None, during=None, export="csv"))
    header = capsys.readouterr().out.splitlines()[0]
    assert "extracted" not in header


# --- the window a reader cares about --------------------------------


def _dated(key: str, starts: str | None, ends: str | None) -> dict[str, object]:
    return {"url_key": key, "relevance_score": 0.9, "starts_on": starts, "ends_on": ends}


def _day(offset: int) -> str:
    today = datetime.datetime.now(datetime.timezone.utc).date()
    return (today + datetime.timedelta(days=offset)).isoformat()


def test_future_results_are_upcoming_without_a_window() -> None:
    lines = _result_lines([_dated("a", _day(2), _day(3)), _dated("b", _day(40), _day(41))], {})
    assert "Upcoming (2):" in lines
    assert not any(line.startswith("starts after") for line in lines)


def test_a_window_splits_off_what_starts_later() -> None:
    horizon = datetime.datetime.now(datetime.timezone.utc).date() + datetime.timedelta(days=7)
    lines = _result_lines([_dated("a", _day(2), _day(3)), _dated("b", _day(40), _day(41))], {}, horizon=horizon)
    assert "Upcoming (1):" in lines
    assert not any("in 40d" in line for line in lines)


def test_a_window_excludes_only_future_starts_beyond_it() -> None:
    horizon = datetime.datetime.now(datetime.timezone.utc).date() + datetime.timedelta(days=7)
    analyses = [
        _dated("open", _day(1), _day(2)),
        _dated("later", _day(40), _day(41)),
        _dated("undated", None, None),
        _dated("over", _day(-9), _day(-8)),
    ]
    lines = _result_lines(analyses, {}, horizon=horizon)
    assert len([line for line in lines if line.startswith("  ")]) == len(analyses) - 1


def test_an_end_without_a_start_is_already_running() -> None:
    horizon = datetime.datetime.now(datetime.timezone.utc).date() + datetime.timedelta(days=7)
    lines = _result_lines([_dated("a", None, _day(60))], {}, horizon=horizon)
    assert "Ongoing (1):" in lines


def test_a_later_result_reads_as_a_start() -> None:
    horizon = datetime.datetime.now(datetime.timezone.utc).date() + datetime.timedelta(days=7)
    lines = _result_lines([_dated("a", _day(2), _day(3))], {}, horizon=horizon)
    assert any("in 2d" in line for line in lines)


@pytest.mark.parametrize("same_time", [False, True])
async def test_replay_uses_latest_dates(tmp_path, capsys, same_time):
    from crawlme.ui.cli.inspect import _print_summary

    run = await _write_run(tmp_path, "20260101_000001")
    with sqlite3.connect(run / "db" / "crawl.db") as con:
        goal = con.execute("SELECT goal_id FROM tasks WHERE task_id='task1'").fetchone()[0]
        con.execute("UPDATE page_analyses SET ends_on='2099-01-01' WHERE goal_id=?", (goal,))
    storage = Storage(str(run / "db" / "crawl.db"), str(run / "raw"))
    await storage.start()
    for key, classification in [("a", "RELEVANT"), ("b", "IRRELEVANT")]:
        row = _analysis(key, goal, classification, 0.2)
        row.update(
            analysis_id=f"new-{key}",
            ends_on="2020-01-01",
            analyzed_at="2026-01-01T00:00:00Z" if same_time else "2026-01-02T00:00:00Z",
        )
        storage.save_analysis(row)
    await storage.close()
    data = await inspect_task(_cfg(tmp_path), "task1")
    assert len(data.analyses) == 3
    chosen = {a["url_key"]: a for a in data.analyses}
    assert chosen["a"]["analysis_id"] == "new-a"
    assert chosen["b"]["classification"] == "IRRELEVANT"
    _print_summary(data)
    out = capsys.readouterr().out
    assert "Past (1)" in out and "Ongoing (" not in out
    with sqlite3.connect(run / "db" / "crawl.db") as con:
        assert con.execute("SELECT count(*) FROM page_analyses WHERE goal_id=?", (goal,)).fetchone()[0] == 5
