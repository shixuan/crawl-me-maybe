from __future__ import annotations

import os
import re
import shutil
import sys
from collections.abc import Collection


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


def choose(prompt: str, valid: Collection[str], multiple: bool = False) -> list[str]:
    while True:
        answer = input(f"{accent('>')} {prompt}: ").strip()
        if not answer:
            return []
        choices = re.split(r"[,\uFF0C\s]+", answer) if multiple else [answer]
        if all(item in valid for item in choices):
            return list(dict.fromkeys(choices))
        print("Choose from " + ", ".join(valid))


def choose_one(prompt: str, valid: Collection[str]) -> str:
    choices = choose(prompt, valid)
    return choices[0] if choices else ""
