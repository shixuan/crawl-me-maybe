"""Editable project defaults backed by crawlme.config.Settings."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from crawlme.config import Settings, env
from crawlme.llm.reasoning import LEVELS
from crawlme.logging.config import LOG_LEVELS

FIELDS = {
    "llm_concurrency",
    "llm_max_output_tokens",
    "llm_max_batch_chars",
    "llm_dedup_max_chars",
    "llm_goal_reasoning_effort",
    "llm_seeds_reasoning_effort",
    "llm_rank_reasoning_effort",
    "llm_analyze_reasoning_effort",
    "llm_dedup_reasoning_effort",
    "fetch_concurrency",
    "fetch_timeout_connect",
    "fetch_timeout_read",
    "fetch_max_retries",
    "browser_max_payload_bytes",
    "feed_scrolls",
    "extract_timeout",
    "expand_seeds_count",
    "expand_search_count",
    "candidate_buffer_size",
    "log_level",
    "log_format",
}
_SCHEMA = Settings.model_json_schema()["properties"]


def _choices(name: str) -> list[str]:
    if name.endswith("_reasoning_effort"):
        return ["", *LEVELS]
    if name == "log_level":
        return list(LOG_LEVELS)
    if name == "log_format":
        return ["console", "json"]
    return []


def rules(name: str) -> dict[str, Any]:
    schema = _SCHEMA[name]
    return {key: schema.get(key) for key in ("type", "minimum", "exclusiveMinimum", "maximum")}


def fields(path: Path) -> dict[str, dict[str, Any]]:
    values = env.read(path)
    return {
        name: {
            **rules(name),
            "value": values.get(name, str(Settings.model_fields[name].default)),
            "choices": _choices(name),
        }
        for name in FIELDS
    }


def save(path: Path, data: dict[str, str]) -> None:
    if not data.keys() <= FIELDS:
        raise ValueError("Unknown or missing settings.")
    for name, value in data.items():
        if (choices := _choices(name)) and value not in choices:
            raise ValueError(f"Invalid value for {name.upper()}.")
    env.update(path, data)
