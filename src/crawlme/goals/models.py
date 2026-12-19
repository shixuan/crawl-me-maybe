"""Crawl goals and their identity."""

from __future__ import annotations

import datetime
from typing import Any

from pydantic import BaseModel, Field, model_validator

from crawlme.config import DEFAULTS, Settings
from crawlme.util.dates import _utcnow
from crawlme.util.ids import _content_id


class Goal(BaseModel):
    goal_id: str = ""
    prompt: str
    goal_statement: str = ""
    # Optional keywords inferred by goal enhancement.
    keywords: list[str] = Field(default_factory=list)
    since: datetime.datetime | None = None
    max_pages: int = DEFAULTS.max_pages
    # Shared token limit across all LLM stages.
    max_tokens: int = DEFAULTS.max_tokens
    max_duration_sec: int = DEFAULTS.max_duration_sec
    relevance_threshold: float = DEFAULTS.relevance_threshold
    # Stop once this many pages have been judged relevant.  0 means the
    # run has no target and stops only when a budget runs out.
    max_relevant: int = DEFAULTS.max_relevant
    # Keep LLM rejections at low priority and disable source retirement.
    recall: bool = DEFAULTS.recall
    depth_limit: int = DEFAULTS.depth_limit
    domain_budget: int = DEFAULTS.domain_budget
    extraction_spec: dict[str, Any] | None = None
    # Meaning of the result's validity window; None disables temporal extraction.
    time_policy: str | None = None
    created_at: datetime.datetime = Field(default_factory=_utcnow)

    @classmethod
    def from_settings(cls, settings: Settings) -> Goal:
        return cls(
            prompt=settings.prompt,
            max_pages=settings.max_pages,
            max_tokens=settings.max_tokens,
            max_duration_sec=settings.max_duration_sec,
            max_relevant=settings.max_relevant,
            relevance_threshold=settings.relevance_threshold,
            depth_limit=settings.depth_limit,
            domain_budget=settings.domain_budget,
            recall=settings.recall,
        )

    @model_validator(mode="after")
    def _derive_goal_id(self) -> Goal:
        """Derive identity from the prompt unless an explicit goal ID was supplied."""
        if not self.goal_id:
            self.goal_id = _content_id(self.prompt)
        return self
