"""Preset CLI with temporary run databases and local files."""

import json
import sqlite3
import sys
from contextlib import closing

import pytest

from crawlme.checkpoint import VERSION, decode_checkpoint
from crawlme.config import Settings, preset
from crawlme.ui.cli import main


@pytest.fixture(autouse=True)
def workspace(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)


def _preset(monkeypatch, *args):
    monkeypatch.setattr(sys, "argv", ["crawl", "preset", *args])
    main()


def test_preset_commands(tmp_path, monkeypatch, capsys):
    root = tmp_path / "runs"
    folder = root / "run" / "db"
    folder.mkdir(parents=True)
    db = folder / "crawl.db"
    config = Settings(
        prompt="news",
        since="7 days",
        seeds=["https://example.org/a,b"],
        max_pages=0,
        analysis_enabled=False,
        llm_api_key="private",
        llm_base_url="https://private",
        llm_model="local",
        llm_analyze_reasoning_effort="high",
        llm_dedup_reasoning_effort="low",
        llm_concurrency=11,
        fetch_concurrency=12,
        fetch_timeout_read=45,
        fetch_max_retries=4,
        expand_search_count=6,
        browser_storage_state=["ig-session.json"],
    )
    snapshot = {"version": VERSION, "task": {"task_id": "original"}, "settings": config.checkpoint_dump()}
    assert "private" not in json.dumps(snapshot)
    assert snapshot["settings"]["llm_model"] == "local"
    with closing(sqlite3.connect(db)) as con:
        con.execute("CREATE TABLE tasks (task_id)")
        con.execute("INSERT INTO tasks VALUES ('original')")
        con.execute("CREATE TABLE checkpoints (checkpoint_id, checkpoint_json)")
        con.execute("INSERT INTO checkpoints VALUES (?, ?)", ("original-latest", json.dumps(snapshot)))
        con.commit()
    _preset(monkeypatch, "save", "weekly", "--from-task", "original", "--result-dir", str(root))
    db.unlink()
    capsys.readouterr()
    _preset(monkeypatch, "list")
    assert capsys.readouterr().out.strip() == "weekly"
    _preset(monkeypatch, "show", "weekly")
    data = json.loads(capsys.readouterr().out)
    assert data == config.preset_dump()
    assert data["seeds"] == config.seeds
    assert data["since"] == "7 days"
    assert data["max_pages"] == 0
    assert not data["analysis_enabled"]
    assert data["browser_storage_state"] == ["ig-session.json"]
    for key in (
        "llm_analyze_reasoning_effort",
        "llm_dedup_reasoning_effort",
        "fetch_concurrency",
        "expand_search_count",
    ):
        assert key not in data
        assert snapshot["settings"][key] == getattr(config, key)
    assert not {"llm_model", "llm_api_key", "llm_base_url", "result_dir"} & data.keys()
    _preset(monkeypatch, "delete", "weekly")
    assert not preset.names()


def test_old_task(tmp_path, monkeypatch, capsys):
    folder = tmp_path / "old" / "db"
    folder.mkdir(parents=True)
    with closing(sqlite3.connect(folder / "crawl.db")) as con:
        con.execute("CREATE TABLE tasks (task_id)")
        con.execute("INSERT INTO tasks VALUES ('old')")
        con.execute("CREATE TABLE checkpoints (checkpoint_id, checkpoint_json)")
        con.commit()
    with pytest.raises(SystemExit) as exc:
        _preset(monkeypatch, "save", "news", "--from-task", "old", "--result-dir", str(tmp_path))
    assert exc.value.code == 1
    assert "no saved checkpoint" in capsys.readouterr().err
    assert not preset.names()


def test_preset_conflict():
    original = Settings(prompt="news")
    preset.save("news", original)
    with pytest.raises(ValueError, match="already exists"):
        preset.save("news", Settings(prompt="changed"))
    assert preset.load("news") == original.preset_dump()


@pytest.mark.parametrize("name", ["../other", "other/name", "other.json", ".", ""])
def test_preset_name(name):
    with pytest.raises(ValueError):
        preset.save(name, Settings(prompt="news"))


