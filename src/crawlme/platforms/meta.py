"""Platform dependencies and session requirements."""

import json
import shlex
from pathlib import Path
from typing import Literal, NamedTuple, TypedDict

Operation = Literal["fetch", "search"]


class SessionRequirement(NamedTuple):
    operation: Operation
    domains: tuple[str, ...]


class Session(TypedDict):
    required_for: list[Operation]
    filename: str


class Source(TypedDict):
    label: str
    extras: list[str]


class SourceConfig(Source, total=False):
    session: Session


SOURCES: dict[str, SourceConfig] = json.loads(Path(__file__).with_name("meta.json").read_text(encoding="utf-8"))


def requires_session(platform: str, operation: Operation) -> bool:
    session = SOURCES[platform].get("session")
    return session is not None and operation in session["required_for"]


def resolve_sessions(seeds: list[str], search_platforms: list[str]) -> dict[str, SessionRequirement]:
    """Resolve one requirement per platform, preferring fetch when both operations need login."""
    from crawlme.platforms import ADAPTERS, FEEDS

    required = {}
    for url in seeds:
        for adapter in ADAPTERS:
            if adapter.claims_url(url):
                if requires_session(adapter.PLATFORM, "fetch"):
                    required[adapter.PLATFORM] = SessionRequirement("fetch", (adapter.DOMAIN,))
                break
    for platform in search_platforms:
        if platform not in required and requires_session(platform, "search"):
            required[platform] = SessionRequirement("search", (FEEDS[platform].DOMAIN,))
    return required


def session_path(platform: str) -> str:
    return ".crawlme/" + SOURCES[platform]["session"]["filename"]


def session_command(platform: str, path: str = "", executable: str = "crawl") -> str:
    return f"{executable} session {shlex.quote(path or session_path(platform))} --feed {platform}"
