"""Translate the local crawl form into arguments for the installed CLI."""

from __future__ import annotations

import asyncio
import json
from collections.abc import Container
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from crawlme.config import Settings, preset
from crawlme.config.session import session_options
from crawlme.errors import Error
from crawlme.logging.config import LOG_LEVELS
from crawlme.platforms import FEEDS, SOURCES
from crawlme.ui import ROOT

# Only these inputs can cross the process boundary. The server owns all paths.
_LIMITS = {
    "page-budget": ("pages", "max_pages"),
    "token-budget": ("tokens", "max_tokens"),
    "time-budget": ("seconds", "max_duration_sec"),
    "max-relevant": ("relevant pages", "max_relevant"),
    "depth-limit": ("link depth", "depth_limit"),
    "domain-budget": ("pages per domain", "domain_budget"),
}
_SWITCHES = {"expand-seeds": "expand_seeds", "ignore-robots": "ignore_robots", "recall": "recall"}
_CHOICES = {
    "fetcher": ("http", "browser"),
    "analysis": ("on", "off"),
    "dedup": ("on", "off"),
    "log-level": LOG_LEVELS,
}
_FIELDS = {
    "preset",
    "save-preset",
    "update-preset",
    "draining",
    "seed-file",
    "prompt",
    "seeds",
    "platform",
    "session",
    "since",
    "allowed-domains",
    "analyzer-max-chars",
}
_ALLOWED = _FIELDS.union(_LIMITS, _CHOICES, _SWITCHES)


def options() -> dict[str, Any]:
    settings = Settings(_env_file=ROOT / ".env")  # type: ignore[call-arg]  # BaseSettings runtime argument
    return {
        "platforms": {name: SOURCES[name]["label"] for name in FEEDS},
        "sessions": session_options(ROOT),
        "presets": preset.names(),
        "limits": {
            flag: {"label": label, "default": getattr(settings, field)} for flag, (label, field) in _LIMITS.items()
        },
        "choices": _CHOICES,
        "switches": {flag: getattr(settings, field) for flag, field in _SWITCHES.items()},
        "analyzer_chars": settings.analyzer_max_chars,
    }


def _preset_form(cfg: Settings) -> dict[str, Any]:
    """Project the saved task onto the same controls as a fresh crawl."""
    return {
        "prompt": cfg.prompt,
        "seeds": "\n".join(cfg.seeds),
        "platform": cfg.search_platforms,
        "session": cfg.browser_storage_state,
        "since": cfg.since or "",
        "allowed-domains": ", ".join(cfg.allowed_domains or []),
        "fetcher": cfg.fetcher,
        "analysis": "on" if cfg.analysis_enabled else "off",
        "dedup": "on" if cfg.dedup_enabled else "off",
        "log-level": cfg.log_level,
        "analyzer-max-chars": cfg.analyzer_max_chars,
        **{flag: getattr(cfg, field) for flag, (_, field) in _LIMITS.items()},
        **{flag: getattr(cfg, field) for flag, field in _SWITCHES.items()},
    }


def manage_preset(data: dict[str, Any], results: Path) -> dict[str, Any]:
    action = data.get("action")
    name = data.get("name")
    if not isinstance(name, str) or not name:
        raise ValueError("Enter a preset name.")
    if action == "load":
        return _preset_form(Settings(**preset.load(name)))
    if action == "delete":
        preset.delete(name)
        return {"presets": preset.names()}
    if action == "save":
        from crawlme.checkpoint import load_settings

        task = data.get("task")
        if not isinstance(task, str) or not task:
            raise ValueError("Choose a previous run.")
        try:
            cfg = asyncio.run(load_settings(results, task))
        except Error as error:
            raise ValueError(str(error)) from error
        preset.save(name, cfg)
        return {"presets": preset.names(), "form": _preset_form(cfg)}
    raise ValueError("Unknown preset action.")


def _names(value: object, allowed: Container[str]) -> list[str]:
    if not isinstance(value, list) or any(not isinstance(item, str) or item not in allowed for item in value):
        raise ValueError("Choose a listed platform or saved session.")
    return list(dict.fromkeys(value))