def test_bad_preset():
    path = preset.save("news", Settings(prompt="news"))
    path.write_text("{", encoding="utf-8")
    with pytest.raises(ValueError, match="invalid"):
        preset.load("news")
    preset.delete("news")
    with pytest.raises(ValueError, match="not found"):
        preset.load("news")


def _snapshot(settings, version=VERSION):
    return json.dumps({"version": version, "task": {"task_id": "test"}, "settings": settings})


@pytest.mark.parametrize("key", ["llm_api_key", "llm_base_url", "unknown"])
def test_private_settings(key):
    path = preset.save("news", Settings(prompt="news"))
    injected = {"prompt": "news", key: "private"}
    path.write_text(json.dumps(injected), encoding="utf-8")
    with pytest.raises(ValueError, match="unsupported"):
        preset.load("news")
    with pytest.raises(ValueError, match="Invalid checkpoint"):
        decode_checkpoint(_snapshot({**Settings().checkpoint_dump(), **injected}), "test")


def test_checkpoint_zero_limits():
    saved = Settings(_env_file=None).checkpoint_dump()
    saved.update(fetch_max_retries=0, feed_scrolls=0)
    _, restored = decode_checkpoint(_snapshot(saved), "test")
    assert restored.fetch_max_retries == restored.feed_scrolls == 0
    for name in ("llm_max_output_tokens", "fetch_timeout_read"):
        with pytest.raises(ValueError, match=name):
            decode_checkpoint(_snapshot({**saved, name: 0}), "test")


def test_incomplete_checkpoint():
    saved = Settings(prompt="news").checkpoint_dump()
    del saved["seeds"]
    with pytest.raises(ValueError, match="Invalid checkpoint"):
        decode_checkpoint(_snapshot(saved), "test")


def test_settings_version():
    with pytest.raises(ValueError, match="unsupported checkpoint version"):
        decode_checkpoint(_snapshot(Settings().checkpoint_dump(), VERSION - 1), "test")


@pytest.mark.parametrize("raw", ["{", _snapshot({})])
def test_invalid_snapshot(raw):
    with pytest.raises(ValueError, match="Invalid checkpoint for task other"):
        decode_checkpoint(raw, "other")


def test_preset_env(monkeypatch, capsys):
    cfg = Settings(prompt="news", seeds=["https://example.org"], max_pages=12, dedup_enabled=False)
    preset.save("news", cfg)
    monkeypatch.setenv("FETCH_CONCURRENCY", "0")
    _preset(monkeypatch, "show", "news")
    assert json.loads(capsys.readouterr().out) == cfg.preset_dump()

    monkeypatch.setattr(sys, "argv", ["crawl", "run", "--preset", "news"])
    with pytest.raises(SystemExit):
        main()
    error = capsys.readouterr().err
    assert "fetch_concurrency" in error and "Preset 'news'" not in error


def test_invalid_fetcher():
    path = preset.save("news", Settings(prompt="news"))
    path.write_text('{"prompt":"news","fetcher":"wrong"}')
    with pytest.raises(ValueError, match=r"news.*fetcher"):
        preset.load("news")


def test_resolved_options(monkeypatch):
    monkeypatch.setenv("LOG_LEVEL", "WARNING")
    cfg = Settings(prompt="news", max_pages=123)
    cfg.browser_storage_state = [".crawlme/ig-session.json"]
    preset.save("weekly", cfg)
    monkeypatch.setenv("LOG_LEVEL", "INFO")
    _, restored = decode_checkpoint(_snapshot(cfg.checkpoint_dump()), "test")
    saved = preset.load("weekly")
    assert restored.preset_dump() == saved
    assert saved["max_pages"] == 123
    assert saved["log_level"] == "WARNING"
    assert saved["domain_budget"] == 0
    assert saved["browser_storage_state"] == cfg.browser_storage_state
    assert "preset_fields" not in cfg.checkpoint_dump()


def test_failed_overwrite(monkeypatch):
    path = preset.save("daily", Settings(prompt="original"))
    original = path.read_bytes()

    def fail(source, target):
        raise OSError("write failed")

    monkeypatch.setattr(type(path), "replace", fail)
    with pytest.raises(ValueError, match="write failed"):
        preset.save("daily", Settings(prompt="edited"), overwrite=True)
    assert path.read_bytes() == original
    assert list(path.parent.iterdir()) == [path]
