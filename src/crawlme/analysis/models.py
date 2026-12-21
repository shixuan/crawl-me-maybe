"""Page analyses, extracted fields and ranking feedback."""

from __future__ import annotations

import datetime
import unicodedata
from dataclasses import dataclass, replace
from functools import cached_property
from typing import Any, Literal

from pydantic import BaseModel, Field

from crawlme.digest.models import Page, PageSource, Source
from crawlme.urls import URL
from crawlme.util.dates import _utcnow
from crawlme.util.ids import _new_id

# Declaration order determines result display order.
Classification = Literal["RELEVANT", "IRRELEVANT", "UNKNOWN"]
CLASSIFICATIONS: tuple[str, ...] = ("RELEVANT", "IRRELEVANT", "UNKNOWN")


def _normalize(text: str) -> str:
    return " ".join(text.split()).casefold()


@dataclass(frozen=True)
class Evidence:
    """The page content visible to one analysis, before or after source selection."""

    page_id: str
    url_key: str
    url: URL
    title: str
    published_at: datetime.datetime | None
    text: str
    sources: tuple[PageSource, ...]

    @classmethod
    def from_page(cls, page: Page, max_chars: int) -> Evidence:
        remaining = max(0, max_chars)
        sources = []
        for source in page.sources:
            if remaining <= 0:
                break
            text = source.text[:remaining]
            sources.append(source.model_copy(update={"text": text}))
            remaining -= len(text)
        body = "" if page.sources else (page.plain_text or "").strip() or (page.markdown or "").strip()
        return cls(
            page.page_id, page.url_key, page.url, page.title or "", page.published_at, body[:remaining], tuple(sources)
        )

    def for_sources(self, refs: list[str]) -> Evidence:
        """Restrict an item to its validated, one-based source references."""
        return replace(self, sources=tuple(self.sources[int(ref) - 1] for ref in refs))

    @cached_property
    def _passages(self) -> tuple[str, ...]:
        # On aggregated pages the outer title and URL only provide context.
        if self.sources:
            return tuple(_normalize(source.text) for source in self.sources)
        return tuple(map(_normalize, (self.title, self.text, self.url.canonical)))

    def matches(self, quote: str) -> set[int]:
        """Match each passage separately so quotes cannot span unrelated sources."""
        needle = _normalize(quote)
        return {i for i, text in enumerate(self._passages) if needle and needle in text}

    def contains(self, quote: str, *, temporal: bool = False) -> bool:
        if not temporal:
            return bool(self.matches(quote))
        # A date in a URL is not evidence of a validity window.
        texts = (s.text for s in self.sources) if self.sources else iter((self.title, self.text))
        needle = _normalize(unicodedata.normalize("NFKC", quote))
        return bool(needle) and any(needle in _normalize(unicodedata.normalize("NFKC", text)) for text in texts)


class ExtractedField(BaseModel):
    """A requested value and its source evidence. Fields with missing evidence are omitted."""

    value: str
    evidence: str


class AnalyzerFeedback(BaseModel):
    classification: str = "UNKNOWN"
    relevance_score: float = 0.0
    domain: str = ""
    # Page identity the analyzer already holds at parse time. The
    # ranker's "seen so far" history reads both.
    url: str = ""
    title: str = ""


class ResultItem(BaseModel):
    """One independently useful answer to the goal, supported by a page."""

    item_id: str = Field(default_factory=_new_id)
    summary: str
    relevance_score: float = 0.0
    evidence: list[str] = Field(default_factory=list)
    sources: list[Source] = Field(default_factory=list)
    extracted: dict[str, ExtractedField] = Field(default_factory=dict)
    tags: list[str] = Field(default_factory=list)
    starts_on: datetime.date | None = None
    ends_on: datetime.date | None = None


class AnalysisResult(BaseModel):
    analysis_id: str = Field(default_factory=_new_id)
    # None identifies historical single-result analyses; [] is an explicit empty result.
    items: list[ResultItem] | None = None
    page_id: str = ""
    url_key: str = ""
    goal_id: str = ""
    classification: Classification = "UNKNOWN"
    relevance_score: float = 0.0
    summary: str | None = None
    structured_data: dict[str, Any] = Field(default_factory=dict[str, Any])
    # Declared fields whose evidence was found in the page text.
    extracted: dict[str, ExtractedField] = Field(default_factory=dict[str, "ExtractedField"])
    tags: list[str] = Field(default_factory=list)
    feedback: AnalyzerFeedback = Field(default_factory=AnalyzerFeedback)
    model: str = ""
    # Event dates derived from the declared time field; either end may be absent.
    starts_on: datetime.date | None = None
    ends_on: datetime.date | None = None
    spec_version: str = ""
    tokens_used: int = 0
    analyzed_at: datetime.datetime = Field(default_factory=_utcnow)
