from __future__ import annotations

import os
import subprocess
from pathlib import Path

from crawlme.platforms import SOURCES, session_command, session_path

from . import BIN
from .ui import accent, choose, choose_one, option, section


def select_sources() -> list[str]:
    section("Browser sessions")
    names = [name for name, config in SOURCES.items() if "session" in config]
    options = {str(i): name for i, name in enumerate(names, 1)}
    for number, name in options.items():
        option(number, SOURCES[name]["label"])
    selected = choose("Select one or more platforms", options, multiple=True)
    return [options[number] for number in selected]


def configure_sessions(sources: list[str]) -> None:
    crawl = BIN / ("crawl.exe" if os.name == "nt" else "crawl")
    for source in sources:
        config = SOURCES[source]
        if "session" not in config:
            continue
        section(f"{config['label']} session")
        operations = config["session"]["required_for"]
        path = session_path(source)
        if operations:
            print("Login required for " + " and ".join(operations) + ".")
        if Path(path).exists():
            print(f"Found {path}.")
        while True:
            option("1", "Log in through a new browser window")
            option("2", "Connect to an existing browser (CDP)")
            option("3", "Keep existing file" if Path(path).exists() else "Set up later")
            method = choose_one("Login method", "123")
            if not method:
                break
            if method == "3":
                if not Path(path).exists():
                    print(accent(session_command(source, executable=str(crawl))))
                break
            if not crawl.is_file():
                raise SystemExit("Run python3 scripts/wizard.py --env first and select the platform.")
            command = [str(crawl), "session", path, "--feed", source]
            if Path(path).exists():
                replace = choose_one(f"Replace {path}? (y/n)", "yn")
                if replace != "y":
                    break
                command.append("--force")
            if method == "2":
                print("Browser setup guide: docs/cdp-session.md")
                address = input("CDP URL (e.g. http://127.0.0.1:9222): ").strip()
                if not address:
                    break
                command.extend(["--cdp-url", address])
            if subprocess.run(command).returncode == 0:  # noqa: S603
                break
            print("Session setup failed. Retry or choose 3 to continue.")
