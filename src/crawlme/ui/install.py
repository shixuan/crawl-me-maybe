from __future__ import annotations

import json
import os
import platform
import shlex
import subprocess
import sys
from pathlib import Path
from typing import Any, TypedDict

from . import PYTHON, ROOT

COMPONENTS = {"rss": "RSS feed parser", "browser": "Playwright and the Chromium browser"}


def installed_project() -> dict[str, Any] | None:
    """Return this checkout's project metadata only when its editable install is current."""
    # Called with the project's interpreter so metadata describes the target env.
    from importlib import metadata
    from urllib.parse import urlparse
    from urllib.request import url2pathname

    if sys.version_info >= (3, 11):
        import tomllib
    else:
        from pip._vendor import tomli as tomllib

    project: dict[str, Any] = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    try:
        installed = metadata.distribution(project["name"])
        origin = json.loads(installed.read_text("direct_url.json") or "{}")
    except (metadata.PackageNotFoundError, ValueError):
        return None
    if not origin.get("dir_info", {}).get("editable") or installed.version != project["version"]:
        return None
    if not origin.get("url") or Path(url2pathname(urlparse(origin["url"]).path)).resolve() != ROOT:
        return None
    scripts = {ep.name: ep.value for ep in installed.entry_points if ep.group == "console_scripts"}
    if scripts != project.get("scripts", {}):
        return None
    return project


def dependencies_ready(extras: list[str]) -> bool:
    from importlib import metadata

    from packaging.requirements import Requirement

    project = installed_project()
    if project is None:
        return False
    requirements = list(project["dependencies"])
    for extra in extras:
        requirements.extend(project["optional-dependencies"][extra])
    for item in requirements:
        requirement = Requirement(item)
        if requirement.marker and not requirement.marker.evaluate():
            continue
        if metadata.version(requirement.name) not in requirement.specifier:
            return False
    return subprocess.run([sys.executable, "-m", "pip", "check"], capture_output=True).returncode == 0


def install_step(command: list[str], step: str, hint: str) -> None:
    if __name__ == "__main__":
        display = subprocess.list2cmdline(command) if os.name == "nt" else shlex.join(command)
        print(f"$ {display}", flush=True)
    try:
        subprocess.run(command, check=True)  # noqa: S603
    except (OSError, subprocess.CalledProcessError) as error:
        sys.exit(
            f"{step} failed on {platform.system()} {platform.release()} ({platform.machine()}).\n"
            f"{error}\n{hint} Then retry setup."
        )


class SourceOption(TypedDict):
    label: str
    components: list[str]


def source_options() -> dict[str, SourceOption]:
    from crawlme.platforms import SOURCES

    return {
        name: {"label": source["label"], "components": [COMPONENTS[extra] for extra in source["extras"]]}
        for name, source in SOURCES.items()
    }


def extras_for(sources: list[str]) -> tuple[str, ...]:
    from crawlme.platforms import SOURCES

    if any(not isinstance(name, str) or name not in SOURCES for name in sources):
        raise ValueError("Unknown source.")
    return tuple(sorted({extra for name in sources for extra in SOURCES[name]["extras"]}))


def install(extras: tuple[str, ...]) -> None:
    """Install into the checkout's environment, independently of the selection UI."""
    python = str(PYTHON)
    venv = ROOT / ".venv"
    if os.path.lexists(venv):
        if not (venv / "pyvenv.cfg").is_file():
            sys.exit("The existing .venv is not a virtual environment. Rename it before retrying.")
        try:
            version_text = subprocess.check_output(  # noqa: S603
                [python, "-c", "import sys; print(*sys.version_info[:2])"], text=True
            ).strip()
            major, minor = map(int, version_text.split())
        except (OSError, ValueError, subprocess.CalledProcessError):
            sys.exit("Cannot use the existing .venv. Rename it as a backup, then rerun setup with Python 3.10+.")
        if (major, minor) < (3, 10):
            sys.exit(
                f".venv uses Python {major}.{minor}. Rename .venv as a backup, then rerun setup with Python 3.10+."
            )
    suffix = "[" + ",".join(extras) + "]" if extras else ""
    package = str(ROOT) + suffix
    if not PYTHON.exists():
        print("Creating .venv…", flush=True)
        install_step(
            [sys.executable, "-m", "venv", str(venv)],
            "Creating .venv",
            "Check that your Python installation includes venv and ensurepip.",
        )
    elif subprocess.run([python, "-m", "pip", "--version"], capture_output=True).returncode:  # noqa: S603
        # A previous venv creation may have stopped before it installed pip.
        install_step(
            [python, "-m", "ensurepip"],
            "Installing pip",
            "Check that your Python installation includes ensurepip.",
        )
    probe = subprocess.run(  # noqa: S603
        [
            python,
            "-c",
            (
                "import sys; from crawlme.ui.install import dependencies_ready; "
                "sys.exit(0 if dependencies_ready(sys.argv[1:]) else 1)"
            ),
            *extras,
        ],
        capture_output=True,
        cwd=ROOT / "src",
    )
    if probe.returncode == 0:
        print("Python dependencies already installed.")
    else:
        print("Installing into .venv…", flush=True)
        install_step(
            [python, "-m", "pip", "install", "-e", package],
            "Dependency installation",
            "See the pip error above. If it reports an incompatible package, check that package's "
            "supported Python and OS versions. If it belongs to an optional source, you can omit that source.",
        )
    if "browser" in extras:
        print("Checking Chromium installation…", flush=True)
        install_step(
            [python, "-m", "playwright", "install", "chromium"],
            "Chromium installation",
            "See the Playwright error above. If your OS is unsupported, use a supported system "
            "or omit sources that require Chromium.",
        )


if __name__ == "__main__":
    extras = sys.argv[1:]
    if not set(extras) <= COMPONENTS.keys():
        sys.exit("Unknown optional component.")
    install(tuple(extras))