def _seed_args(data: dict[str, Any], seed_path: Path | None) -> list[str]:
    args: list[str] = []
    seeds = [part.strip() for part in data.get("seeds", "").replace(",", "\n").splitlines() if part.strip()]
    if "seed-file" in data:
        if seeds or seed_path is None:
            raise ValueError("Choose either a JSON file or manual seed URLs.")
        content = data["seed-file"]
        urls = content.get("seeds") if isinstance(content, dict) else content
        domains = content.get("allowed_domains", []) if isinstance(content, dict) else []
        if not isinstance(urls, list) or not urls or not all(isinstance(url, str) for url in urls):
            raise ValueError("Choose a JSON array of URLs or an object with a non-empty seeds array.")
        seeds = urls
        if not isinstance(domains, list) or not all(isinstance(domain, str) for domain in domains):
            raise ValueError("allowed_domains must be an array of domain names.")
    for seed in seeds:
        url = urlsplit(seed)
        if (
            not seed.lower().startswith(("http://", "https://"))
            or any(char.isspace() for char in seed)
            or not url.hostname
            or url.username is not None
        ):
            raise ValueError("Enter HTTP or HTTPS seed URLs without credentials.")
    platforms = _names(data.get("platform", []), FEEDS)
    if seeds and platforms:
        raise ValueError("Search platforms are inferred from your seeds.")
    if seed_path is not None and "seed-file" in data:
        seed_path.write_text(json.dumps(data["seed-file"]), encoding="utf-8")
        args.append(f"--seeds={seed_path}")
    elif seeds:
        args.append("--seeds=" + ",".join(seeds))
    elif data.get("preset"):
        args.append("--seeds=")
    if platforms or data.get("preset"):
        args.append("--platform=" + ",".join(platforms))
    if not seeds and not platforms and data.get("expand-seeds") != "on":
        raise ValueError("Enter seed URLs, choose a JSON file or enable seed expansion.")

    return args


def _session_args(data: dict[str, Any]) -> list[str]:
    args = []
    sessions = session_options(ROOT)
    for name in _names(data.get("session", []), sessions):
        if not sessions[name]["exists"]:
            raise ValueError("The selected session is missing. Create it on the sessions page.")
        args.append("--session=" + sessions[name]["path"])
    return args


def _saved_run(data: dict[str, Any], results: Path, fields: set[str]) -> dict[str, Any]:
    from crawlme.ui.dashboard.reader import list_runs

    if not data.keys() <= {"task", "log-level", "max-tokens", *fields}:
        raise ValueError("Unknown run option.")
    if any(not isinstance(value, str) or "\0" in value for value in data.values()):
        raise ValueError("Invalid run option.")
    run = next((row for row in list_runs(results) if row["task_id"] == data.get("task")), None)
    if not run or run["state"] != "COMPLETED":
        raise ValueError("Choose a completed run.")
    return run


def dedup_arguments(data: dict[str, Any], results: Path) -> tuple[list[str], dict[str, Any]]:
    from crawlme.ui.dashboard.reader import goal_prompt

    run = _saved_run(data, results, {"goal"})
    goal = data.get("goal", run["goal_id"])
    prompt = goal_prompt(results / run["run"], goal)
    args = ["dedup", run["task_id"], f"--goal={goal}", f"--result-dir={results}"]
    return args + _job_options(data), {**run, "goal_id": goal, "prompt": prompt}


def replay_arguments(data: dict[str, Any], results: Path) -> tuple[list[str], dict[str, Any]]:
    from crawlme.goals import Goal

    switches = ("force", "reextract")
    run = _saved_run(data, results, {"prompt", "dedup", "limit", "analyzer-max-chars", *switches})
    args = ["replay", run["task_id"]]
    prompt = data.get("prompt", run["prompt"]).strip()
    if not prompt:
        raise ValueError("Enter a goal.")
    if prompt != run["prompt"].strip():
        args.append(f"--prompt={prompt}")
        run = {**run, "prompt": prompt, "goal_id": Goal(prompt=prompt).goal_id}
    for flag in switches:
        if flag in data:
            if data[flag] != "on":
                raise ValueError(f"Invalid {flag} switch.")
            args.append(f"--{flag}")
    return args + _job_options(data, "limit", "analyzer-max-chars", "dedup"), run


