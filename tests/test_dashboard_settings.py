"""Settings shared by the text wizard and the dashboard."""

import pytest
from dotenv import dotenv_values

from scripts.wizard import advanced, env, model, settings


@pytest.fixture
def config(tmp_path, monkeypatch):
    path = tmp_path / ".env"
    path.write_text("# local\nOTHER='one\ntwo'\nLLM_MODEL=openai/old\nLLM_API_KEY=sample\n", encoding="utf-8")
    monkeypatch.setattr(settings, "ENV", path)
    return path


def test_model_key(config):
    model.save_model_settings({"provider": "openai", "model": "openai/new", "base": ""})
    saved = model.current()
    assert saved["id"] == "openai/new"
    assert saved["has_key"]
    assert "sample" not in str(saved)
    assert dotenv_values(config)["LLM_API_KEY"] == "sample"
    assert dotenv_values(config)["OTHER"] == "one\ntwo"


def test_endpoint_change(config):
    change = {"model": "openai/new", "base": "https://example.org/v1"}
    before = config.read_bytes()
    with pytest.raises(ValueError, match="API key"):
        model.save_model_settings(change)
    assert config.read_bytes() == before
    model.save_model_settings({**change, "key": ""})
    assert not model.current()["has_key"]


@pytest.mark.parametrize("value", ["https://user:pass@example.org", "file:///tmp", "https://example.org?key=x"])
def test_invalid_base(config, value):
    with pytest.raises(ValueError):
        model.save_model_settings({"model": "openai/new", "base": value, "key": ""})


def test_advanced_update(config):
    advanced.save({"expand_seeds_count": "0", "fetch_timeout_read": "2.5"})
    values = dotenv_values(config)
    assert values["EXPAND_SEEDS_COUNT"] == "0"
    assert values["FETCH_TIMEOUT_READ"] == "2.5"
    assert values["LLM_API_KEY"] == "sample"
    assert "sample" not in str(advanced.fields())


@pytest.mark.parametrize("changes", [{"llm_api_key": "x"}, {"fetch_concurrency": "0"}, {"fetch_timeout_read": "nan"}])
def test_invalid_settings(config, changes):
    before = config.read_bytes()
    with pytest.raises(ValueError):
        advanced.save(changes)
    assert config.read_bytes() == before


def test_source_extras():
    assert env.extras_for(["instagram", "reddit", "rss"]) == ("browser", "rss")
    with pytest.raises(ValueError):
        env.extras_for(["--help"])


@pytest.mark.parametrize("model_first", [True, False])
def test_first_save(config, model_first):
    config.unlink()
    connection = {"model": "openai/new", "base": "", "key": "sample"}
    if model_first:
        model.save_model_settings(connection)
    advanced.save({"fetch_concurrency": "3"})
    if not model_first:
        model.save_model_settings(connection)
    assert dotenv_values(config) == {
        "LLM_MODEL": "openai/new",
        "LLM_API_KEY": "sample",
        "FETCH_CONCURRENCY": "3",
    }
