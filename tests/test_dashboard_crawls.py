"""Dashboard crawl requests without starting a crawler."""

import json
from unittest.mock import patch

import pytest

from crawlme.config import DEFAULTS, Settings, preset
from dashboard.crawls import arguments, manage_preset, options
from dashboard.jobs import BusyError, Jobs
from scripts.wizard import session


def test_crawl_args(tmp_path, monkeypatch):
    monkeypatch.setattr(session, "ROOT", tmp_path)
    paths = [session.session_path(name) for name in ("instagram", "reddit")]
    for path in paths:
        (tmp_path / path).parent.mkdir(exist_ok=True)
        (tmp_path / path).touch()
    data = {
        "prompt": "--ignore-robots",
        "platform": ["instagram", "reddit"],
        "expand-seeds": "on",
        "session": ["instagram", "reddit"],
        "page-budget": "20",
        "analysis": "",
    }
    assert arguments(data, tmp_path) == [
        "run",
        f"--result-dir={tmp_path}",
        "--platform=instagram,reddit",
        *(f"--session={path}" for path in paths),
        "--page-budget=20",
        "--",
        "--ignore-robots",
    ]


@pytest.mark.parametrize(
    "fields",
    [
        {"seeds": "local.json"},
        {"seeds": "https://example.org/\nfile:///tmp/file"},
        {"session": ["../local.json"]},
        {"platform": ["unknown"]},
        {"result-dir": "../other"},
        {"page-budget": "-1"},
        {"analysis": "invalid"},
        {"ignore-robots": True},
        {"prompt": ""},
    ],
)
def test_crawl_inputs(tmp_path, fields):
    with pytest.raises(ValueError):
        arguments({"prompt": "goal", "seeds": "https://example.org/", **fields}, tmp_path)


@pytest.mark.parametrize(("code", "state"), [(0, "completed"), (1, "failed")])
def test_job_output(tmp_path, code, state):
    jobs = Jobs()
    data = {"prompt": "goal", "seeds": "https://example.org/"}
    with (
        patch("dashboard.jobs.subprocess.Popen") as launch,
        patch("dashboard.jobs.Thread") as thread,
        patch("dashboard.jobs.settings.read", return_value={"llm_api_key": "private"}),
    ):
        jobs.start(data, tmp_path)
        with pytest.raises(BusyError):
            jobs.start(data, tmp_path)
        launch.assert_called_once()
        launch.return_value.stdout = ["private\n"]
        launch.return_value.returncode = code
        worker = thread.call_args.kwargs
        worker["target"](*worker["args"])
    assert jobs.status() == {"id": 1, "state": state, "prompt": "goal", "lines": ["[redacted]"]}


@pytest.mark.parametrize(
    "content",
    [
        ["https://example.org/a,b"],
        {"seeds": ["https://example.org/"], "allowed_domains": ["example.org"]},
    ],
)
def test_seed_file(tmp_path, content):
    path = tmp_path / "seeds.json"
    args = arguments({"prompt": "goal", "seed-file": content, "expand-seeds": "on"}, tmp_path, path)
    assert f"--seeds={path}" in args
    assert "--expand-seeds" in args
    assert json.loads(path.read_text()) == content


@pytest.mark.parametrize("content", [[], "local.json", ["file:///local"], {"seeds": "invalid"}])
def test_bad_seed_file(tmp_path, content):
    with pytest.raises(ValueError):
        arguments({"prompt": "goal", "seed-file": content}, tmp_path, tmp_path / "seeds.json")


def test_limit_defaults(monkeypatch):
    monkeypatch.setenv("DOMAIN_BUDGET", "19")
    monkeypatch.setenv("ANALYZER_MAX_CHARS", "700")
    data = options()
    assert data["limits"]["domain-budget"]["default"] == DEFAULTS.domain_budget
    assert data["analyzer_chars"] == 700


def test_disabled_switches(monkeypatch, tmp_path):
    monkeypatch.setenv("EXPAND_SEEDS", "true")
    switches = options()["switches"]
    assert switches["expand-seeds"]
    fields = {"prompt": "news", "seeds": "https://example.org"}
    args = arguments({**fields, **dict.fromkeys(switches, "off")}, tmp_path)
    for flag in ("expand-seeds", "ignore-robots", "recall"):
        assert f"--no-{flag}" in args
    assert "--no-draining" not in args


def test_disabled_search(tmp_path):
    with pytest.raises(ValueError, match="requires seed expansion"):
        arguments({"prompt": "news", "expand-seeds": "off", "platform": ["reddit"]}, tmp_path)


def test_task_preset(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    cfg = Settings(
        prompt="news",
        seeds=["https://example.org/a,b", "https://example.org/c"],
        allowed_domains=["example.org"],
        browser_storage_state=["custom.json"],
        max_pages=12,
        dedup_enabled=False,
        llm_api_key="private",
    )
    with patch("crawlme.checkpoint.load_settings", return_value=cfg) as load:
        saved = manage_preset({"action": "save", "task": "old", "name": "daily"}, tmp_path)
        load.assert_awaited_once_with(tmp_path, "old")
    assert options()["presets"] == ["daily"]
    form = manage_preset({"action": "load", "name": "daily"}, tmp_path)
    assert form == saved["form"]
    assert "private" not in json.dumps(form)
    assert form["session"] == ["custom.json"]
    assert form["seeds"].splitlines() == cfg.seeds
    assert form["page-budget"] == 12
    assert form["dedup"] == "off"
    manage_preset({"action": "delete", "name": "daily"}, tmp_path)
    assert preset.names() == []


def test_preset_overrides(tmp_path):
    data = {"preset": "daily", "prompt": "news", "platform": ["reddit"], "save-preset": "weekly"}
    args = arguments(data, tmp_path)
    assert "--preset=daily" in args
    assert "--save-preset=weekly" in args
    assert "--seeds=" in args
    assert not any(arg.startswith("--session") for arg in args)
    args = arguments({**data, "session": [], "since": "", "allowed-domains": ""}, tmp_path)
    assert {"--session=", "--since=", "--allowed-domains="} <= set(args)


def test_preset_seed_domains(tmp_path):
    content = {"seeds": ["https://example.org"], "allowed_domains": ["example.org"]}
    data = {"preset": "daily", "prompt": "news", "seed-file": content, "allowed-domains": ""}
    args = arguments(data, tmp_path, tmp_path / "seeds.json")
    assert "--platform=" in args
    assert "--allowed-domains=" not in args
