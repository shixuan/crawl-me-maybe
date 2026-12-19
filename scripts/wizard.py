"""Run the whole wizard or a single setup step."""

import argparse
import os
import platform
import subprocess
import sys

from wizard import ROOT
from wizard.env import install_env
from wizard.model import model_settings, save_model_settings
from wizard.ui import accent


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the full setup wizard or choose one step.")
    steps = parser.add_mutually_exclusive_group()
    for name, help_text in (
        ("model", "Choose a model and save credentials in .env"),
        ("env", "Install dependencies and optional sources"),
        ("session", "Create browser sessions for selected platforms"),
    ):
        steps.add_argument(f"--{name}", dest="step", action="store_const", const=name, help=help_text)
    parser.set_defaults(step="all")

    step = parser.parse_args().step
    os.chdir(ROOT)
    sys.path.insert(0, str(ROOT / "src"))
    from wizard.session import configure_sessions, select_sources

    try:
        if sys.version_info < (3, 10):  # noqa: UP036
            sys.exit(f"Found Python {platform.python_version()}. Install Python 3.10 or later.")
        print(accent("Crawl Me Maybe setup"))
        if step in ("all", "model"):
            if connection := model_settings():
                save_model_settings(connection)
                print("Saved .env.")
        if step in ("all", "env"):
            sources = install_env()
            if step == "all":
                configure_sessions(sources)
        elif step == "session":
            configure_sessions(select_sources())
        print(accent("✓ Setup complete."))
    except (EOFError, KeyboardInterrupt):
        sys.exit("Setup interrupted. Run the wizard again to resume.")
    except (subprocess.CalledProcessError, OSError, ValueError) as error:
        sys.exit(f"Setup failed: {error}. Fix the error and rerun the wizard.")


if __name__ == "__main__":
    main()
