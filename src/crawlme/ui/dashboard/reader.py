"""Read dashboard views from stored runs without starting a crawl."""

from __future__ import annotations

import json
import sqlite3
from contextlib import closing
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

from crawlme.analysis import CLASSIFICATIONS
from crawlme.dedup.grouper import fingerprint
from crawlme.persist import queries
from crawlme.persist.read import connect, has_items, has_sources, read_items
from crawlme.runtime.events import EventType
from crawlme.util.dates import group_of


def read_progress(run_dir: Path, task_id: str) -> dict[str, Any]:
    """Read the latest committed counters, including work after the final checkpoint."""
    try:
        with closing(connect(run_dir / "db" / "crawl.db")) as con:
            con.execute("BEGIN")
            task = con.execute("SELECT state, counters FROM tasks WHERE task_id = ?", (task_id,)).fetchone()
            if task is None:
                return {}
            if task["state"] == "RUNNING":
                event = con.execute(
                    "SELECT payload_json FROM events WHERE task_id = ? AND type = ? ORDER BY seq DESC LIMIT 1",
                    (task_id, EventType.CHECKPOINT_SAVED),
                ).fetchone()
                if event is None:
                    return {}
                counters = json.loads(event[0])
            else:
                counters = json.loads(task["counters"])
    except (sqlite3.Error, json.JSONDecodeError):
        # During startup the database or its schema may not exist yet.
        return {}
    return {
        "task_state": task["state"],
        "seconds": counters.get("duration_sec"),
        "pages_fetched": counters.get("pages_fetched"),
        "tokens_used": counters.get("tokens_used"),
    }


def goal_prompt(run_dir: Path, goal_id: str) -> str:
    with closing(connect(run_dir / "db" / "crawl.db")) as con:
        row = con.execute("SELECT prompt FROM goals WHERE goal_id = ?", (goal_id,)).fetchone()
    if row is None:
        raise ValueError("Choose a saved goal from this run.")
    return str(row[0])


def replay_progress(run_dir: Path, goal_id: str, start: datetime, end: datetime) -> dict[str, int]:
    """Only count analyses written in this replay, excluding the original crawl."""
    try:
        with closing(connect(run_dir / "db" / "crawl.db")) as con:
            row = con.execute(
                "SELECT COUNT(*), COALESCE(SUM(tokens_used), 0) FROM page_analyses "
                "WHERE goal_id = ? AND analyzed_at BETWEEN ? AND ?",
                (goal_id, start.isoformat(), end.isoformat()),
            ).fetchone()
    except sqlite3.Error:
        return {}
    return {"analyzed": row[0], "tokens_used": row[1]}


def _resume_sessions(db: Path, con: sqlite3.Connection, task: sqlite3.Row) -> list[dict[str, Any]] | None:
    """None means unavailable. An empty list is a resumable task without saved logins."""
    from crawlme.checkpoint import decode_checkpoint
    from crawlme.persist import Lock
    from crawlme.runtime.task import RESUMABLE

    if "state" not in task.keys() or task["state"] not in RESUMABLE:
        return None
    try:
        # Even a task marked interrupted can still be flushing its last writes.
        lock = Lock(str(db))
        if lock.path.exists():
            lock.acquire()
            lock.release()
        row = con.execute(queries.CHECKPOINT, (task["task_id"] + "-latest",)).fetchone()
        if row is None:
            return None
        _, settings = decode_checkpoint(row[0], task["task_id"])
        return [{"path": path, "exists": Path(path).is_file()} for path in settings.browser_storage_state]
    except (OSError, ValueError, sqlite3.Error):
        return None


def _has_groups(con: sqlite3.Connection) -> bool:
    return (
        con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='dedup_snapshots'").fetchone() is not None
    )


