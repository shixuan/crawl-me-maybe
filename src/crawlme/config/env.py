"""Read and atomically update the project .env across setup entry points."""

from __future__ import annotations

import re
import tempfile
from collections.abc import Mapping, Set
from pathlib import Path
from threading import Lock

lock = Lock()


def read(path: Path) -> dict[str, str]:
    # Initial CLI setup can write an explicit key before dependencies exist.
    from dotenv import dotenv_values

    return {key.lower(): value or "" for key, value in dotenv_values(path, interpolate=False).items()}


def validate(data: Mapping[str, object], allowed: Set[str]) -> None:
    if not data or not data.keys() <= allowed:
        raise ValueError("Unknown or missing settings.")
    for value in data.values():
        if not isinstance(value, str) or any(char in value for char in ("\r", "\n", "\0", "${")):
            raise ValueError("Enter a single, literal value for each field.")


def update(path: Path, changes: dict[str, str]) -> None:
    """Validate the whole edit before writing. Connection changes go through llm.save."""
    from .settings import ENV_FIELDS, Settings

    validate(changes, ENV_FIELDS - {"llm_api_key", "llm_model", "llm_base_url"})
    for name, value in changes.items():
        Settings.parse_value(name, value)
    with lock:
        write(path, {name.upper(): value for name, value in changes.items()})


def write(path: Path, settings: dict[str, str], *, skip_empty_new: bool = False) -> None:
    text = path.read_text(encoding="utf-8") if path.exists() else ""
    original = text
    # Consume quoted multiline values as one assignment so their contents stay intact.
    assignment = re.compile(
        r"""^([ \t]*(?:export[ \t]+)?(?:'([^'\n]+)'|([\w.\-]+))[ \t]*=[ \t]*)"""
        r"""('(?:\\.|[^'\\])*'|"(?:\\.|[^"\\])*"|[^\n]*)""",
        re.MULTILINE,
    )
    values = {key: "'" + value.replace("\\", "\\\\").replace("'", "\\'") + "'" for key, value in settings.items()}
    seen = set()

    def replace(match: re.Match[str]) -> str:
        key = (match[2] or match[3]).upper()
        if key not in values:
            return match[0]
        seen.add(key)
        return match[1] + values[key]

    text = assignment.sub(replace, text)
    for key, value in values.items():
        if key not in seen and (settings[key] or not skip_empty_new):
            if text and not text.endswith("\n"):
                text += "\n"
            text += f"{key}={value}\n"
    if text == original:
        return
    tmp = tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False)
    temporary = Path(tmp.name)
    try:
        with tmp:
            tmp.write(text)
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)