def _job_options(data: dict[str, Any], *extra: str) -> list[str]:
    args = []
    for flag in ("max-tokens", "log-level", *extra):
        value = data.get(flag, "").strip()
        if not value:
            continue
        if flag not in _CHOICES and not (value.isascii() and value.isdecimal() and int(value) > 0):
            raise ValueError(f"Enter a positive integer for {flag}.")
        if flag in _CHOICES and value not in _CHOICES[flag]:
            raise ValueError(f"Invalid {flag} option.")
        args.append(f"--{flag}={value}")
    return args


def resume_arguments(data: dict[str, Any], results: Path) -> tuple[list[str], dict[str, Any]]:
    from crawlme.ui.dashboard.reader import list_runs

    if not data.keys() <= {"task", "session", "log-level"}:
        raise ValueError("Unknown resume option.")
    runs = list_runs(results, resumable_only=True)
    run = next((row for row in runs if row["task_id"] == data.get("task")), None)
    if not run:
        raise ValueError("Choose an inactive run with a compatible checkpoint.")
    args = ["resume", run["task_id"], f"--result-dir={results.absolute()}", *_session_args(data)]
    if level := data.get("log-level"):
        if level not in LOG_LEVELS:
            raise ValueError("Invalid log level.")
        args.append(f"--log-level={level}")
    return args, run


def arguments(data: dict[str, Any], results: Path, seed_path: Path | None = None) -> list[str]:
    if not data.keys() <= _ALLOWED:
        raise ValueError("Unknown crawl option.")
    for key, value in data.items():
        if key not in {"session", "platform", "seed-file"} and (not isinstance(value, str) or "\0" in value):
            raise ValueError("Invalid crawl option.")
    prompt = data.get("prompt", "").strip()
    if not prompt:
        raise ValueError("Enter a crawl goal.")
    args = ["run", "--print-start", f"--result-dir={results.absolute()}"]
    if name := data.get("preset"):
        args.append(f"--preset={name}")
    save = data.get("save-preset", "").strip()
    if "update-preset" in data:
        if data["update-preset"] != "on" or not name or save:
            raise ValueError("Select a preset to update and leave the new name blank.")
        args.append("--update-preset")
    elif save:
        args.append(f"--save-preset={save}")
    args.extend(_seed_args(data, seed_path))
    if data.get("preset") and data.get("session") == []:
        args.append("--session=")
    args.extend(_session_args(data))
    if "draining" in data:
        if data["draining"] != "on":
            raise ValueError("Invalid draining switch.")
        args.append("--draining")
    for flag in _SWITCHES:
        if flag not in data:
            continue
        value = data[flag]
        if value not in ("on", "off"):
            raise ValueError(f"Invalid {flag} switch.")
        if flag == "expand-seeds" and data.get("platform"):
            if value == "off":
                raise ValueError("Platform search requires seed expansion.")
            continue
        args.append(f"--{flag}" if value == "on" else f"--no-{flag}")
    for flag in (*_LIMITS, "analyzer-max-chars", *_CHOICES, "since", "allowed-domains"):
        value = data.get(flag, "").strip()
        if not value:
            if data.get("preset") and flag in ("since", "allowed-domains") and flag in data:
                content = data.get("seed-file")
                if flag == "allowed-domains" and isinstance(content, dict) and "allowed_domains" in content:
                    continue
                args.append(f"--{flag}=")
            continue
        if flag in _LIMITS or flag == "analyzer-max-chars":
            if not value.isascii() or not value.isdecimal():
                raise ValueError(f"Enter a non-negative integer for {flag}.")
        if flag in _CHOICES and value not in _CHOICES[flag]:
            raise ValueError(f"Invalid {flag} option.")
        args.append(f"--{flag}={value}")
    # The prompt is positional even when the text starts with a dash.
    return [*args, "--", prompt]
