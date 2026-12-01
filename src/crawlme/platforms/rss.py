"""Parse RSS and Atom entries with optional feedparser support.

Feeds are recognized by their document root, not URL suffix or content type."""

from __future__ import annotations

import datetime
import html as html_mod
import logging
import re
from typing import Any

from crawlme.digest import FetchResult, Page, Payload
from crawlme.digest.models import PageSource
from crawlme.platforms.base import FeedDependencyError
from crawlme.platforms.models import FeedItem, Listing, PageProblem
from crawlme.platforms import requires_session

logger = logging.getLogger(__name__)

PLATFORM = "rss"

# No single host serves this: any site can. Kept because the contract
# asks for it, and empty is the honest answer.
DOMAIN = ""

# A feed states every entry it has in the document it hands over.
SCROLLS = 0

# A feed is served to anyone; nothing here is behind a login.
NEEDS_SESSION = requires_session(PLATFORM)

# A feed is markup already.
NEEDS_RENDERING = False

# Match the root near the start to avoid claiming HTML that merely mentions RSS.
_ROOT = re.compile(r"<\s*(rss|feed|rdf:RDF)\b", re.I)
_HEAD_CHARS = 2000

# Treat very short entry bodies as insufficient content for ranking.
_MIN_BODY_CHARS = 80

_TAGS = re.compile(r"<[^>]+>")
_SPACE = re.compile(r"\s+")


def claims_url(url: str) -> bool:
    """Return False because a URL alone cannot identify an RSS or Atom document."""
    return False


def claims(page: Page, document: str) -> bool:
    """Ours if the document says it is one."""
    return _ROOT.search(document[:_HEAD_CHARS]) is not None


def problem(html: str) -> PageProblem | None:
    """Return no platform refusal; feed recognition is handled by claims()."""
    return None


def next_page(html: str, url: str) -> str:
    """None: a feed hands over every entry it has in one document."""
    return ""


def keeps_payload(url: str, content_type: str) -> bool:
    """Nothing: a feed states its posts in the document it hands over."""
    return False


def parse_item(html: str, url: str = "") -> FeedItem | None:
    """None: a feed document is a listing, never a single post."""
    return None


def parse_listing(html: str, url: str, payloads: list[Payload]) -> Listing:
    """Read the feed into its entries, each with what it already says."""
    try:
        import feedparser
    except ImportError as e:  # pragma: no cover - depends on the install
        # A missing parser is a dependency failure, not an empty listing.
        raise FeedDependencyError(
            "reading a feed requires the 'feedparser' package: pip install 'crawl-me-maybe[rss]'",
            details={"module": "feedparser"},
        ) from e

    feed = feedparser.parse(html)
    items: list[FeedItem] = []
    for entry in feed.entries:
        link = str(entry.get("link", "")).strip()
        if not link:
            continue
        items.append(_from_entry(entry, link))
    logger.debug("rss.parsed url=%s entries=%d with_text=%d", url, len(items), sum(1 for i in items if i.text))
    # Every entry is the feed's own: a feed does not carry other
    # people's posts the way a platform's grid carries tagged ones.
    return Listing(own=items)


def _from_entry(entry: Any, link: str) -> FeedItem:
    title = str(entry.get("title", "")).strip()
    body = _body(entry)
    signals: dict[str, Any] = {}
    if title:
        signals["title"] = title
    tags = [t.get("term", "") for t in entry.get("tags", []) if t.get("term")]
    if tags:
        signals["tags"] = tags
    return FeedItem(
        permalink=link,
        platform=PLATFORM,
        author=str(entry.get("author", "")).strip(),
        # The title is part of the post, not decoration around it: on a
        # link post it is the whole of what the author wrote.
        text=f"{title}\n\n{body}".strip() if body else title,
        published_at=_published(entry),
        signals=signals,
    )


def _body(entry: Any) -> str:
    """The entry's own prose, stripped of the markup feeds wrap it in."""
    raw = ""
    if entry.get("content"):
        raw = entry["content"][0].get("value", "")
    elif entry.get("summary"):
        raw = entry["summary"]
    text = _SPACE.sub(" ", _TAGS.sub(" ", html_mod.unescape(raw))).strip()
    return text if len(text) >= _MIN_BODY_CHARS else ""


def _published(entry: Any) -> datetime.datetime | None:
    """Read a declared entry publication time in UTC, or None."""
    parsed = entry.get("published_parsed") or entry.get("updated_parsed")
    if not parsed:
        return None
    try:
        y, mo, d, h, mi, sec = (int(x) for x in parsed[:6])
        return datetime.datetime(y, mo, d, h, mi, sec, tzinfo=datetime.timezone.utc)
    except (TypeError, ValueError):
        return None


def extract_text(result: FetchResult) -> str | None:
    """Use generic HTML extraction for this platform."""
    return None


def extract_sources(result: FetchResult) -> list[PageSource]:
    return []