def list_runs(results_dir: Path, *, resumable_only: bool = False) -> list[dict[str, Any]]:
    """List runs with readable databases, skipping incomplete or missing task records."""
    out: list[dict[str, Any]] = []
    for db in sorted(results_dir.glob("*/db/crawl.db"), reverse=True):
        try:
            con = connect(db)
        except sqlite3.Error:
            continue
        try:
            task = con.execute("SELECT * FROM tasks ORDER BY start_at DESC LIMIT 1").fetchone()
            if task is None:
                continue
            goal = con.execute("SELECT * FROM goals WHERE goal_id = ?", (task["goal_id"],)).fetchone()
            run = {
                "run": db.parent.parent.name,
                "task_id": task["task_id"],
                "goal_id": task["goal_id"],
                "started": task["start_at"],
                "prompt": goal["prompt"] if goal else "",
            }
            if resumable_only:
                sessions = _resume_sessions(db, con, task)
                if sessions is not None:
                    out.append({**run, "sessions": sessions})
                continue
            counts = dict(con.execute("SELECT classification, COUNT(*) FROM page_analyses GROUP BY 1").fetchall())
            # Regrouping publishes a new snapshot without changing the analysis count.
            snapshot = None
            if _has_groups(con):
                snapshot = con.execute("SELECT dedup_id FROM dedup_snapshots ORDER BY rowid DESC LIMIT 1").fetchone()
            counters = json.loads(task["counters"] or "{}")
            out.append(
                {
                    **run,
                    "state": task["state"],
                    "reason": task["stopping_reason"] or "",
                    "ended": task["end_at"] or "",
                    "pages": counters.get("pages_fetched", 0),
                    "tokens": counters.get("tokens_used", 0),
                    "counts": counts,
                    "dedup_id": snapshot[0] if snapshot else None,
                    # Whether a run produced anything is a question about
                    # analyses, not about one class of them: a goal that
                    # never uses RELEVANT is a goal, not an empty run.
                    "analyses": sum(counts.values()),
                }
            )
        except (sqlite3.Error, json.JSONDecodeError):
            continue
        finally:
            con.close()
    return out


def _day(raw: Any) -> date | None:
    """Dates come back from a run database as ISO text, or as nothing."""
    try:
        return date.fromisoformat(str(raw)[:10])
    except (TypeError, ValueError):
        return None


def _result_row(item: dict[str, Any], page: dict[str, Any], today: date) -> dict[str, Any]:
    """Map stored items and page revisions to the public response fields."""
    url = json.loads(page.get("url_json") or "{}")
    return {
        "analysis_id": item.get("analysis_id", item["url_key"]),
        "item_id": item["item_id"],
        "source_urls": [s["url"] for s in json.loads(item.get("sources_json") or "[]") if s.get("url")],
        "evidence": json.loads(item.get("evidence_json") or "[]"),
        "url": url.get("canonical", ""),
        "host": url.get("domain", ""),
        "url_key": item["url_key"],
        "title": page.get("title") or "",
        "text": (page.get("plain_text") or page.get("markdown") or "")[:2000],
        "published_at": page.get("published_at") or "",
        "starts_on": item.get("starts_on") or "",
        "ends_on": item.get("ends_on") or "",
        "when": group_of(_day(item.get("starts_on")), _day(item.get("ends_on")), today),
        "classification": item["classification"],
        "relevance": item["relevance_score"],
        "summary": item["summary"] or "",
        "tags": json.loads(item["tags_json"] or "[]"),
        "extracted": json.loads(item["extracted_json"] or "{}"),
        "model": item["model"],
        "analyzed_at": item["analyzed_at"],
    }


def _token_usage(con: sqlite3.Connection, goal_id: str) -> list[dict[str, Any]]:
    """Keep each execution separate. A resume already includes its restored budget."""
    history = []
    if con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='token_usage'").fetchone():
        rows = con.execute(
            "SELECT command, created_at, usage_json FROM token_usage WHERE goal_id = ? ORDER BY id DESC", (goal_id,)
        )
        history = [
            {"command": row["command"], "at": row["created_at"], "usage": json.loads(row["usage_json"])} for row in rows
        ]
    # Older runs only have a final total. The last checkpoint predates dedup.
    if not any(r["command"] in ("crawl", "resume") for r in history):
        task = con.execute("SELECT * FROM tasks WHERE goal_id = ?", (goal_id,)).fetchone()
        if task and dict(task).get("state") == "COMPLETED":
            total = json.loads(task["counters"] or "{}").get("tokens_used")
            if total is not None:
                history.append({"at": task["end_at"], "command": "crawl", "usage": {"used": total}})
    return history


