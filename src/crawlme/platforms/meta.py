"""Platform dependencies and session requirements."""

import json
import shlex
from pathlib import Path
from typing import Literal, TypedDict

Operation = Literal["fetch", "search"]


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


def session_path(platform: str) -> str:
    return "./" + SOURCES[platform]["session"]["filename"]


def session_command(platform: str, path: str = "", executable: str = "crawl") -> str:
    return f"{executable} session {shlex.quote(path or session_path(platform))} --feed {platform}"
