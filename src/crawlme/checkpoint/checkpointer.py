"""Compose crawl checkpoints without depending on the scheduler."""

from __future__ import annotations

import asyncio
import copy
import datetime
import json
from pathlib import Path
from typing import Any

from crawlme.checkpoint.checkpointable import Checkpointable
from crawlme.config.settings import CHECKPOINT_FIELDS, Settings
from crawlme.goals import Goal
from crawlme.persist import Storage
from crawlme.persist.read import read_checkpoint
from crawlme.runtime import Task

VERSION = 3


def _check_version(payload: dict[str, Any]) -> None:
    version = payload.get("version") if isinstance(payload, dict) else None
    if type(version) is not int or version != VERSION:
        raise ValueError(f"unsupported checkpoint version {version!r}; expected {VERSION}")


def decode_checkpoint(raw: str, task_id: str) -> tuple[dict[str, Any], Settings]:
    """Check the format and ownership before restoring settings from a stored snapshot."""
    try:
        payload = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise ValueError(f"Invalid checkpoint for task {task_id}.") from exc
    _check_version(payload)
    task = payload.get("task")
    if not isinstance(task, dict) or task.get("task_id") != task_id:
        raise ValueError(f"Invalid checkpoint for task {task_id}.")
    saved = payload.get("settings")
    if not isinstance(saved, dict) or saved.keys() != CHECKPOINT_FIELDS:
        raise ValueError("Invalid checkpoint settings.")
    return payload, Settings(**saved)


async def load_settings(result_dir: Path, task_id: str) -> Settings:
    """Read the latest task settings without opening a writer or resuming the crawl."""
    raw = await read_checkpoint(result_dir, task_id)
    _, settings = decode_checkpoint(raw, task_id)
    return settings


class Checkpointer:
    def __init__(
        self,
        *,
        storage: Storage,
        settings: Settings,
        frontier: Checkpointable,
        runtime: Checkpointable,
        analysis: Checkpointable | None,
        budget: Checkpointable | None,
        robots: Checkpointable,
        features: dict[str, bool],
    ) -> None:
        self.storage = storage
        self.settings = settings
        self.frontier = frontier
        self.runtime = runtime
        self.analysis = analysis
        self.budget = budget
        self.robots = robots
        self._lock = asyncio.Lock()
        self._goal: Goal | None = None
        self._task: Task | None = None
        self._features = dict(features)

    def bind(self, goal: Goal, task: Task) -> None:
        self._goal, self._task = goal, task

    async def save(self) -> None:
        async with self._lock:
            assert self._goal is not None and self._task is not None
            # No await until the complete state has been detached from live workers.
            frontier = self.frontier.dump()
            frontier["task_id"] = self._task.task_id
            runtime = self.runtime.dump()
            payload = {
                "version": VERSION,
                "frontier": frontier,
                "goal": self._goal.model_dump(mode="json"),
                "task": self._task.model_dump(mode="json"),
                "settings": self.settings.checkpoint_dump(),
                **self._features,
                "robots": self.robots.dump(),
                "state": runtime,
                "retries": self.analysis.dump()["entries"] if self.analysis is not None else [],
                "budget": self.budget.dump() if self.budget is not None else None,
            }
            payload = json.loads(json.dumps(payload))
            for entry in [*payload["state"]["page_states"], *payload["retries"]]:
                if "page" in entry:
                    entry["page"].pop("plain_text", None)
                    entry["page"].pop("markdown", None)
            self.storage.save_checkpoint(
                {
                    "checkpoint_id": f"{self._task.task_id}-latest",
                    "task_id": self._task.task_id,
                    "checkpoint_json": payload,
                    "created_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
                }
            )
            await self.storage.flush()

    async def restore(self, payload: dict[str, Any]) -> None:
        _check_version(payload)
        if payload["retries"] and self.analysis is None:
            raise ValueError("checkpoint needs an analyzer; configure LLM credentials before resuming")
        payload = copy.deepcopy(payload)
        for entry in [*payload["state"]["page_states"], *payload["retries"]]:
            if "page" in entry:
                row = await self.storage.get_page(entry["page"]["page_id"])
                if row is None:
                    raise ValueError("checkpoint references a missing page")
                entry["page"].update(plain_text=row["plain_text"], markdown=row["markdown"])
        self.runtime.restore(payload["state"])
        self.robots.restore(payload["robots"])
        if self.analysis is not None:
            self.analysis.restore({"entries": payload["retries"]})
        # Restore retry ownership before Frontier notifications can prune page context.
        self.frontier.restore(payload["frontier"])
        if self.budget is not None and payload["budget"] is not None:
            self.budget.restore(payload["budget"])
