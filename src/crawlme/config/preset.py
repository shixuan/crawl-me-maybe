"""Named run configurations stored independently of run databases."""

import json
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from crawlme.config.settings import PRESET_FIELDS, Settings

_ROOT = Path(".crawlme/presets")


def _valid_name(name: str) -> bool:
    return bool(name) and name[0].isalnum() and all(c.isalnum() or c in "_-" for c in name)


def _path(name: str) -> Path:
    if not _valid_name(name):
        raise ValueError("Start preset names with a letter or digit and use only letters, digits, '-' or '_'.")
    path = _ROOT / f"{name}.json"
    if path.is_symlink():
        raise ValueError(f"Preset {name!r} is a symbolic link.")
    return path


def names() -> list[str]:
    if not _ROOT.exists():
        return []
    return sorted(
        path.stem
        for path in _ROOT.iterdir()
        if path.suffix == ".json" and _valid_name(path.stem) and not path.is_symlink() and path.is_file()
    )


def load(name: str) -> dict[str, Any]:
    """Validate explicit fields without copying environment values into the preset."""
    try:
        data = json.loads(_path(name).read_bytes())
    except FileNotFoundError as exc:
        raise ValueError(f"Preset {name!r} not found.") from exc
    except OSError as exc:
        raise ValueError(f"Cannot read preset {name!r}: {exc}") from exc
    except (UnicodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"Preset {name!r} contains invalid JSON.") from exc
    if not isinstance(data, dict):
        raise ValueError(f"Preset {name!r} must be a JSON object.")
    if unsupported := data.keys() - PRESET_FIELDS:
        raise ValueError(f"Preset {name!r} contains unsupported settings: {', '.join(sorted(unsupported))}")
    if not isinstance(data.get("prompt"), str) or not data["prompt"].strip():
        raise ValueError(f"Preset {name!r} needs a prompt.")
    try:
        Settings(**data)
    except ValidationError as exc:
        errors = "; ".join(f"{e['loc'][0]}: {e['msg']}" for e in exc.errors(include_input=False))
        raise ValueError(f"Preset {name!r} contains invalid settings: {errors}") from exc
    return data


def save(name: str, settings: Settings) -> Path:
    path = _path(name)
    if not settings.prompt.strip():
        raise ValueError("Cannot save a preset without a prompt.")
    content = json.dumps(settings.preset_dump(), ensure_ascii=False, indent=2)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("x", encoding="utf-8") as file:
            file.write(content + "\n")
    except FileExistsError as exc:
        raise ValueError(f"Preset {name!r} already exists. Choose another name or delete it first.") from exc
    except OSError as exc:
        raise ValueError(f"Cannot save preset {name!r}: {exc}") from exc
    return path


def delete(name: str) -> None:
    try:
        _path(name).unlink()
    except FileNotFoundError as exc:
        raise ValueError(f"Preset {name!r} not found.") from exc
