"""Platform adapters and their installation and session requirements."""

from importlib import import_module
from typing import TYPE_CHECKING, Any

from .meta import SOURCES, SessionRequirement, requires_session, resolve_sessions, session_command, session_path

if TYPE_CHECKING:
    from .base import FeedAdapter, SearchAdapter
    from .models import FeedItem, Listing, PageProblem

    FEEDS: dict[str, SearchAdapter]
    ADAPTERS: tuple[FeedAdapter, ...]

__all__ = [
    "ADAPTERS",
    "FEEDS",
    "SOURCES",
    "FeedAdapter",
    "FeedItem",
    "Listing",
    "PageProblem",
    "SessionRequirement",
    "requires_session",
    "resolve_sessions",
    "session_command",
    "session_path",
]


def __getattr__(name: str) -> Any:
    # The setup wizard imports metadata before runtime dependencies are installed.
    if name in {"ADAPTERS", "FEEDS"}:
        from . import instagram, reddit, rss

        globals()["FEEDS"] = {instagram.PLATFORM: instagram, reddit.PLATFORM: reddit}
        # Adapter order is priority; the first claimant handles the page.
        globals()["ADAPTERS"] = (instagram, reddit, rss)
    elif name in {"FeedAdapter", "SearchAdapter"}:
        globals()[name] = getattr(import_module(".base", __name__), name)
    elif name in {"FeedItem", "Listing", "PageProblem"}:
        globals()[name] = getattr(import_module(".models", __name__), name)
    else:
        raise AttributeError(name)
    return globals()[name]