def read_run(results_dir: Path, run: str, goal_id: str | None = None) -> dict[str, Any]:
    """Join analyses for one goal with page content, evidence and event dates."""
    if not run or run in {".", ".."} or Path(run).name != run:
        raise FileNotFoundError(run)
    db = results_dir / run / "db" / "crawl.db"
    if not db.is_file():
        raise FileNotFoundError(run)
    con = connect(db)
    try:
        con.execute("BEGIN")
        goals = con.execute(
            """
            SELECT g.*, MAX(a.analyzed_at) AS analyzed_at
            FROM goals g LEFT JOIN page_analyses a ON a.goal_id = g.goal_id
            GROUP BY g.goal_id
            ORDER BY analyzed_at DESC, g.created_at DESC, g.goal_id
            """
        ).fetchall()
        chosen = goal_id
        if not chosen:
            if goals and goals[0]["analyzed_at"]:
                chosen = goals[0]["goal_id"]
            else:
                task = con.execute("SELECT goal_id FROM tasks ORDER BY start_at DESC LIMIT 1").fetchone()
                chosen = task["goal_id"] if task else ""
        page_rows = [dict(p) for p in con.execute("SELECT * FROM pages")]
        pages = {p["url_key"]: p for p in page_rows}
        pages_by_id = {p["page_id"]: p for p in page_rows if p.get("page_id")}
        # Compute status against one date for every item in this response.
        today = datetime.now(timezone.utc).date()
        rows = []
        items = (item for item in read_items(con) if item["goal_id"] == chosen)
        for item in sorted(items, key=lambda r: -r["relevance_score"]):
            page = pages_by_id.get(item.get("page_id")) or pages.get(item["url_key"], {})
            rows.append(_result_row(item, page, today))
        goal = next((dict(g) for g in goals if g["goal_id"] == chosen), {})
        spec = json.loads(goal.get("extraction_spec") or "{}") or {}
        return {
            "run": run,
            "goal_id": chosen,
            "goals": [{key: g[key] for key in ("goal_id", "prompt", "analyzed_at")} for g in goals],
            "fields": list(spec.get("fields", {}).keys()),
            "time_enabled": bool(goal.get("time_policy"))
            or bool(spec.get("time_field"))
            or any(r["starts_on"] or r["ends_on"] for r in rows),
            # Declared order, not order of arrival: the verdicts read the
            # same way every run whatever the counts happen to be.
            "classifications": list(CLASSIFICATIONS),
            "rows": rows,
            "groups": read_groups(con, chosen),
            "token_usage": _token_usage(con, chosen),
        }
    finally:
        con.close()


def read_groups(con: sqlite3.Connection, goal_id: str) -> list[dict[str, Any]]:
    """Read persisted groups only when the complete relevant input still matches."""
    if not _has_groups(con):
        return []
    run = con.execute(
        "SELECT * FROM dedup_snapshots WHERE goal_id = ? ORDER BY created_at DESC LIMIT 1", (goal_id,)
    ).fetchone()
    if run is None or run["version"] != "items":
        return []
    query = queries.item_dedup_query(modern=has_items(con), sources=has_sources(con))
    inputs = [queries.dedup_input(dict(row)) for row in con.execute(query, (goal_id,))]
    if fingerprint(inputs) != run["fingerprint"]:
        return []
    # Preserve both display order and member order (the tie-breaker for titles).
    groups: dict[str, dict[str, Any]] = {}
    for row in con.execute(
        """
        SELECT g.group_id, g.overview, m.item_id
        FROM dedup_groups g
        JOIN dedup_group_members m ON m.group_id = g.group_id
        WHERE g.dedup_id = ?
        ORDER BY g.rowid, m.rowid
        """,
        (run["dedup_id"],),
    ):
        key = row["group_id"]
        if key not in groups:
            groups[key] = {"group_id": key, "overview": row["overview"], "members": []}
        groups[key]["members"].append(row["item_id"])
    return list(groups.values())
