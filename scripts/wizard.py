"""Interactive setup from a source checkout. Run with python3 scripts/wizard.py."""

from __future__ import annotations

import getpass
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import tempfile
from collections.abc import Collection
from pathlib import Path
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[1]


# Setup also runs before the project is installed.
sys.path.insert(0, str(ROOT / "src"))
from crawlme.platforms import SOURCES, session_command  # noqa: E402

sys.path.pop(0)

COMPONENTS = {"rss": "RSS feed parser", "browser": "Playwright and the Chromium browser"}


def accent(text: str) -> str:
    if sys.stdout.isatty() and not os.getenv("NO_COLOR") and os.getenv("TERM") != "dumb":
        if os.getenv("COLORTERM", "").lower() in {"truecolor", "24bit"}:
            color = "38;2;0;171;144"
        elif "256color" in os.getenv("TERM", ""):
            color = "38;5;36"
        else:
            color = "36"
        return f"\033[{color}m{text}\033[0m"
    return text


def section(title: str) -> None:
    width = min(shutil.get_terminal_size().columns, 60)
    print("\n" + accent(f"── {title} ".ljust(width, "─")))


def option(number: str, label: str) -> None:
    print(f"  {accent(f'[{number}]')}  {label}")


def choose(prompt: str, valid: Collection[str], default: str, multiple: bool = False) -> list[str]:
    while True:
        suffix = f" [{default}]" if default else ""
        answer = input(f"{accent('›')} {prompt}{accent(suffix)}: ").strip() or default
        if not answer:
            return []
        choices = re.split(r"[,，\s]+", answer) if multiple else [answer]
        if (multiple or len(choices) == 1) and all(item in valid for item in choices):
            return list(dict.fromkeys(choices))
        print("Choose from " + ", ".join(valid))


# These hosted providers accept one key and have a default API base in LiteLLM.
KEY_PROVIDERS = ("openai", "anthropic", "deepseek", "gemini", "groq", "mistral", "openrouter", "xai")
CATALOG_URL = "https://raw.githubusercontent.com/BerriAI/litellm/main/model_prices_and_context_window.json"


def chat_models() -> dict[str, list[str]]:
    filename = "site-packages/litellm/model_prices_and_context_window_backup.json"
    venv = ROOT / ".venv"
    local = next(venv.glob(f"lib/python*/{filename}"), venv / "Lib" / filename)
    try:
        if local.is_file():
            catalog = json.loads(local.read_text(encoding="utf-8"))
        else:
            with urlopen(CATALOG_URL, timeout=5) as response:
                catalog = json.load(response)
    except (OSError, ValueError):
        return {}
    models: dict[str, set[str]] = {}
    if isinstance(catalog, dict):
        for model_id, info in catalog.items():
            if not isinstance(info, dict) or info.get("mode") != "chat":
                continue
            provider = info.get("litellm_provider")
            if provider in KEY_PROVIDERS:
                models.setdefault(provider, set()).add(model_id.removeprefix(provider + "/"))
    return {provider: sorted(models[provider]) for provider in KEY_PROVIDERS if provider in models}


def select_model(provider: str, models: list[str]) -> str:
    visible = models
    while True:
        for i, model in enumerate(visible, 1):
            option(str(i), model)
        option("0", "Enter model ID manually")
        answer = input("Model number or search text (Enter to clear filter): ").strip()
        if answer == "0":
            name = ""
            while not name:
                name = input("Model ID: ").strip()
            return provider + "/" + name.removeprefix(provider + "/")
        if answer.isdecimal():
            index = int(answer) - 1
            if 0 <= index < len(visible):
                return provider + "/" + visible[index]
            print("Choose a listed number.")
            continue
        visible = [model for model in models if answer.casefold() in model.casefold()]
        if not visible:
            print("No matching models. Try another search.")


def model_settings() -> dict[str, str]:
    existing = Path(".env").exists()
    section("1/2  AI model")
    option("1", "Choose a provider and model")
    option("2", "Custom endpoint or model ID")
    option("3", "Skip model setup")
    if existing:
        option("4", "Keep existing settings")
    choice, = choose("Choice", list("1234" if existing else "123"), "4" if existing else "1")
    if choice in ("3", "4"):
        return {}

    url = model = ""
    if choice == "1":
        catalog = chat_models()
        if catalog:
            providers = list(catalog)
            for i, provider in enumerate(providers, 1):
                option(str(i), provider)
            option("0", "Custom endpoint or model ID")
            number, = choose("Provider", [str(i) for i in range(len(providers) + 1)], "1")
            if number != "0":
                provider = providers[int(number) - 1]
                model = select_model(provider, catalog[provider])
        else:
            print("Model catalog unavailable. Enter your connection settings manually.")
    if model:
        key = ""
        while not key:
            key = getpass.getpass("Provider API key (hidden): ")
    else:
        url = input("API base URL (Enter for the provider default): ").strip()
        while not model:
            model = input("LiteLLM model ID (e.g. openai/gpt-4o-mini): ").strip()
        key = getpass.getpass("Service API key (hidden, Enter to skip): ")
    return {"LLM_BASE_URL": url, "LLM_MODEL": model, "LLM_API_KEY": key}


