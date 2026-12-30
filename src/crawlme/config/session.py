"""Local session files for supported platforms."""

from pathlib import Path
from typing import TypedDict

from crawlme.platforms import SOURCES, session_path
from crawlme.platforms.meta import Operation


class SessionOption(TypedDict):
    label: str
    required_for: list[Operation]
    path: str
    exists: bool


def session_options(root: Path) -> dict[str, SessionOption]:
    return {
        name: {
            "label": config["label"],
            "required_for": config["session"]["required_for"],
            "path": session_path(name),
            "exists": (root / session_path(name)).is_file(),
        }
        for name, config in SOURCES.items()
        if "session" in config
    }
