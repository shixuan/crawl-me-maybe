"""Per-run SQLite state and raw page storage under results/<timestamp>/."""

from __future__ import annotations

import asyncio
import datetime
import json
import logging
import sqlite3
from pathlib import Path
from typing import TYPE_CHECKING, Any

import aiosqlite

from crawlme.config import DEFAULTS
from crawlme.persist import queries

if TYPE_CHECKING:
    from crawlme.digest import Page
    from crawlme.pioneer import Candidate, RankDecision

logger = logging.getLogger(__name__)


DDL = """
CREATE TABLE IF NOT EXISTS goals (
    goal_id    TEXT PRIMARY KEY,
    prompt     TEXT NOT NULL,
    goal_statement TEXT DEFAULT '',
    keywords   TEXT DEFAULT '[]',
    since      TEXT,
    max_pages  INTEGER,
    max_tokens INTEGER,
    max_duration_sec INTEGER,
    relevance_threshold REAL,
    depth_limit INTEGER,
    domain_budget INTEGER,
    extraction_spec TEXT,
    time_policy TEXT,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS tasks (
    task_id      TEXT PRIMARY KEY,
    goal_id      TEXT NOT NULL,
    state        TEXT DEFAULT 'CREATED',
    counters     TEXT DEFAULT '{}',
    start_at     TEXT NOT NULL,
    end_at       TEXT,
    stopping_reason TEXT
);

CREATE TABLE IF NOT EXISTS pages (
    page_id          TEXT PRIMARY KEY,
    url_key          TEXT NOT NULL,
    url_json         TEXT NOT NULL,
    raw_html_path    TEXT DEFAULT '',
    title            TEXT,
    markdown         TEXT,
    plain_text       TEXT,
    metadata_json    TEXT DEFAULT '{}',
    text_hash        TEXT DEFAULT '',
    text_len         INTEGER DEFAULT 0,
    published_at     TEXT DEFAULT '',
    extracted_at     TEXT NOT NULL,
    extraction_status TEXT DEFAULT 'OK'
);

CREATE TABLE IF NOT EXISTS url_candidates (
    link_id         TEXT PRIMARY KEY,
    url_key         TEXT NOT NULL,
    url_json        TEXT NOT NULL,
    anchor          TEXT,
    snippet         TEXT,
    parent_heading  TEXT,
    position        INTEGER DEFAULT 0,
    source_url_key  TEXT,
    depth           INTEGER DEFAULT 0,
    text            TEXT DEFAULT '',
    -- Source-declared publication time, when available.
    posted_at       TEXT DEFAULT '',
    signals_json    TEXT DEFAULT '{}',
    status          TEXT DEFAULT 'INGESTED',
    discovered_at   TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS rank_decisions (
    candidate_id   TEXT PRIMARY KEY,
    url_key        TEXT DEFAULT '',
    priority       REAL DEFAULT 0.0,
    dropped        INTEGER DEFAULT 0,
    rationale      TEXT,
    ranker         TEXT DEFAULT 'rule',
    tokens_used    INTEGER DEFAULT 0,
    decided_at     TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS page_analyses (
    analysis_id     TEXT PRIMARY KEY,
    page_id         TEXT DEFAULT '',
    url_key         TEXT DEFAULT '',
    goal_id         TEXT DEFAULT '',
    classification  TEXT DEFAULT 'UNKNOWN',
    relevance_score REAL DEFAULT 0.0,
    starts_on       TEXT DEFAULT '',
    ends_on         TEXT DEFAULT '',
    summary         TEXT,
    structured_data TEXT DEFAULT '{}',
    extracted_json  TEXT DEFAULT '{}',
    tags_json       TEXT DEFAULT '[]',
    feedback_json   TEXT DEFAULT '{}',
    model           TEXT DEFAULT '',
    prompt_version  TEXT DEFAULT '',
    spec_version    TEXT DEFAULT '',
    tokens_used     INTEGER DEFAULT 0,
    analyzed_at     TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS dedup_snapshots (
    dedup_id TEXT PRIMARY KEY,
    goal_id TEXT NOT NULL,
    fingerprint TEXT NOT NULL,
    version TEXT NOT NULL,
    model TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS result_items (
    item_id TEXT PRIMARY KEY,
    analysis_id TEXT NOT NULL,
    summary TEXT NOT NULL,
    relevance_score REAL NOT NULL,
    evidence_json TEXT NOT NULL,
    extracted_json TEXT NOT NULL,
    tags_json TEXT NOT NULL,
    starts_on TEXT NOT NULL,
    ends_on TEXT NOT NULL,
    sources_json TEXT NOT NULL DEFAULT '[]'
);
CREATE INDEX IF NOT EXISTS result_items_parent ON result_items(analysis_id);
CREATE TABLE IF NOT EXISTS dedup_group_members (
    group_id TEXT NOT NULL,
    item_id TEXT NOT NULL,
    PRIMARY KEY (group_id, item_id)
);
CREATE TABLE IF NOT EXISTS dedup_groups (
    group_id TEXT PRIMARY KEY,
    dedup_id TEXT NOT NULL,
    overview TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS checkpoints (
    checkpoint_id   TEXT PRIMARY KEY,
    task_id         TEXT DEFAULT '',
    checkpoint_json TEXT NOT NULL,
    created_at      TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS token_usage (
    id          INTEGER PRIMARY KEY,
    task_id     TEXT NOT NULL,
    goal_id     TEXT NOT NULL,
    command     TEXT NOT NULL,
    usage_json  TEXT NOT NULL,
    created_at  TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS events (
    seq         INTEGER PRIMARY KEY AUTOINCREMENT,
    ts          TEXT NOT NULL,
    task_id     TEXT DEFAULT '',
    type        TEXT NOT NULL,
    payload_json TEXT DEFAULT '{}'
);

CREATE TABLE IF NOT EXISTS errors (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    task_id      TEXT DEFAULT '',
    url_key      TEXT DEFAULT '',
    stage        TEXT NOT NULL,
    error_type   TEXT NOT NULL,
    attempt      INTEGER DEFAULT 0,
    next_retry_at TEXT,
    created_at   TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS robots_cache (
    domain     TEXT PRIMARY KEY,
    raw        TEXT DEFAULT '',
    fetched_at TEXT NOT NULL,
    ttl        INTEGER DEFAULT 86400
);

"""


