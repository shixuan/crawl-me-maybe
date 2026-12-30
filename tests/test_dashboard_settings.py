"""Settings shared by the text wizard and the dashboard."""

import json
import subprocess
import sys
from pathlib import Path

import pytest
from dotenv import dotenv_values

from crawlme.config import llm
from crawlme.ui import install
from crawlme.ui.dashboard import prefs


@pytest.fixture
def config(tmp_path):
    path = tmp_path / ".env"
    path.write_text("# local\nOTHER='one\ntwo'\nLLM_MODEL=openai/old\nLLM_API_KEY=sample\n", encoding="utf-8")
    return path


def test_model_key(config):
    llm.save(config, {"provider": "openai", "model": "openai/new", "base": ""})
    saved = llm.current(config)
    assert saved["id"] == "openai/new"
    assert saved["has_key"]
    assert "sample" not in str(saved)
    assert dotenv_values(config)["LLM_API_KEY"] == "sample"
    assert dotenv_values(config)["OTHER"] == "one\ntwo"


def test_endpoint_change(config):
    change = {"model": "openai/new", "base": "https://example.org/v1"}
    before = config.read_bytes()
    with pytest.raises(ValueError, match="API key"):
        llm.save(config, change)
    assert config.read_bytes() == before
    llm.save(config, {**change, "key": ""})
    assert not llm.current(config)["has_key"]


@pytest.mark.parametrize("value", ["https://user:pass@example.org", "file:///tmp", "https://example.org?key=x"])
def test_invalid_base(config, value):
    with pytest.raises(ValueError):
        llm.save(config, {"model": "openai/new", "base": value, "key": ""})


def test_prefs_limits(config):
    fields = prefs.fields(config)
    assert fields["fetch_concurrency"]["type"] == "integer"
    assert fields["fetch_timeout_read"]["type"] == "number"
    assert fields["log_format"]["choices"] == ["console", "json"]
    assert fields["expand_seeds_count"]["minimum"] == 0
    assert fields["expand_search_count"]["minimum"] == 1
    prefs.save(config, {"feed_scrolls": "0", "fetch_max_retries": "0"})
    with pytest.raises(ValueError, match="EXPAND_SEARCH_COUNT"):
        prefs.save(config, {"expand_search_count": "0"})


@pytest.mark.parametrize(
    "name",
    [
        "candidate_buffer_size",
        "browser_max_payload_bytes",
        "llm_max_output_tokens",
        "llm_max_batch_chars",
        "llm_dedup_max_chars",
    ],
)
def test_positive_limits(config, name):
    assert prefs.rules(name)["minimum"] == 1
    prefs.save(config, {name: "1"})
    with pytest.raises(ValueError, match=name.upper()):
        prefs.save(config, {name: "0"})


@pytest.mark.parametrize("name", ["feed_scrolls", "fetch_max_retries"])
def test_nonnegative_counts(config, name):
    assert prefs.rules(name)["minimum"] == 0
    with pytest.raises(ValueError, match=name.upper()):
        prefs.save(config, {name: "-1"})


@pytest.mark.parametrize("name", ["fetch_timeout_connect", "fetch_timeout_read", "extract_timeout"])
def test_timeout_limits(config, name):
    assert prefs.rules(name)["exclusiveMinimum"] == 0
    prefs.save(config, {name: "0.5"})
    before = config.read_bytes()
    for value in ("0", "-1", "NaN", "inf", "-inf"):
        with pytest.raises(ValueError, match=name.upper()):
            prefs.save(config, {"feed_scrolls": "2", name: value})
        assert config.read_bytes() == before


def test_prefs_update(config):
    prefs.save(config, {"expand_seeds_count": "0", "fetch_timeout_read": "2.5"})
    values = dotenv_values(config)
    assert values["EXPAND_SEEDS_COUNT"] == "0"
    assert values["FETCH_TIMEOUT_READ"] == "2.5"
    assert values["LLM_API_KEY"] == "sample"
    assert "sample" not in str(prefs.fields(config))


@pytest.mark.parametrize(
    "changes",
    [
        {"llm_api_key": "x"},
        {"result_dir": "private"},
        {"log_level": "bad"},
        {"fetch_concurrency": "0"},
        {"fetch_timeout_read": "invalid"},
    ],
)
def test_invalid_settings(config, changes):
    before = config.read_bytes()
    with pytest.raises(ValueError):
        prefs.save(config, changes)
    assert config.read_bytes() == before


def test_source_extras():
    assert install.extras_for(["instagram", "reddit", "rss"]) == ("browser", "rss")
    with pytest.raises(ValueError):
        install.extras_for(["--help"])


@pytest.mark.parametrize("model_first", [True, False])
def test_first_save(config, model_first):
    config.unlink()
    connection = {"model": "openai/new", "base": "", "key": "sample"}
    if model_first:
        llm.save(config, connection)
    prefs.save(config, {"fetch_concurrency": "3"})
    if not model_first:
        llm.save(config, connection)
    assert dotenv_values(config) == {
        "LLM_MODEL": "openai/new",
        "LLM_API_KEY": "sample",
        "FETCH_CONCURRENCY": "3",
    }


def test_bare_model_save(tmp_path):
    root = Path(__file__).resolve().parents[1]
    script = """
import sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
from crawlme.config import llm
llm.save(Path(".env"), {"model": "openai/test", "base": "", "key": "sample"})
"""
    subprocess.run(  # noqa: S603
        [sys.executable, "-S", "-c", script, str(root / "src")], cwd=tmp_path, check=True
    )
    assert dotenv_values(tmp_path / ".env") == {"LLM_MODEL": "openai/test", "LLM_API_KEY": "sample"}


def test_local_catalog(tmp_path):
    folder = tmp_path / "Lib/site-packages/litellm"
    folder.mkdir(parents=True)
    catalog = {
        "openai/chat": {"litellm_provider": "openai", "mode": "chat"},
        "openai/embed": {"litellm_provider": "openai", "mode": "embedding"},
    }
    (folder / "model_prices_and_context_window_backup.json").write_text(json.dumps(catalog))
    assert llm.catalog(tmp_path) == {"openai": ["chat"]}


@pytest.mark.parametrize("entry", ["dashboard", "wizard"])
def test_bare_entry(tmp_path, entry):
    script = Path(__file__).resolve().parents[1] / "bin" / entry
    if sys.platform != "win32":
        assert script.stat().st_mode & 0o111
    args = ["--session"] if entry == "wizard" else ["--help"]
    subprocess.run(  # noqa: S603
        [sys.executable, "-IS", str(script), *args], cwd=tmp_path, input="\n", text=True, check=True, timeout=10
    )
