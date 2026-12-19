from __future__ import annotations

import getpass
import json
from urllib.parse import urlsplit
from urllib.request import urlopen

from . import ROOT, settings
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
            return name
        if answer.isdecimal():
            index = int(answer) - 1
            if 0 <= index < len(visible):
                return visible[index]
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

    provider = url = model = ""
    if choice == "1":
        catalog = chat_models()
        if catalog:
            providers = list(catalog)
            for i, label in enumerate(providers, 1):
                option(str(i), label)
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
    return {"provider": provider, "model": model, "base": url, "key": key}


def current() -> dict:
    values = settings.read()
    name = values.get("llm_model", "")
    prefix, separator, short_name = name.partition("/")
    provider = prefix if separator and prefix in KEY_PROVIDERS else ""
    return {
        "provider": provider,
        "model": short_name if provider else name,
        "id": name,
        "base": values.get("llm_base_url", ""),
        "has_key": bool(values.get("llm_api_key")),
    }


def _valid_base(base: str) -> bool:
    try:
        url = urlsplit(base)
        if url.port == 0:
            return False
    except ValueError:
        return False
    return (
        url.scheme in {"http", "https"}
        and bool(url.hostname)
        and url.username is None
        and not url.query
        and not url.fragment
        and not any(c.isspace() for c in base)
    )


def save_model_settings(data: dict) -> None:
    settings.validate(data, {"provider", "model", "base", "key"})
    if not {"model", "base"} <= data.keys():
        raise ValueError("Missing model or endpoint.")
    name, base = data["model"].strip(), data["base"].strip()
    provider = data.get("provider", "")
    if provider:
        if provider not in KEY_PROVIDERS or not name:
            raise ValueError("Select a provider and model.")
        name = provider + "/" + name.removeprefix(provider + "/")
    if base and not _valid_base(base):
        raise ValueError("Use an HTTP(S) base URL without credentials, query or fragment.")
    if name.endswith("/") or any(c.isspace() for c in name):
        raise ValueError("Enter a model ID without spaces or a trailing slash.")
    changes = {"LLM_MODEL": name, "LLM_BASE_URL": base}
    with settings.lock:
        if "key" in data:
            changes["LLM_API_KEY"] = data["key"].strip()
        else:
            previous = current()
            changed = base != previous["base"] or name.partition("/")[0] != previous["id"].partition("/")[0]
            if previous["has_key"] and changed:
                raise ValueError("The provider or endpoint changed. Enter a new API key or remove the saved key.")
        settings.write(changes, skip_empty_new=True)
