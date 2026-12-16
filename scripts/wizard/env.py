from __future__ import annotations

import json
import os
import platform
import subprocess
import sys
from pathlib import Path

from . import BIN, ROOT
from .ui import choose, option, section

COMPONENTS = {"rss": "RSS feed parser", "browser": "Playwright and the Chromium browser"}


def dependencies_ready(extras: list[str]) -> bool:
    # Called with the project's interpreter so metadata describes the target env.
    from importlib import metadata
    from urllib.parse import urlparse
    from urllib.request import url2pathname

    from packaging.requirements import Requirement

    if sys.version_info >= (3, 11):
        import tomllib
    else:
        from pip._vendor import tomli as tomllib

    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    installed = metadata.distribution(project["name"])
    origin = json.loads(installed.read_text("direct_url.json") or "{}")
    if not origin.get("dir_info", {}).get("editable") or installed.version != project["version"]:
        return False
    if Path(url2pathname(urlparse(origin["url"]).path)).resolve() != ROOT:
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
    try:
        subprocess.run(command, check=True)  # noqa: S603
    except (OSError, subprocess.CalledProcessError) as error:
        sys.exit(
            f"{step} failed on {platform.system()} {platform.release()} ({platform.machine()}).\n"
            f"{error}\n{hint} Then rerun the wizard."
        )


def install_env() -> list[str]:
    from crawlme.platforms import SOURCES

    python = str(BIN / ("python.exe" if os.name == "nt" else "python"))
    if os.path.lexists(".venv"):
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
    section("Optional sources")
    print("Web pages are included. Select any extras below. Shared tools are installed once.")
    options = {str(i): name for i, name in enumerate(SOURCES, start=1)}
    for number, name in options.items():
        components = ", ".join(COMPONENTS[extra] for extra in SOURCES[name]["extras"])
        option(number, f"{SOURCES[name]['label']} (installs {components})")
    selected = choose("Select sources by number, separated by commas or spaces", options, multiple=True)
    sources = [options[number] for number in selected]
    extras = sorted({extra for source in sources for extra in SOURCES[source]["extras"]})
    suffix = "[" + ",".join(extras) + "]" if extras else ""
    package = str(ROOT) + suffix
    if not Path(python).exists():
        install_step(
            [sys.executable, "-m", "venv", ".venv"],
            "Creating .venv",
            "Check that your Python installation includes venv and ensurepip.",
        )
    probe = subprocess.run(  # noqa: S603
        [
            python,
            "-c",
            (
                "import sys; from scripts.wizard.env import dependencies_ready; "
                "sys.exit(0 if dependencies_ready(sys.argv[1:]) else 1)"
            ),
            *extras,
        ],
        capture_output=True,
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
    return sources
