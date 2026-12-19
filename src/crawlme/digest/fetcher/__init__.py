"""Fetch workers: the contract, and the ways of satisfying it."""

from importlib import import_module
from typing import TYPE_CHECKING, Any

from crawlme.digest.fetcher.base import DEFAULT_UA, Fetcher, FetchError

if TYPE_CHECKING:
    from crawlme.digest.fetcher.browser import PlaywrightFetcher
    from crawlme.digest.fetcher.dispatch import DispatchingFetcher
    from crawlme.digest.fetcher.http import HttpFetcher

__all__ = [
    "DEFAULT_UA",
    "DispatchingFetcher",
    "FetchError",
    "Fetcher",
    "HttpFetcher",
    "PlaywrightFetcher",
]


def __getattr__(name: str) -> Any:
    modules = {"DispatchingFetcher": ".dispatch", "HttpFetcher": ".http", "PlaywrightFetcher": ".browser"}
    if name not in modules:
        raise AttributeError(name)
    value = getattr(import_module(modules[name], __name__), name)
    globals()[name] = value
    return value
