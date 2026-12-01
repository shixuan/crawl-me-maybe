"""Platform dependencies and session requirements."""

import json
import shlex
from pathlib import Path
from typing import TypedDict


class Session(TypedDict):
    requirement: str
    filename: str


class Source(TypedDict):
    label: str
    extras: list[str]


class SourceConfig(Source, total=False):
    session: Session


SOURCES: dict[str, SourceConfig] = json.loads(
    Path(__file__).with_name("meta.json").read_text(encoding="utf-8")
)


def requires_session(platform: str) -> bool:
    session = SOURCES[platform].get("session")
    return session is not None and session["requirement"] == "required"


def session_path(platform: str) -> str:
    return "./" + SOURCES[platform]["session"]["filename"]


def session_command(platform: str, path: str = "", executable: str = "crawl") -> str:
    return f"{executable} session {shlex.quote(path or session_path(platform))} --feed {platform}"
