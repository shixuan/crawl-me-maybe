"""Read existing runs without schema setup, writers or log handlers."""

from __future__ import annotations

import datetime
import json
import sqlite3
from contextlib import closing
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import aiosqlite

from crawlme.digest import Page
from crawlme.errors import Error, Kind
from crawlme.goals import Goal
from crawlme.persist import queries
from crawlme.runtime import Task
from crawlme.urls import URL


def readonly_uri(db: Path) -> str:
    return db.resolve().as_uri() + "?mode=ro"


def connect(db: Path) -> sqlite3.Connection:
    con = sqlite3.connect(readonly_uri(db), uri=True)
    con.row_factory = sqlite3.Row
    return con


@dataclass
class Results:
    goals: list[dict[str, Any]]
    pages: list[dict[str, Any]]
    analyses: list[dict[str, Any]]
    items: list[dict[str, Any]] = field(default_factory=list)


def has_items(con: sqlite3.Connection) -> bool:
    return con.execute("SELECT 1 FROM sqlite_master WHERE name='result_items' AND type='table'").fetchone() is not None


def read_items(con: sqlite3.Connection) -> list[dict[str, Any]]:
    if not has_items(con):
        return [
            {**dict(row), "item_id": dict(row).get("analysis_id", row["url_key"]), "evidence_json": "[]"}
            for row in con.execute(queries.LATEST_ANALYSES)
        ]
    return [dict(row) for row in con.execute(queries.items_query(sources=has_sources(con)))]


def has_sources(con: sqlite3.Connection) -> bool:
    return "sources_json" in {row[1] for row in con.execute("PRAGMA table_info(result_items)")}


def read_results(db: Path) -> Results:
    with closing(connect(db)) as con:
        # Keep the three tables consistent if a crawl commits while they are read.
        con.execute("BEGIN")
        return Results(
            goals=[dict(row) for row in con.execute(queries.GOALS)],
            pages=[dict(row) for row in con.execute(queries.PAGES)],
            analyses=[dict(row) for row in con.execute(queries.LATEST_ANALYSES + " ORDER BY a.analyzed_at, a.rowid")],
            items=read_items(con),
        )


def list_runs(result_dir: Path) -> list[sqlite3.Row]:
    """Read only task headers and their original goals, including pre-config runs."""
    rows: list[sqlite3.Row] = []
    for db in sorted(result_dir.glob("*/db/crawl.db"), reverse=True):
        try:
            with closing(connect(db)) as con:
                rows.extend(
                    con.execute(
                        "SELECT t.task_id, t.start_at, g.prompt FROM tasks t LEFT JOIN goals g ON g.goal_id = t.goal_id"
                    )
                )
        except sqlite3.Error:
            # Match find_run_dir: a stray database must not hide the remaining runs.
            continue
    return sorted(rows, key=lambda row: row["start_at"], reverse=True)


async def read_checkpoint(result_dir: Path, task_id: str) -> str:
    """Read the latest checkpoint without acquiring a writer or migrating the database."""
    run_dir, _ = await find_run_dir(result_dir, task_id)
    try:
        async with aiosqlite.connect(readonly_uri(run_dir / "db" / "crawl.db"), uri=True) as conn:
            async with conn.execute(queries.CHECKPOINT, (f"{task_id}-latest",)) as cursor:
                row = await cursor.fetchone()
    except sqlite3.Error as exc:
        raise ValueError(f"Cannot read checkpoint for task {task_id}: {exc}") from exc
    if row is None:
        raise ValueError(f"Task {task_id} has no saved checkpoint.")
    return str(row[0])


async def find_run_dir(result_dir: Path, task_id: str) -> tuple[Path, dict[str, Any]]:
    """Find the run database containing task_id; raise Error if absent."""
    seen: dict[str, str] = {}
    for db_path in sorted(result_dir.glob("*/db/crawl.db"), reverse=True):
        try:
            async with aiosqlite.connect(readonly_uri(db_path), uri=True) as conn:
                conn.row_factory = aiosqlite.Row
                cur = await conn.execute("SELECT * FROM tasks WHERE task_id = ?", (task_id,))
                row = await cur.fetchone()
                if row is not None:
                    return db_path.parent.parent, dict(row)
                cur = await conn.execute("SELECT task_id FROM tasks")
                for r in await cur.fetchall():
                    seen[r["task_id"]] = db_path.parent.parent.name
        except sqlite3.Error:
            # A stray or unreadable database; keep scanning.
            continue
    if seen:
        detail = ", ".join(f"{tid} ({ts})" for tid, ts in sorted(seen.items()))
        raise Error(
            f"task {task_id} not found; runs under {result_dir} hold: {detail}",
            source="persist",
            code="task_missing",
            kind=Kind.NOT_FOUND,
            details={"task_id": task_id},
        )
    raise Error(
        f"task {task_id} not found: no run databases under {result_dir}",
        source="persist",
        code="task_missing",
        kind=Kind.NOT_FOUND,
        details={"task_id": task_id},
    )


def goal_from_row(row: dict[str, Any]) -> Goal:
    """Restore a goal and its extraction specification from a database row."""
    data = dict(row)
    data["keywords"] = json.loads(data.get("keywords") or "[]")
    data["extraction_spec"] = json.loads(data["extraction_spec"]) if data.get("extraction_spec") else None
    return Goal.model_validate(data)


def task_from_row(row: dict[str, Any]) -> Task:
    """Restore a task, including its JSON-encoded counters."""
    return Task.model_validate({**row, "counters": json.loads(row.get("counters") or "{}")})


def page_from_row(row: dict[str, Any]) -> Page:
    """Rebuild a Page from a stored row (the frozen corpus)."""
    metadata = json.loads(row.get("metadata_json") or "{}")
    sources = metadata.pop("sources", [])
    return Page(
        page_id=row["page_id"],
        url_key=row["url_key"],
        url=URL.model_validate(json.loads(row["url_json"])),
        raw_html_path=row.get("raw_html_path", ""),
        title=row.get("title"),
        markdown=row.get("markdown"),
        plain_text=row.get("plain_text"),
        metadata=metadata,
        sources=sources,
        text_hash=row.get("text_hash", ""),
        text_len=row.get("text_len", 0),
        published_at=_parse_optional_ts(row.get("published_at")),
        extracted_at=_parse_ts(row.get("extracted_at")),
        extraction_status=row.get("extraction_status", "OK"),
    )


def _parse_ts(value: Any) -> datetime.datetime:
    if isinstance(value, str) and value:
        return datetime.datetime.fromisoformat(value)
    return datetime.datetime.now(datetime.timezone.utc)


def _parse_optional_ts(value: Any) -> datetime.datetime | None:
    """Parse a nullable timestamp, preserving missing values as None."""
    if isinstance(value, str) and value:
        try:
            return datetime.datetime.fromisoformat(value)
        except ValueError:
            return None
    return None
