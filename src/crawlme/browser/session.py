"""Read, validate and merge browser session files."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from crawlme.errors import Error, Kind, Scope


class BrowserSession:
    """Browser data shared by search and fetching, including sessions from multiple files."""

    def __init__(self, storage_state: dict[str, Any]) -> None:
        self.storage_state = storage_state

    @classmethod
    def load(cls, paths: list[str]) -> BrowserSession:
        """Merge session files in order without modifying their contents."""
        if not paths:
            return cls({})
        cookies: dict[tuple[str, str, str, str], dict[str, Any]] = {}
        origins: dict[str, dict[str, Any]] = {}
        for path in paths:
            state = _read(path)
            for cookie in state.get("cookies", []):
                key = (
                    cookie["name"],
                    cookie.get("domain", ""),
                    cookie.get("path", "/"),
                    cookie.get("partitionKey", ""),
                )
                cookies[key] = cookie
            for origin in state.get("origins", []):
                previous = origins.get(origin["origin"], {})
                storage = {item["name"]: item for item in previous.get("localStorage", [])}
                storage.update({item["name"]: item for item in origin.get("localStorage", [])})
                origins[origin["origin"]] = {**previous, **origin, "localStorage": list(storage.values())}
        return cls({"cookies": list(cookies.values()), "origins": list(origins.values())})

    def filter_by_domain(self, domains: tuple[str, ...]) -> BrowserSession:
        """Keep only cookies and origins belonging to the given domains or their subdomains."""
        roots = {domain.lower().strip(".") for domain in domains if domain.strip(".")}

        def matches(host: str) -> bool:
            host = host.lower().strip(".")
            return host in roots or any(host.endswith("." + root) for root in roots)

        origins = []
        for origin in self.storage_state.get("origins", []):
            try:
                host = urlsplit(origin["origin"]).hostname
            except ValueError:
                continue
            if host and matches(host):
                origins.append(origin)
        return BrowserSession(
            {
                "cookies": [
                    cookie for cookie in self.storage_state.get("cookies", []) if matches(cookie.get("domain", ""))
                ],
                "origins": origins,
            }
        )

    def detect_platforms(self, platform_domains: dict[str, tuple[str, ...]]) -> set[str]:
        """Identify platforms with stored data, without verifying login validity."""
        platforms = set()
        for platform, domains in platform_domains.items():
            matched = self.filter_by_domain(domains).storage_state
            if matched["cookies"] or any(origin.get("localStorage") for origin in matched["origins"]):
                platforms.add(platform)
        return platforms


def _read(path: str) -> dict[str, Any]:
    """Load saved session state; reject invalid input instead of silently browsing anonymously."""
    p = Path(path)
    if not p.is_file():
        raise Error(
            f"storage state file not found: {path}",
            source="session",
            code="session_missing",
            scope=Scope.DEPENDENCY,
            kind=Kind.NOT_FOUND,
            details={"path": path},
        )
    try:
        state = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as e:
        raise Error(
            f"storage state file is not readable JSON: {path}",
            source="session",
            code="session_invalid",
            scope=Scope.DEPENDENCY,
            kind=Kind.INVALID_INPUT,
            details={"path": path},
        ) from e
    if not isinstance(state, dict) or not (state.get("cookies") or state.get("origins")):
        raise Error(
            f"storage state file has no cookies or origins: {path}",
            source="session",
            code="session_invalid",
            scope=Scope.DEPENDENCY,
            kind=Kind.INVALID_INPUT,
            details={"path": path},
        )
    try:
        for field in ("cookies", "origins"):
            if not isinstance(state.get(field, []), list):
                raise ValueError
        for cookie in state.get("cookies", []):
            if (
                not isinstance(cookie, dict)
                or not isinstance(cookie.get("name"), str)
                or not isinstance(cookie.get("value"), str)
            ):
                raise ValueError
            if any(not isinstance(cookie.get(key, ""), str) for key in ("domain", "path", "partitionKey")):
                raise ValueError
        for origin in state.get("origins", []):
            if not isinstance(origin, dict) or not isinstance(origin.get("origin"), str):
                raise ValueError
            storage = origin.get("localStorage", [])
            if not isinstance(storage, list) or any(
                not isinstance(item, dict)
                or not isinstance(item.get("name"), str)
                or not isinstance(item.get("value"), str)
                for item in storage
            ):
                raise ValueError
    except ValueError as exc:
        raise Error(
            f"invalid cookies or origins in storage state file: {path}",
            source="session",
            code="session_invalid",
            scope=Scope.DEPENDENCY,
            kind=Kind.INVALID_INPUT,
            details={"path": path},
        ) from exc
    return state
