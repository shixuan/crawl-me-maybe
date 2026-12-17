from __future__ import annotations

import getpass
import json
import re
import tempfile
from pathlib import Path
from urllib.request import urlopen

from . import ROOT
from .ui import choose_one, option, section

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
        answer = input("Model number or search text: ").strip()
        if not answer:
            return ""
        if answer == "0":
            name = input("Model ID: ").strip()
            if not name:
                return ""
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
    section("AI model")
    option("1", "Choose a provider and model")
    option("2", "Custom endpoint or model ID")
    option("3", "Skip model setup")
    choice = choose_one("Choice", "123")
    if not choice or choice == "3":
        return {}

    url = model = ""
    if choice == "1":
        catalog = chat_models()
        if catalog:
            providers = list(catalog)
            for i, provider in enumerate(providers, 1):
                option(str(i), provider)
            option("0", "Custom endpoint or model ID")
            number = choose_one("Provider", [str(i) for i in range(len(providers) + 1)])
            if not number:
                return {}
            if number != "0":
                provider = providers[int(number) - 1]
                model = select_model(provider, catalog[provider])
                if not model:
                    return {}
        else:
            print("Model catalog unavailable. Enter your connection settings manually.")
    if model:
        key = getpass.getpass("Provider API key (hidden): ")
        if not key.strip():
            return {}
    else:
        url = input("API base URL (optional): ").strip()
        model = input("LiteLLM model ID (e.g. openai/gpt-4o-mini): ").strip()
        if not model:
            return {}
        key = getpass.getpass("Service API key (hidden, optional): ")
    return {"LLM_BASE_URL": url, "LLM_MODEL": model, "LLM_API_KEY": key}


def save_model_settings(settings: dict[str, str]) -> None:
    path = Path(".env")
    if not settings:
        return
    template = path if path.exists() else ROOT / ".env.example"
    text = template.read_text(encoding="utf-8") if template.exists() else ""
    # Consume quoted multiline values as one assignment so their contents stay intact.
    assignment = re.compile(
        r"""^([ \t]*(?:export[ \t]+)?(?:'([^'\n]+)'|([\w.\-]+))[ \t]*=[ \t]*)"""
        r"""('(?:\\.|[^'\\])*'|"(?:\\.|[^"\\])*"|[^\n]*)""",
        re.MULTILINE,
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
