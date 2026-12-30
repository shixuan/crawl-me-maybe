"""Prompt for a hosted model or custom connection."""

from __future__ import annotations

import getpass

from crawlme.config.llm import catalog
from crawlme.ui import ROOT

from .ui import choose_one, option, section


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


def prompt() -> dict[str, str]:
    section("AI model")
    option("1", "Choose a provider and model")
    option("2", "Custom endpoint or model ID")
    option("3", "Skip model setup")
    choice = choose_one("Choice", "123")
    if not choice or choice == "3":
        return {}

    provider = url = model = ""
    if choice == "1":
        models = catalog(ROOT / ".venv")
        if models:
            providers = list(models)
            for i, label in enumerate(providers, 1):
                option(str(i), label)
            option("0", "Custom endpoint or model ID")
            number = choose_one("Provider", [str(i) for i in range(len(providers) + 1)])
            if not number:
                return {}
            if number != "0":
                provider = providers[int(number) - 1]
                model = select_model(provider, models[provider])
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