def save_model_settings(settings: dict[str, str]) -> None:
    path = Path(".env")
    if path.exists() and not settings:
        return
    template = path if path.exists() else Path(".env.example")
    text = template.read_text(encoding="utf-8")
    # Consume quoted multiline values as one assignment so their contents stay intact.
    assignment = re.compile(
        r"""^([ \t]*(?:export[ \t]+)?(?:'([^'\n]+)'|([\w.\-]+))[ \t]*=[ \t]*)"""
        r"""('(?:\\.|[^'\\])*'|"(?:\\.|[^"\\])*"|[^\n]*)""", re.MULTILINE
    )
    values = {key: "'" + value.replace("\\", "\\\\").replace("'", "\\'") + "'" for key, value in settings.items()}
    seen = set()

    def replace(match: re.Match[str]) -> str:
        key = match[2] or match[3]
        if key not in values:
            return match[0]
        seen.add(key)
        return match[1] + values[key]

    text = assignment.sub(replace, text)
    for key, value in values.items():
        if key not in seen:
            if text and not text.endswith("\n"):
                text += "\n"
            text += f"{key}={value}\n"
    tmp = tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False)
    temporary = Path(tmp.name)
    try:
        with tmp:
            tmp.write(text)
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)
    print("Saved .env.")


def dependencies_ready(extras: list[str]) -> bool:
    # Called with the project's interpreter so metadata describes the target environment.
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
        subprocess.run(command, check=True)
    except (OSError, subprocess.CalledProcessError) as error:
        sys.exit(f"{step} failed on {platform.system()} {platform.release()} ({platform.machine()}).\n"
                 f"{error}\n{hint} Then rerun the wizard.")


def main() -> None:
    if sys.version_info < (3, 10):
        sys.exit(f"Found Python {platform.python_version()}. Install Python 3.10 or later, then run this script with it.")
    os.chdir(ROOT)
    print(accent("╭──────────────────────╮\n│ Crawl Me Maybe setup │\n╰──────────────────────╯"))
    save_model_settings(model_settings())
    binaries = Path(".venv/Scripts" if os.name == "nt" else ".venv/bin")
    python = str(binaries / ("python.exe" if os.name == "nt" else "python"))
    if os.path.lexists(".venv"):
        try:
            version = subprocess.check_output(
                [python, "-c", "import sys; print(*sys.version_info[:2])"], text=True
            ).strip()
            major, minor = map(int, version.split())
        except (OSError, ValueError, subprocess.CalledProcessError):
            sys.exit("Cannot use the existing .venv. Rename it as a backup, then rerun setup with Python 3.10+.")
        if (major, minor) < (3, 10):
            sys.exit(f".venv uses Python {major}.{minor}. Rename .venv as a backup, "
                     "then rerun setup with Python 3.10+.")
    section("2/2  Optional sources")
    print("Web pages are included. Select any extras below. Shared tools are installed once.")
    options = {str(i): name for i, name in enumerate(SOURCES, start=1)}
    for number, name in options.items():
        components = ", ".join(COMPONENTS[extra] for extra in SOURCES[name]["extras"])
        option(number, f"{SOURCES[name]['label']} (installs {components})")
    selected = choose("Enter numbers separated by commas or spaces, or press Enter for web pages only", options, "", multiple=True)
    sources = [options[number] for number in selected]
    extras = sorted({extra for source in sources for extra in SOURCES[source]["extras"]})
    package = ".[" + ",".join(extras) + "]" if extras else "."
    if not Path(python).exists():
        install_step([sys.executable, "-m", "venv", ".venv"], "Creating .venv",
                     "Check that your Python installation includes venv and ensurepip.")
    probe = subprocess.run(
        [python, "-c", "import sys; from scripts.wizard import dependencies_ready; "
         "sys.exit(0 if dependencies_ready(sys.argv[1:]) else 1)", *extras],
        capture_output=True,
    )
    if probe.returncode == 0:
        print("Python dependencies already installed.")
    else:
        print("Installing into .venv…", flush=True)
        install_step([python, "-m", "pip", "install", "-e", package], "Dependency installation",
                     "See the pip error above. If it reports an incompatible package, check that package’s "
                     "supported Python and OS versions. If it belongs to an optional source, you can omit that source.")
    if "browser" in extras:
        print("Checking Chromium installation…", flush=True)
        install_step([python, "-m", "playwright", "install", "chromium"], "Chromium installation",
                     "See the Playwright error above. If your OS is unsupported, use a supported system "
                     "or omit sources that require Chromium.")
    print(accent("✓ Setup complete."))
    session_help(sources, binaries)


def session_help(sources: list[str], binaries: Path) -> None:
    platforms = [source for source in sources if "session" in SOURCES[source]]
    if not platforms:
        return
    section("Save a login session")
    crawl = binaries / ("crawl.exe" if os.name == "nt" else "crawl")
    for source in platforms:
        config = SOURCES[source]
        operations = config["session"]["required_for"]
        requirement = "required for " + " and ".join(operations) if operations else "optional"
        print(f"{config['label']} ({requirement}) — run from the project folder:")
        print(accent("  " + session_command(source, executable=str(crawl))))
    print("Log in in the browser that opens, then press Enter in the terminal.")
    print("Keep the browser open until you see 'saved'.")
    print("If login or export fails, follow the manual browser guide:", accent("docs/cdp-session.md"))


if __name__ == "__main__":
    try:
        main()
    except (EOFError, KeyboardInterrupt):
        sys.exit("Setup interrupted. Run the wizard again to resume.")
    except (subprocess.CalledProcessError, OSError) as error:
        sys.exit(f"Setup failed: {error}. Fix the error and rerun the wizard.")
