"""Editable project defaults backed by crawlme.config.Settings."""

from __future__ import annotations

import math
from pathlib import Path
from typing import TypedDict

from crawlme.config import Settings, env
from crawlme.llm.reasoning import LEVELS
from crawlme.logging.config import LOG_LEVELS

# The editor and its write allowlist share the same field definitions.
GROUPS = {
    "Model limits": {
        "llm_concurrency": "Parallel requests",
        "llm_max_output_tokens": "Output tokens per request",
        "llm_max_batch_chars": "Ranking batch characters",
        "llm_dedup_max_chars": "Dedup input characters",
    },
    "Reasoning effort": {
        f"llm_{stage}_reasoning_effort": stage.title() for stage in ("goal", "seeds", "rank", "analyze", "dedup")
    },
    "Fetching": {
        "fetch_concurrency": "Parallel downloads",
        "fetch_timeout_connect": "Connect timeout (seconds)",
        "fetch_timeout_read": "Read timeout (seconds)",
        "fetch_max_retries": "Retries",
        "browser_max_payload_bytes": "Browser payload (bytes)",
        "feed_scrolls": "Feed scrolls",
        "extract_timeout": "Extraction timeout (seconds)",
    },
    "Discovery": {
        "expand_seeds_count": "Extra seeds",
        "expand_search_count": "Searches per platform",
        "candidate_buffer_size": "Candidate buffer size",
    },
    "Logging": {"log_level": "Level", "log_format": "Format"},
}
FIELDS = {name for fields in GROUPS.values() for name in fields}
ZERO_ALLOWED = {"fetch_max_retries", "feed_scrolls", "expand_seeds_count"}


def _choices(name: str) -> list[str]:
    if name.endswith("_reasoning_effort"):
        return ["", *LEVELS]
    if name == "log_level":
        return list(LOG_LEVELS)
    if name == "log_format":
        return ["console", "json"]
    return []


class Field(TypedDict):
    name: str
    label: str
    value: str
    choices: list[str]
    decimal: bool
    allow_zero: bool


def fields(path: Path) -> dict[str, list[Field]]:
    values = env.read(path)
    groups: dict[str, list[Field]] = {}
    for group, fields in GROUPS.items():
        groups[group] = [
            {
                "name": name,
                "label": label,
                "value": values.get(name, str(Settings.model_fields[name].default)),
                "choices": _choices(name),
                "decimal": Settings.model_fields[name].annotation is float,
                "allow_zero": name in ZERO_ALLOWED,
            }
            for name, label in fields.items()
        ]
    return groups


def save(path: Path, data: dict[str, str]) -> None:
    env.validate(data, FIELDS)
    for name, value in data.items():
        choices = _choices(name)
        if choices:
            valid = value in choices
        else:
            try:
                number = float(value) if Settings.model_fields[name].annotation is float else int(value)
                valid = math.isfinite(number) and (number >= 0 if name in ZERO_ALLOWED else number > 0)
            except (ValueError, OverflowError):
                valid = False
        if not valid:
            raise ValueError(f"Invalid value for {name.upper()}.")
    with env.lock:
        env.write(path, {name.upper(): value for name, value in data.items()})
