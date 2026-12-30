"""Crawl settings and reusable presets."""

from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from .settings import DEFAULTS, Settings

__all__ = ["DEFAULTS", "Settings"]


def __getattr__(name: str) -> Any:
    # The wizard writes .env before Pydantic is installed.
    if name in __all__:
        from . import settings

        return getattr(settings, name)
    raise AttributeError(name)