class Storage:
    """Store run records in SQLite and fetched files alongside the database."""

    def __init__(self, db_path: str, raw_dir: str):
        self._db_path = db_path
        self._raw_dir = Path(raw_dir)
        self._write_queue: asyncio.Queue[list[tuple[str, tuple[Any, ...]]]] = asyncio.Queue()
        self._writer_task: asyncio.Task[None] | None = None
        self._conn: aiosqlite.Connection | None = None
        self._write_error: sqlite3.Error | None = None

    @classmethod
    def create(cls, base_dir: str | Path) -> Storage:
        """Claim a timestamped run directory, adding a suffix on collision."""
        root = Path(base_dir).resolve()
        root.mkdir(parents=True, exist_ok=True)
        ts = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        run_dir = root / ts
        suffix = 0
        while True:
            try:
                run_dir.mkdir()
                break
            except FileExistsError:
                suffix += 1
                run_dir = root / f"{ts}_{suffix}"

        (run_dir / "raw").mkdir()
        (run_dir / "db").mkdir()
        return cls(str(run_dir / "db" / "crawl.db"), str(run_dir / "raw"))

    @property
    def db_path(self) -> str:
        return self._db_path

    @property
    def raw_dir(self) -> Path:
        return self._raw_dir

    async def start(self) -> None:
        if self._conn is not None:
            return
        self._conn = await aiosqlite.connect(self._db_path)
        # Library users may skip the early attach: cover them here.
        self.attach_log_file()
        await self._conn.executescript(DDL)
        legacy = await self._conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'frontier_snapshots'"
        )
        if await legacy.fetchone() is not None:
            # Copy and remove the legacy table in one transaction, preserving existing checkpoints.
            await self._conn.execute("BEGIN")
            await self._conn.execute(
                "INSERT OR IGNORE INTO checkpoints(checkpoint_id, task_id, checkpoint_json, created_at) "
                "SELECT snapshot_id, task_id, snapshot_json, created_at FROM frontier_snapshots"
            )
            await self._conn.execute("DROP TABLE frontier_snapshots")
        columns = await self._conn.execute("PRAGMA table_info(goals)")
        if "time_policy" not in {r[1] for r in await columns.fetchall()}:
            await self._conn.execute("ALTER TABLE goals ADD COLUMN time_policy TEXT")
        columns = await self._conn.execute("PRAGMA table_info(page_analyses)")
        if "item_count" not in {r[1] for r in await columns.fetchall()}:
            await self._conn.execute("ALTER TABLE page_analyses ADD COLUMN item_count INTEGER")
        columns = await self._conn.execute("PRAGMA table_info(result_items)")
        if "sources_json" not in {r[1] for r in await columns.fetchall()}:
            await self._conn.execute("ALTER TABLE result_items ADD COLUMN sources_json TEXT NOT NULL DEFAULT '[]'")
        await self._conn.commit()
        self._conn.row_factory = aiosqlite.Row
        self._writer_task = asyncio.create_task(self._write_loop())

    def attach_log_file(self) -> None:
        """Write logs to the run dir's log file (idempotent per path).

        The CLI calls this right after the run dir exists, so pre-run
        logs (the Goal Enhancer) land in the file too.
        """
        from crawlme.logging import to_file

        to_file(str(Path(self._db_path).parent.parent / "log"))

    async def flush(self) -> None:
        """Commit queued results and their checkpoint, surfacing any failed writes."""
        await self._write_queue.join()
        if self._write_error is not None:
            raise RuntimeError("database write failed; checkpoint was not saved") from self._write_error
        if self._conn is not None:
            await self._conn.commit()

    async def close(self) -> None:
        if self._writer_task:
            await self._write_queue.join()
            self._writer_task.cancel()
            try:
                await self._writer_task
            except asyncio.CancelledError:
                pass
        if self._conn:
            try:
                if self._write_error is not None:
                    raise RuntimeError("database write failed") from self._write_error
                await self._conn.commit()
            finally:
                # Closing also rolls back any uncommitted transaction.
                await self._conn.close()
                self._conn = None

    async def _write_loop(self) -> None:
        batch = 0
        while True:
            statements = await self._write_queue.get()
            try:
                if self._conn and self._write_error is None:
                    if not self._conn.in_transaction:
                        await self._conn.execute("BEGIN")
                    await self._conn.execute("SAVEPOINT queued_write")
                    try:
                        for sql, params in statements:
                            await self._conn.execute(sql, params)
                    except sqlite3.Error:
                        await self._conn.execute("ROLLBACK TO queued_write")
                        raise
                    finally:
                        await self._conn.execute("RELEASE queued_write")
                    batch += 1
                    # Commit every 200 writes to avoid thrashing SQLite.
                    if batch >= 200:
                        await self._conn.commit()
                        batch = 0
            except sqlite3.Error as exc:
                self._write_error = exc
                if self._conn is not None:
                    await self._conn.rollback()
                # Keep the writer alive and complete queue items so close() cannot deadlock.
                logger.exception("db.write_failed sql=%s", statements[0][0].split("(", 1)[0].strip())
            finally:
                self._write_queue.task_done()

    def _enqueue_write(self, sql: str, params: tuple[Any, ...]) -> None:
        self._write_queue.put_nowait([(sql, params)])

    async def _execute_now(self, sql: str, params: tuple[Any, ...] = ()) -> aiosqlite.Cursor:
        assert self._conn is not None
        return await self._conn.execute(sql, params)

    async def dedup_inputs(self, goal_id: str) -> list[dict[str, Any]]:
        await self._write_queue.join()
        cur = await self._execute_now(
            queries.item_dedup_query(),
            (goal_id,),
        )
        return [queries.dedup_input(dict(row)) for row in await cur.fetchall()]

    async def save_groups(self, goal_id: str, fingerprint: str, groups: list[dict[str, Any]], *, model: str) -> None:
        """Publish a complete grouping atomically after analysis writes have settled."""
        import uuid

        await self._write_queue.join()
        assert self._conn is not None
        await self._conn.commit()
        dedup_id = uuid.uuid4().hex
        try:
            await self._conn.execute("BEGIN")
            await self._conn.execute(
                "INSERT INTO dedup_snapshots VALUES (?, ?, ?, ?, ?, ?)",
                (
                    dedup_id,
                    goal_id,
                    fingerprint,
                    "items",  # Group members are result item IDs.
                    model,
                    datetime.datetime.now(datetime.timezone.utc).isoformat(),
                ),
            )
            for group in groups:
                group_id = uuid.uuid4().hex
                await self._conn.execute(
                    "INSERT INTO dedup_groups VALUES (?, ?, ?)", (group_id, dedup_id, group["overview"])
                )
                await self._conn.executemany(
                    "INSERT INTO dedup_group_members VALUES (?, ?)",
                    [(group_id, member) for member in group["members"]],
                )
            await self._conn.commit()
        except BaseException:
            await self._conn.rollback()
            raise

    # raw HTML -----------------------------------------------------------

    def raw_html_path(self, url_key: str, fetch_id: str) -> str:
        return str(self._raw_dir / url_key / f"{fetch_id}.html")

    def save_raw_html(self, url_key: str, fetch_id: str, content: bytes) -> str:
        path = Path(self.raw_html_path(url_key, fetch_id))
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)
        return str(path)

    def payload_path(self, url_key: str, fetch_id: str, index: int) -> str:
        return str(self._raw_dir / url_key / f"{fetch_id}.payload.{index}")

    def save_payload(self, url_key: str, fetch_id: str, index: int, content: bytes) -> str:
        """Store one kept sub-response beside the page that fetched it."""
        path = Path(self.payload_path(url_key, fetch_id, index))
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)
        return str(path)

    # goals --------------------------------------------------------

    def save_goal(self, goal_json: dict[str, Any]) -> None:
        self._enqueue_write(
            "INSERT OR REPLACE INTO goals(goal_id, prompt, goal_statement, keywords, since, "
            "max_pages, max_tokens, max_duration_sec, "
            "relevance_threshold, depth_limit, domain_budget, extraction_spec, time_policy, created_at) "
            "VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                goal_json["goal_id"],
                goal_json["prompt"],
                goal_json.get("goal_statement", ""),
                json.dumps(goal_json.get("keywords", [])),
                goal_json.get("since"),
                goal_json.get("max_pages", DEFAULTS.max_pages),
                goal_json.get("max_tokens", DEFAULTS.max_tokens),
                goal_json.get("max_duration_sec", DEFAULTS.max_duration_sec),
                goal_json.get("relevance_threshold", DEFAULTS.relevance_threshold),
                goal_json.get("depth_limit", DEFAULTS.depth_limit),
                goal_json.get("domain_budget", DEFAULTS.domain_budget),
                json.dumps(goal_json.get("extraction_spec")),
                goal_json.get("time_policy"),
                goal_json.get("created_at", ""),
            ),
        )

    async def get_goal(self, goal_id: str) -> dict[str, Any] | None:
        cur = await self._execute_now("SELECT * FROM goals WHERE goal_id = ?", (goal_id,))
        row = await cur.fetchone()
        return dict(row) if row else None

    # tasks --------------------------------------------------------

    def save_task(self, task_json: dict[str, Any]) -> None:
        self._enqueue_write(
            "INSERT OR REPLACE INTO tasks(task_id, goal_id, state, counters, "
            "start_at, end_at, stopping_reason) "
            "VALUES(?, ?, ?, ?, ?, ?, ?)",
            (
                task_json["task_id"],
                task_json.get("goal_id", ""),
                task_json.get("state", "CREATED"),
                json.dumps(task_json.get("counters", {})),
                task_json.get("start_at", ""),
                task_json.get("end_at"),
                task_json.get("stopping_reason"),
            ),
        )

    async def get_task(self, task_id: str) -> dict[str, Any] | None:
        cur = await self._execute_now("SELECT * FROM tasks WHERE task_id = ?", (task_id,))
        row = await cur.fetchone()
        return dict(row) if row else None

    # pages --------------------------------------------------------------

    def save_page(self, page: Page) -> None:
        self._enqueue_write(
            "INSERT OR REPLACE INTO pages(page_id, url_key, url_json, raw_html_path, "
            "title, markdown, plain_text, metadata_json, text_hash, text_len, "
            "published_at, extracted_at, extraction_status) "
            "VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                page.page_id,
                page.url_key,
                json.dumps(page.url.model_dump()),
                page.raw_html_path,
                page.title,
                page.markdown,
                page.plain_text,
                json.dumps({**page.metadata, "sources": [source.model_dump(mode="json") for source in page.sources]}),
                page.text_hash,
                page.text_len,
                page.published_at.isoformat() if page.published_at else "",
                page.extracted_at.isoformat() if page.extracted_at else "",
                page.extraction_status,
            ),
        )

    async def get_page(self, page_id: str) -> dict[str, Any] | None:
        cur = await self._execute_now("SELECT * FROM pages WHERE page_id = ?", (page_id,))
        row = await cur.fetchone()
        return dict(row) if row else None

    async def get_pages_by_url_key(self, url_key: str) -> list[dict[str, Any]]:
        cur = await self._execute_now("SELECT * FROM pages WHERE url_key = ? ORDER BY extracted_at", (url_key,))
        return [dict(r) for r in await cur.fetchall()]

    async def count_pages(self) -> int:
        cur = await self._execute_now("SELECT COUNT(*) FROM pages")
        row = await cur.fetchone()
        assert row is not None
        return int(row[0])

    async def list_pages(self, limit: int | None = None) -> list[dict[str, Any]]:
        """Read pages in fetch order, optionally stopping after the requested count."""
        cur = await self._execute_now(queries.PAGES + " LIMIT ?", (-1 if limit is None else limit,))
        return [dict(r) for r in await cur.fetchall()]

    # url_candidates -----------------------------------------------------

    def save_link(self, candidate: Candidate) -> None:
        """Persist one discovered link (the pre-fetch business card)."""
        self._enqueue_write(
            "INSERT OR REPLACE INTO url_candidates(link_id, url_key, url_json, "
            "anchor, snippet, parent_heading, position, "
            "source_url_key, depth, text, posted_at, signals_json, status, discovered_at) "
            "VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                candidate.candidate_id,
                candidate.url.url_key,
                json.dumps(candidate.url.model_dump()),
                candidate.anchor,
                candidate.snippet,
                candidate.parent_heading,
                candidate.position,
                candidate.source_url_key,
                candidate.depth,
                candidate.text,
                candidate.posted_at.isoformat() if candidate.posted_at else "",
                json.dumps(candidate.signals),
                candidate.status,
                candidate.discovered_at.isoformat() if candidate.discovered_at else "",
            ),
        )

    async def get_link(self, link_id: str) -> dict[str, Any] | None:
        cur = await self._execute_now("SELECT * FROM url_candidates WHERE link_id = ?", (link_id,))
        row = await cur.fetchone()
        return dict(row) if row else None

    # rank_decisions -----------------------------------------------------

    def save_rank_decision(self, rd: RankDecision) -> None:
        self._enqueue_write(
            "INSERT OR REPLACE INTO rank_decisions(candidate_id, url_key, priority, "
            "dropped, rationale, ranker, tokens_used, decided_at) "
            "VALUES(?, ?, ?, ?, ?, ?, ?, ?)",
            (
                rd.candidate_id,
                rd.url_key,
                rd.priority,
                1 if rd.dropped else 0,
                rd.rationale,
                rd.ranker,
                rd.tokens_used,
                rd.decided_at.isoformat(),
            ),
        )

    async def get_rank_decision(self, candidate_id: str) -> dict[str, Any] | None:
        cur = await self._execute_now("SELECT * FROM rank_decisions WHERE candidate_id = ?", (candidate_id,))
        row = await cur.fetchone()
        return dict(row) if row else None

    async def get_rank_decisions_by_url_key(self, url_key: str) -> list[dict[str, Any]]:
        cur = await self._execute_now("SELECT * FROM rank_decisions WHERE url_key = ? ORDER BY decided_at", (url_key,))
        return [dict(r) for r in await cur.fetchall()]

    # page_analyses ------------------------------------------------------

    def save_analysis(self, analysis_json: dict[str, Any]) -> None:
        items = analysis_json.get("items")
        statements: list[tuple[str, tuple[Any, ...]]] = [
            (
                (
                    "INSERT OR REPLACE INTO page_analyses(analysis_id, page_id, url_key, goal_id, "
                    "classification, relevance_score, starts_on, ends_on, summary, structured_data, "
                    "extracted_json, tags_json, feedback_json, model, prompt_version, spec_version, "
                    "tokens_used, analyzed_at, item_count) "
                    "VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)"
                ),
                (
                    analysis_json["analysis_id"],
                    analysis_json.get("page_id", ""),
                    analysis_json.get("url_key", ""),
                    analysis_json.get("goal_id", ""),
                    analysis_json.get("classification", "UNKNOWN"),
                    analysis_json.get("relevance_score", 0.0),
                    analysis_json.get("starts_on") or "",
                    analysis_json.get("ends_on") or "",
                    analysis_json.get("summary"),
                    json.dumps(analysis_json.get("structured_data", {})),
                    json.dumps(analysis_json.get("extracted", {})),
                    json.dumps(analysis_json.get("tags", [])),
                    # The schema field is "feedback"; a plain model dump
                    # carries it under that key (never "feedback_json").
                    json.dumps(analysis_json.get("feedback", {})),
                    analysis_json.get("model", ""),
                    "",  # Reserved legacy column.
                    analysis_json.get("spec_version", ""),
                    analysis_json.get("tokens_used", 0),
                    analysis_json.get("analyzed_at", ""),
                    len(items) if items is not None else None,
                ),
            )
        ]
        statements.append(("DELETE FROM result_items WHERE analysis_id = ?", (analysis_json["analysis_id"],)))
        for item in items or []:
            statements.append(
                (
                    (
                        "INSERT INTO result_items (item_id, analysis_id, summary, relevance_score, evidence_json, "
                        "extracted_json, tags_json, starts_on, ends_on, sources_json) "
                        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)"
                    ),
                    (
                        item["item_id"],
                        analysis_json["analysis_id"],
                        item["summary"],
                        item.get("relevance_score", 0.0),
                        json.dumps(item.get("evidence", [])),
                        json.dumps(item.get("extracted", {})),
                        json.dumps(item.get("tags", [])),
                        item.get("starts_on") or "",
                        item.get("ends_on") or "",
                        json.dumps(item.get("sources", [])),
                    ),
                )
            )
        self._write_queue.put_nowait(statements)

    async def get_analyses_by_url_key(self, url_key: str) -> list[dict[str, Any]]:
        cur = await self._execute_now("SELECT * FROM page_analyses WHERE url_key = ? ORDER BY analyzed_at", (url_key,))
        return [dict(r) for r in await cur.fetchall()]

    async def has_analysis(
        self,
        url_key: str,
        goal_id: str,
        model: str = "",
        spec_version: str = "",
    ) -> bool:
        """Check (url_key, goal_id, spec_version, model). An empty model matches any."""
        cur = await self._execute_now(
            "SELECT model FROM page_analyses WHERE url_key = ? AND goal_id = ? AND spec_version = ?",
            (url_key, goal_id, spec_version),
        )
        rows = [dict(r) for r in await cur.fetchall()]
        if model == "":
            return bool(rows)
        return any(r["model"] == model for r in rows)

    async def list_goals(self) -> list[dict[str, Any]]:
        """All goal rows of the run, oldest first (the inspect reader)."""
        cur = await self._execute_now(queries.GOALS)
        return [dict(r) for r in await cur.fetchall()]

    async def list_analyses(self, goal_id: str = "") -> list[dict[str, Any]]:
        """Analyses of the run, optionally filtered to one goal (inspect)."""
        if goal_id:
            cur = await self._execute_now(
                "SELECT * FROM page_analyses WHERE goal_id = ? ORDER BY analyzed_at", (goal_id,)
            )
        else:
            cur = await self._execute_now(queries.ANALYSES)
        return [dict(r) for r in await cur.fetchall()]

    # checkpoints -------------------------------------------------

    def save_checkpoint(self, checkpoint: dict[str, Any]) -> None:
        self._enqueue_write(
            "INSERT OR REPLACE INTO checkpoints(checkpoint_id, task_id, "
            "checkpoint_json, created_at) VALUES(?, ?, ?, ?)",
            (
                checkpoint["checkpoint_id"],
                checkpoint.get("task_id", ""),
                json.dumps(checkpoint.get("checkpoint_json", {})),
                checkpoint.get("created_at", ""),
            ),
        )

    async def get_checkpoint(self, checkpoint_id: str) -> str | None:
        cur = await self._execute_now(queries.CHECKPOINT, (checkpoint_id,))
        row = await cur.fetchone()
        return str(row[0]) if row is not None else None

    # token usage --------------------------------------------------------

    def save_token_usage(self, task_id: str, goal_id: str, command: str, usage: dict[str, Any]) -> None:
        self._enqueue_write(
            "INSERT INTO token_usage(task_id, goal_id, command, usage_json, created_at) VALUES(?, ?, ?, ?, ?)",
            (task_id, goal_id, command, json.dumps(usage), datetime.datetime.now(datetime.timezone.utc).isoformat()),
        )

    # events -------------------------------------------------------------

    def save_event(self, event_json: dict[str, Any]) -> None:
        self._enqueue_write(
            "INSERT INTO events(ts, task_id, type, payload_json) VALUES(?, ?, ?, ?)",
            (
                event_json.get("ts", ""),
                event_json.get("task_id", ""),
                event_json["type"],
                json.dumps(event_json.get("payload", {})),
            ),
        )

    async def get_events_after(self, task_id: str, after_seq: int = 0) -> list[dict[str, Any]]:
        cur = await self._execute_now(
            "SELECT * FROM events WHERE task_id = ? AND seq > ? ORDER BY seq",
            (task_id, after_seq),
        )
        return [dict(r) for r in await cur.fetchall()]

    # errors -------------------------------------------------------------

    def save_error(self, error_json: dict[str, Any]) -> None:
        self._enqueue_write(
            "INSERT INTO errors(task_id, url_key, stage, error_type, attempt, "
            "next_retry_at, created_at) VALUES(?, ?, ?, ?, ?, ?, ?)",
            (
                error_json.get("task_id", ""),
                error_json.get("url_key", ""),
                error_json["stage"],
                error_json["error_type"],
                error_json.get("attempt", 0),
                error_json.get("next_retry_at"),
                error_json.get("created_at", ""),
            ),
        )

    async def get_errors_by_task(self, task_id: str) -> list[dict[str, Any]]:
        cur = await self._execute_now("SELECT * FROM errors WHERE task_id = ? ORDER BY id", (task_id,))
        return [dict(r) for r in await cur.fetchall()]

    async def get_errors_by_url_key(self, url_key: str) -> list[dict[str, Any]]:
        cur = await self._execute_now("SELECT * FROM errors WHERE url_key = ? ORDER BY id", (url_key,))
        return [dict(r) for r in await cur.fetchall()]

    # robots_cache -------------------------------------------------------

    def save_robots(self, robots_json: dict[str, Any]) -> None:
        self._enqueue_write(
            "INSERT OR REPLACE INTO robots_cache(domain, raw, fetched_at, ttl) VALUES(?, ?, ?, ?)",
            (
                robots_json["domain"],
                robots_json.get("raw", ""),
                robots_json.get("fetched_at", ""),
                robots_json.get("ttl", 86400),
            ),
        )

    async def get_robots(self, domain: str) -> dict[str, Any] | None:
        cur = await self._execute_now("SELECT * FROM robots_cache WHERE domain = ?", (domain,))
        row = await cur.fetchone()
        return dict(row) if row else None
