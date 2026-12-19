"""Crawl settings and reusable presets."""

from crawlme.config.settings import Settings

# Built-in defaults for components constructed without a run. Never read .env at import time.
DEFAULTS = Settings.model_construct()

__all__ = ["DEFAULTS", "Settings"]
