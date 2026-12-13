"""Read, validate and merge browser session files."""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import TYPE_CHECKING, Any
from urllib.parse import urlsplit

from crawlme.errors import Error, Kind, Scope

if TYPE_CHECKING:
    from crawlme.platforms import SessionRequirement


class BrowserSession:
    """Browser data shared by search and fetching, including sessions from multiple files."""

    def __init__(self, storage_state: dict[str, Any]) -> None:
        self.storage_state = storage_state

    @classmethod
    def prepare(
        cls, paths: list[str], requirements: dict[str, SessionRequirement]
    ) -> tuple[BrowserSession, dict[str, SessionRequirement]]:
        """Load once and check that stored data covers each required platform."""
        session = cls.load(paths)
        available = session.detect_platforms({name: req.domains for name, req in requirements.items()})
        missing = {name: req for name, req in requirements.items() if name not in available}
        return session, missing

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
            if _has_session_data(matched):
                platforms.add(platform)
        return platforms


def _has_session_data(state: dict[str, Any]) -> bool:
    now = time.time()
    return any(c.get("expires", -1) == -1 or c["expires"] > now for c in state.get("cookies", [])) or any(
        origin.get("localStorage") for origin in state.get("origins", [])
    )


def _read(path: str) -> dict[str, Any]:
    """Load saved session state; reject invalid input instead of silently browsing anonymously."""
    p = Path(path)
    if not p.is_file():
        raise Error(
            f"Session file not found: {path}",
            source="session",
            code="session_missing",
            scope=Scope.DEPENDENCY,
            kind=Kind.NOT_FOUND,
            details={"path": path},
        )
    try:
        state = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as e:
        raise Error(
            f"Session file is not readable JSON: {path}",
            source="session",
            code="session_invalid",
            scope=Scope.DEPENDENCY,
            kind=Kind.INVALID_INPUT,
            details={"path": path},
        ) from e
    if not isinstance(state, dict) or not (state.get("cookies") or state.get("origins")):
        raise Error(
            f"Session file has no cookies or origins: {path}",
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
                or not isinstance(cookie.get("expires", -1), (int, float))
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
            f"Invalid cookies or origins in session file: {path}",
            source="session",
            code="session_invalid",
            scope=Scope.DEPENDENCY,
            kind=Kind.INVALID_INPUT,
            details={"path": path},
        ) from exc
    if state.get("cookies") and not _has_session_data(state):
        raise Error(
            f"All cookies in the session file have expired: {path}",
            source="session",
            code="session_invalid",
            scope=Scope.DEPENDENCY,
            kind=Kind.INVALID_INPUT,
            details={"path": path},
        )
    return state
