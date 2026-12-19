"""Settings-backed options use defaults, .env, environment, then CLI overrides."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Annotated, Any, Literal

from pydantic import AliasChoices, Field, field_validator
from pydantic_settings import BaseSettings, EnvSettingsSource, NoDecode, PydanticBaseSettingsSource, SettingsConfigDict

from crawlme.digest.fetcher.base import DEFAULT_UA

_TASK_INPUTS = {"prompt", "seeds", "allowed_domains", "since", "search_platforms"}

# New settings stay local until explicitly approved for persistence.
PRESET_FIELDS = frozenset(
    {
        "prompt",
        "since",
        "seeds",
        "allowed_domains",
        "expand_seeds",
        "search_platforms",
        "browser_storage_state",
        "max_pages",
        "max_tokens",
        "max_duration_sec",
        "max_relevant",
        "depth_limit",
        "domain_budget",
        "fetcher",
        "ignore_robots",
        "analysis_enabled",
        "analyzer_max_chars",
        "dedup_enabled",
        "recall",
        "log_level",
    }
)

CHECKPOINT_FIELDS = PRESET_FIELDS | {
    "relevance_threshold",
    "ranking_enabled",
    "result_dir",
    "llm_model",
    "llm_concurrency",
    "llm_max_output_tokens",
    "llm_max_batch_chars",
    "llm_rank_reasoning_effort",
    "llm_analyze_reasoning_effort",
    "llm_goal_reasoning_effort",
    "llm_seeds_reasoning_effort",
    "llm_dedup_reasoning_effort",
    "llm_dedup_max_chars",
    "fetch_concurrency",
    "fetch_timeout_connect",
    "fetch_timeout_read",
    "fetch_max_retries",
    "browser_max_payload_bytes",
    "feed_scrolls",
    "user_agents",
    "extract_timeout",
    "candidate_buffer_size",
    "expand_seeds_count",
    "expand_search_count",
    "log_format",
}


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    @classmethod
    def settings_customise_sources(
        cls,
        settings_cls: type[BaseSettings],
        init_settings: PydanticBaseSettingsSource,
        env_settings: PydanticBaseSettingsSource,
        dotenv_settings: PydanticBaseSettingsSource,
        file_secret_settings: PydanticBaseSettingsSource,
    ) -> tuple[PydanticBaseSettingsSource, ...]:
        # Exclude task inputs before environment sources try to decode lists as JSON.
        for source in (env_settings, dotenv_settings):
            if isinstance(source, EnvSettingsSource):
                source.env_vars = {k: v for k, v in source.env_vars.items() if k.lower() not in _TASK_INPUTS}
        return init_settings, env_settings, dotenv_settings, file_secret_settings

    # Per-run settings
    result_dir: Path = Path("results")
    prompt: str = ""
    since: str | None = None
    seeds: list[str] = []
    allowed_domains: list[str] | None = None
    max_pages: int = Field(default=500, ge=0)
    max_tokens: int = Field(default=500_000, ge=0)
    max_duration_sec: int = Field(default=3600, ge=0)
    max_relevant: int = Field(default=0, ge=0)
    relevance_threshold: float = Field(default=0.7, ge=0, le=1)
    depth_limit: int = Field(default=5, ge=0)
    domain_budget: int = Field(default=0, ge=0)
    ranking_enabled: bool = True
    dedup_enabled: bool = True
    ignore_robots: bool = False
    # Retain LLM rejections at low priority; deterministic filters still apply.
    recall: bool = False
    # Optional per-page relevance and field extraction; disabled without credentials.
    analysis_enabled: bool = True
    # Maximum page-text characters sent to the analyzer.
    analyzer_max_chars: int = 3000

    # LLM stages are absent without a key or base URL.
    llm_model: str = ""  # "" = provider default (openai/gpt-4o-mini)
    llm_api_key: str = ""
    llm_base_url: str = ""
    llm_concurrency: int = Field(default=2, ge=1)
    # Response token ceiling, including reasoning tokens where applicable.
    llm_max_output_tokens: int = 16384
    # Split ranking batches at this text limit without truncating candidates.
    llm_max_batch_chars: int = 12_000
    # Per-stage effort; empty leaves the provider default.
    llm_rank_reasoning_effort: str = ""
    llm_analyze_reasoning_effort: str = ""
    llm_goal_reasoning_effort: str = ""
    llm_seeds_reasoning_effort: str = ""
    llm_dedup_reasoning_effort: str = "off"
    # Oversized dedup input is left ungrouped, never truncated.
    llm_dedup_max_chars: int = 100_000

    # --- Fetch ---
    fetch_concurrency: int = Field(default=6, ge=1)
    fetch_timeout_connect: float = 10.0
    fetch_timeout_read: float = 30.0
    fetch_max_retries: int = 3
    # "http" dispatches per platform; "browser" renders every candidate.
    fetcher: Literal["http", "browser"] = "http"
    # Playwright storage-state paths; empty uses an anonymous context.
    browser_storage_state: Annotated[list[str], NoDecode] = []

    # Per-page byte cap for sub-responses held in memory before storage.
    browser_max_payload_bytes: int = 8 * 1024 * 1024
    # Maximum scrolls on platforms that request scrolling.
    feed_scrolls: int = 4
    user_agents: list[str] = [DEFAULT_UA]

    # Timeout for each extraction or link-harvesting operation, in seconds.
    extract_timeout: float = 120.0

    # --- Frontier ---
    candidate_buffer_size: int = 2_000

    expand_seeds: bool = Field(default=False, validation_alias=AliasChoices("expand_seeds", "enhance_seeds"))
    expand_seeds_count: int = Field(default=12, ge=0)
    expand_search_count: int = Field(default=3, ge=1)
    search_platforms: list[str] = []

    # --- Logging ---
    # DEBUG | INFO | WARNING | ERROR | CRITICAL | OFF
    log_level: str = "INFO"
    log_format: str = "console"  # console | json

    @field_validator("browser_storage_state", mode="before")
    @classmethod
    def _session_paths(cls, value: Any) -> Any:
        if isinstance(value, str):
            if value.lstrip().startswith("["):
                return json.loads(value)
            return [value] if value else []
        return value

    def preset_dump(self) -> dict[str, Any]:
        return self.model_dump(mode="json", include=set(PRESET_FIELDS))

    def checkpoint_dump(self) -> dict[str, Any]:
        return self.model_dump(mode="json", include=set(CHECKPOINT_FIELDS))
