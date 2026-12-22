"""Discover chat models and manage their connection settings in a project .env."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit
from urllib.request import urlopen

from crawlme.config import env

# These hosted providers accept one key and have a default API base in LiteLLM.
KEY_PROVIDERS = ("openai", "anthropic", "deepseek", "gemini", "groq", "mistral", "openrouter", "xai")
CATALOG_URL = "https://raw.githubusercontent.com/BerriAI/litellm/main/model_prices_and_context_window.json"


def catalog(venv: Path) -> dict[str, list[str]]:
    filename = "site-packages/litellm/model_prices_and_context_window_backup.json"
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


def current(path: Path) -> dict[str, Any]:
    values = env.read(path)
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


def save(path: Path, data: dict[str, str]) -> None:
    env.validate(data, {"provider", "model", "base", "key"})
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
    with env.lock:
        if "key" in data:
            changes["LLM_API_KEY"] = data["key"].strip()
        else:
            previous = current(path)
            changed = base != previous["base"] or name.partition("/")[0] != previous["id"].partition("/")[0]
            if previous["has_key"] and changed:
                raise ValueError("The provider or endpoint changed. Enter a new API key or remove the saved key.")
        env.write(path, changes, skip_empty_new=True)
