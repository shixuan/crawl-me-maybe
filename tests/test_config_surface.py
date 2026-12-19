"""Environment settings and compatibility precedence."""

from __future__ import annotations

import pytest

from crawlme.config import Settings


@pytest.mark.parametrize("prefix", ["EXPAND", "ENHANCE"])
@pytest.mark.parametrize("source", ["env", "dotenv"])
def test_seed_expansion_settings(prefix, source, tmp_path, monkeypatch):
    for name in ("EXPAND", "ENHANCE"):
        for suffix in ("", "_COUNT"):
            monkeypatch.delenv(f"{name}_SEEDS{suffix}", raising=False)
    monkeypatch.delenv("EXPAND_SEARCH_COUNT", raising=False)
    values = {f"{prefix}_SEEDS": "true", "EXPAND_SEEDS_COUNT": "7", "EXPAND_SEARCH_COUNT": "5"}
    env_file = tmp_path / ".env"
    if source == "env":
        for key, value in values.items():
            monkeypatch.setenv(key, value)
    else:
        env_file.write_text("\n".join(f"{key}={value}" for key, value in values.items()))
    cfg = Settings(_env_file=env_file, llm_api_key="", llm_base_url="", llm_model="")
    assert cfg.expand_seeds is True
    assert cfg.expand_seeds_count == 7
    assert cfg.expand_search_count == 5


def test_new_seed_setting_wins(monkeypatch):
    monkeypatch.setenv("EXPAND_SEEDS", "true")
    monkeypatch.setenv("ENHANCE_SEEDS", "false")
    cfg = Settings(_env_file=None, llm_api_key="", llm_base_url="", llm_model="")
    assert cfg.expand_seeds is True


@pytest.mark.parametrize(
    "value,expected", [("", []), ("one.json", ["one.json"]), ('["one.json", "two.json"]', ["one.json", "two.json"])]
)
def test_session_environment_normalizes_paths(monkeypatch, value, expected):
    monkeypatch.setenv("BROWSER_STORAGE_STATE", value)
    cfg = Settings(_env_file=None)
    assert cfg.browser_storage_state == expected
    assert Settings.model_validate(cfg.model_dump()).browser_storage_state == expected


def test_session_string_config_stays_compatible():
    assert Settings(_env_file=None, browser_storage_state="old.json").browser_storage_state == ["old.json"]


@pytest.mark.parametrize("field,value", [("fetch_concurrency", "0"), ("llm_concurrency", "-1"), ("fetcher", "wrong")])
def test_invalid_env(monkeypatch, field, value):
    monkeypatch.setenv(field.upper(), value)
    with pytest.raises(ValueError, match=field):
        Settings(_env_file=None)


@pytest.mark.parametrize("source", ["env", "dotenv"])
def test_task_inputs(tmp_path, monkeypatch, source):
    env = tmp_path / ".env"
    values = {
        "PROMPT": "ignored",
        "SEEDS": "https://example.org",
        "ALLOWED_DOMAINS": "example.org",
        "SEARCH_PLATFORMS": "reddit",
        "SINCE": "1 day",
        "MAX_PAGES": "42",
    }
    for key in values:
        monkeypatch.delenv(key, raising=False)
    if source == "env":
        for key, value in values.items():
            monkeypatch.setenv(key, value)
    else:
        env.write_text("\n".join(f"{k}={v}" for k, v in values.items()))
    cfg = Settings(_env_file=env, seeds=["https://example.com"])
    assert cfg.seeds == ["https://example.com"]
    assert not cfg.prompt and not cfg.allowed_domains and not cfg.search_platforms and cfg.since is None
    assert cfg.max_pages == 42
    assert cfg.preset_dump()["seeds"] == cfg.seeds


def test_budget_defaults(monkeypatch):
    from crawlme.config import DEFAULTS
    from crawlme.goals import Goal
    from crawlme.runtime import Limits

    monkeypatch.setenv("DOMAIN_BUDGET", "23")
    cfg = Settings(_env_file=None)
    assert Goal.from_settings(cfg).domain_budget == 23
    goal = Goal(prompt="test")
    for name in ("max_pages", "max_tokens", "max_duration_sec", "max_relevant", "domain_budget", "depth_limit"):
        assert getattr(goal, name) == getattr(DEFAULTS, name)
    assert Limits().relevance_threshold == DEFAULTS.relevance_threshold
