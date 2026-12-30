"""Settings-backed options use defaults, .env, environment, then CLI overrides."""

from __future__ import annotations

import json
from enum import Enum, auto
from pathlib import Path
from typing import Annotated, Any, Literal, TypeVar, get_origin

from pydantic import BeforeValidator, Field, TypeAdapter
from pydantic_settings import BaseSettings, EnvSettingsSource, NoDecode, PydanticBaseSettingsSource, SettingsConfigDict

from crawlme.digest.fetcher.base import DEFAULT_UA


class Scope(Enum):
    """Unmarked fields stay local to the Settings instance."""

    ENV = auto()
    PRESET = auto()
    CHECKPOINT = auto()


T = TypeVar("T")
EnvOnly = Annotated[T, Scope.ENV]
TaskOption = Annotated[T, Scope.PRESET, Scope.CHECKPOINT]
RuntimeOption = Annotated[T, Scope.ENV, Scope.CHECKPOINT]
SharedOption = Annotated[T, Scope.ENV, Scope.PRESET, Scope.CHECKPOINT]


def _session_paths(value: Any) -> Any:
    if isinstance(value, str):
        if value.lstrip().startswith("["):
            return json.loads(value)
        return [value] if value else []
    return value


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
                source.env_vars = {k: v for k, v in source.env_vars.items() if k.lower() in ENV_FIELDS}
        return init_settings, env_settings, dotenv_settings, file_secret_settings

    # Per-run settings
    result_dir: RuntimeOption[Path] = Path("results")
    prompt: TaskOption[str] = ""
    since: TaskOption[str | None] = None
    seeds: TaskOption[list[str]] = []
    allowed_domains: TaskOption[list[str] | None] = None
    max_pages: TaskOption[int] = Field(default=500, ge=0)
    max_tokens: TaskOption[int] = Field(default=500_000, ge=0)
    max_duration_sec: TaskOption[int] = Field(default=3600, ge=0)
    max_relevant: TaskOption[int] = Field(default=0, ge=0)
    relevance_threshold: RuntimeOption[float] = Field(default=0.7, ge=0, le=1)
    depth_limit: TaskOption[int] = Field(default=5, ge=0)
    domain_budget: TaskOption[int] = Field(default=0, ge=0)
    ranking_enabled: RuntimeOption[bool] = True
    dedup_enabled: TaskOption[bool] = True
    ignore_robots: TaskOption[bool] = False
    # Retain LLM rejections at low priority; deterministic filters still apply.
    recall: TaskOption[bool] = False
    # Optional per-page relevance and field extraction; disabled without credentials.
    analysis_enabled: SharedOption[bool] = True
    # Maximum page-text characters sent to the analyzer.
    analyzer_max_chars: SharedOption[int] = 3000

    # LLM stages are absent without a key or base URL.
    llm_model: RuntimeOption[str] = ""  # "" = provider default (openai/gpt-4o-mini)
    llm_api_key: EnvOnly[str] = ""
    llm_base_url: EnvOnly[str] = ""
    llm_concurrency: RuntimeOption[int] = Field(default=2, ge=1)
    # Response token ceiling, including reasoning tokens where applicable.
    llm_max_output_tokens: RuntimeOption[int] = Field(default=16384, ge=1)
    # Split ranking batches at this text limit without truncating candidates.
    llm_max_batch_chars: RuntimeOption[int] = Field(default=12_000, ge=1)
    # Per-stage effort; empty leaves the provider default.
    llm_rank_reasoning_effort: RuntimeOption[str] = ""
    llm_analyze_reasoning_effort: RuntimeOption[str] = ""
    llm_goal_reasoning_effort: RuntimeOption[str] = ""
    llm_seeds_reasoning_effort: RuntimeOption[str] = ""
    llm_dedup_reasoning_effort: RuntimeOption[str] = "off"
    # Oversized dedup input is left ungrouped, never truncated.
    llm_dedup_max_chars: RuntimeOption[int] = Field(default=100_000, ge=1)

    # --- Fetch ---
    fetch_concurrency: RuntimeOption[int] = Field(default=6, ge=1)
    fetch_timeout_connect: RuntimeOption[float] = Field(default=10.0, gt=0, allow_inf_nan=False)
    fetch_timeout_read: RuntimeOption[float] = Field(default=30.0, gt=0, allow_inf_nan=False)
    fetch_max_retries: RuntimeOption[int] = Field(default=3, ge=0)
    # "auto" dispatches per platform; "browser" renders every candidate.
    fetcher: SharedOption[Literal["auto", "browser"]] = "auto"
    # Playwright storage-state paths; empty uses an anonymous context.
    browser_storage_state: SharedOption[Annotated[list[str], NoDecode, BeforeValidator(_session_paths)]] = []

    # Per-page byte cap for sub-responses held in memory before storage.
    browser_max_payload_bytes: RuntimeOption[int] = Field(default=8 * 1024 * 1024, ge=1)
    # Maximum scrolls on platforms that request scrolling.
    feed_scrolls: RuntimeOption[int] = Field(default=4, ge=0)
    user_agents: RuntimeOption[list[str]] = [DEFAULT_UA]

    # Timeout for each extraction or link-harvesting operation, in seconds.
    extract_timeout: RuntimeOption[float] = Field(default=120.0, gt=0, allow_inf_nan=False)

    # --- Frontier ---
    candidate_buffer_size: RuntimeOption[int] = Field(default=2_000, ge=1)

    expand_seeds: SharedOption[bool] = False
    expand_seeds_count: RuntimeOption[int] = Field(default=12, ge=0)
    expand_search_count: RuntimeOption[int] = Field(default=3, ge=1)
    search_platforms: TaskOption[list[str]] = []

    # --- Logging ---
    # DEBUG | INFO | WARNING | ERROR | CRITICAL | OFF
    log_level: SharedOption[str] = "INFO"
    log_format: RuntimeOption[str] = "console"  # console | json

    @classmethod
    def field_adapter(cls, name: str) -> TypeAdapter[Any]:
        return TypeAdapter(cls.model_fields[name].rebuild_annotation())

    @classmethod
    def parse_value(cls, name: str, value: str) -> Any:
        """Check one field without loading unrelated settings."""
        field = cls.model_fields[name]
        adapter = cls.field_adapter(name)
        try:
            if get_origin(field.annotation) is list and NoDecode not in field.metadata:
                return adapter.validate_json(value)
            return adapter.validate_python(value)
        except ValueError:
            raise ValueError(f"Invalid value for {name.upper()}.") from None

    def preset_dump(self) -> dict[str, Any]:
        return self.model_dump(mode="json", include=set(PRESET_FIELDS))

    def checkpoint_dump(self) -> dict[str, Any]:
        return self.model_dump(mode="json", include=set(CHECKPOINT_FIELDS))


def _fields_for(scope: Scope) -> frozenset[str]:
    return frozenset(name for name, field in Settings.model_fields.items() if scope in field.metadata)


ENV_FIELDS = _fields_for(Scope.ENV)
PRESET_FIELDS = _fields_for(Scope.PRESET)
CHECKPOINT_FIELDS = _fields_for(Scope.CHECKPOINT)

# Built-in defaults for components constructed without a run. Never read .env at import time.
DEFAULTS = Settings.model_construct()
