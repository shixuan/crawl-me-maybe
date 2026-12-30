"""Environment settings and task configuration."""

from __future__ import annotations

import pytest

from crawlme.config import DEFAULTS, Settings
from crawlme.config import env as config_env


@pytest.mark.parametrize("source", ["env", "dotenv"])
def test_seed_expansion_settings(source, tmp_path, monkeypatch):
    values = {"EXPAND_SEEDS": "true", "EXPAND_SEEDS_COUNT": "7", "EXPAND_SEARCH_COUNT": "5"}
    for key in values:
        monkeypatch.delenv(key, raising=False)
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
        "DOMAIN_BUDGET": "23",
        "FETCH_CONCURRENCY": "11",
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
    assert cfg.max_pages == DEFAULTS.max_pages
    assert cfg.domain_budget == DEFAULTS.domain_budget
    assert cfg.fetch_concurrency == 11
    assert cfg.preset_dump()["seeds"] == cfg.seeds


def test_budget_defaults():
    from crawlme.goals import Goal
    from crawlme.runtime import Limits

    cfg = Settings(_env_file=None, domain_budget=23)
    assert Goal.from_settings(cfg).domain_budget == 23
    goal = Goal(prompt="test")
    for name in ("max_pages", "max_tokens", "max_duration_sec", "max_relevant", "domain_budget", "depth_limit"):
        assert getattr(goal, name) == getattr(DEFAULTS, name)
    assert Limits().relevance_threshold == DEFAULTS.relevance_threshold


def test_unmarked_field(monkeypatch):
    class Extended(Settings):
        future_key: str = "local"

    monkeypatch.setenv("FUTURE_KEY", "env")
    cfg = Extended(_env_file=None)
    assert cfg.future_key == "local"
    assert "future_key" not in cfg.preset_dump()
    assert "future_key" not in cfg.checkpoint_dump()


def test_env_partial(tmp_path, monkeypatch):
    path = tmp_path / ".env"
    path.write_text("FETCH_CONCURRENCY=invalid\n", encoding="utf-8")
    monkeypatch.setenv("LLM_CONCURRENCY", "invalid")
    config_env.update(path, {"feed_scrolls": "0", "fetch_timeout_read": "0.5"})
    assert config_env.read(path) == {"fetch_concurrency": "invalid", "feed_scrolls": "0", "fetch_timeout_read": "0.5"}


@pytest.mark.parametrize(
    "name,value",
    [
        ("max_pages", "2"),
        ("llm_api_key", "secret"),
        ("llm_base_url", "https://example.org"),
        ("llm_model", "demo"),
        ("fetch_timeout_read", "invalid"),
        ("extract_timeout", "1s"),
        ("fetch_max_retries", "1.5"),
        ("candidate_buffer_size", "small"),
        ("browser_storage_state", "[1]"),
        ("user_agents", "not-json"),
    ],
)
def test_env_atomic(tmp_path, name, value):
    path = tmp_path / ".env"
    path.write_text("FEED_SCROLLS=1\n", encoding="utf-8")
    before = path.read_bytes()
    with pytest.raises(ValueError):
        config_env.update(path, {"feed_scrolls": "2", name: value})
    assert path.read_bytes() == before


def test_env_lists(tmp_path, monkeypatch):
    path = tmp_path / ".env"
    monkeypatch.delenv("USER_AGENTS", raising=False)
    monkeypatch.delenv("BROWSER_STORAGE_STATE", raising=False)
    config_env.update(path, {"user_agents": '["test"]', "browser_storage_state": "session.json"})
    cfg = Settings(_env_file=path)
    assert cfg.user_agents == ["test"]
    assert cfg.browser_storage_state == ["session.json"]
