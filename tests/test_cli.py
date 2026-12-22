from __future__ import annotations

import argparse
import datetime
import json
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from crawlme.errors import ErrorHandler
from crawlme.goals.enhancer import EnhancedGoal, GoalEnhancer
from crawlme.pioneer.ranker import LLMRanker
from crawlme.runtime import Limits, Progress, RunState, Stats
from crawlme.scheduler.engine import create_engine
from crawlme.scheduler.pipelines.crawl import CrawlPipeline
from crawlme.ui.cli import main


@pytest.fixture(autouse=True)
def _inert_goal_enhancer(monkeypatch):
    """Keep CLI tests hermetic: never touch a real LLM, whatever the
    developer's .env says."""

    def _inert(cls, settings, *, budget=None):
        return GoalEnhancer(None)

    monkeypatch.setattr(GoalEnhancer, "from_settings", classmethod(_inert))


@pytest.fixture(autouse=True)
def _inert_llm_ranker(monkeypatch):
    """Same for the LLM ranking stage: skip it in CLI tests."""

    def _inert(cls, settings, *, budget=None):
        return None

    monkeypatch.setattr(LLMRanker, "from_settings", classmethod(_inert))


@pytest.mark.parametrize("flags, expected", [([], None), (["--dedup", "on"], "on"), (["--dedup", "off"], "off")])
def test_dedup_flag(flags, expected):
    with (
        patch("sys.argv", ["crawl", "run", "test", *flags]),
        patch("crawlme.ui.cli._dispatch", new_callable=AsyncMock) as dispatch,
    ):
        main()
    assert dispatch.call_args.args[0].dedup == expected


def _capturing_factory(captured: dict):
    """Factory stub that records the Settings / goal / overrides it receives."""

    def _capture(cfg, goal=None, **overrides):
        captured["cfg"] = cfg
        captured["goal"] = goal
        captured["overrides"] = overrides
        sched = MagicMock()

        sched.error_handler = ErrorHandler()
        sched._goal_enhancer = GoalEnhancer.from_settings(cfg)
        sched.startup = CrawlPipeline.startup.__get__(sched)
        sched._prepare_sources = CrawlPipeline._prepare_sources.__get__(sched)
        sched.ingest_seeds = AsyncMock()
        sched.expand_seeds = AsyncMock(return_value=[])
        sched.run_state = RunState(limits=Limits(), progress=Progress(), stats=Stats())
        sched.monitor = None
        sched.checkpoint = None
        sched.aclose = AsyncMock()
        sched.run = AsyncMock(side_effect=lambda input, context: captured.update(goal=input.goal))
        return sched

    return _capture


def test_print_start(capsys):
    with (
        patch("sys.argv", ["crawl", "run", "news", "--seeds", "https://example.org", "--print-start"]),
        patch("crawlme.ui.cli.run.create_crawl", side_effect=_capturing_factory({})),
    ):
        main()
    event = json.loads(capsys.readouterr().out.splitlines()[0])
    assert event["event"] == "task_started"
    assert event["task_id"] and event["run_dir"]


@pytest.mark.parametrize(("flag", "enabled"), [("--expand-seeds", True), ("--no-expand-seeds", False)])
def test_seed_expansion_flag(flag, enabled):
    captured: dict = {}
    with (
        patch("sys.argv", ["crawl", "run", "test", "--seeds", "https://example.com", flag]),
        patch("crawlme.ui.cli.run.create_crawl", side_effect=_capturing_factory(captured)),
    ):
        main()
    assert captured["cfg"].expand_seeds is enabled


def test_flags_win(tmp_path):
    """Per-run flags override Settings; goal budgets land in Goal."""
    captured: dict = {}
    fake_results = tmp_path / "fake-results"

    argv = [
        "crawl",
        "run",
        "test prompt",
        "--seeds",
        "https://example.com",
        "--ignore-robots",
        "--domain-budget",
        "7",
        "--analyzer-max-chars",
        "3000",
        "--log-level",
        "WARNING",
        "--max-pages",
        "42",
        "--result-dir",
        str(fake_results),
    ]
    with patch("sys.argv", argv):
        with patch("crawlme.ui.cli.run.create_crawl", side_effect=_capturing_factory(captured)):
            try:
                main()
            except SystemExit:
                pass

    cfg = captured["cfg"]
    goal = captured["goal"]
    # Flags -> Settings
    assert cfg.ignore_robots is True
    assert str(cfg.result_dir) == str(fake_results)
    assert cfg.log_level == "WARNING"
    assert cfg.analyzer_max_chars == 3000
    # Flags -> Goal
    assert goal.max_pages == 42
    assert goal.domain_budget == 7


def test_goal_enhanced(monkeypatch):
    """When the enhancer produces fields, they land on the goal."""
    captured: dict = {}

    class _StubEnhancer:
        @classmethod
        def from_settings(cls, settings, *, budget=None):
            return cls()

        async def enhance(self, goal):
            return EnhancedGoal(statement="Find ML papers", keywords=["ml", "papers"], since=None)

    monkeypatch.setattr(GoalEnhancer, "from_settings", _StubEnhancer.from_settings)
    with patch("sys.argv", ["crawl", "run", "test prompt", "--seeds", "https://example.com"]):
        with patch("crawlme.ui.cli.run.create_crawl", side_effect=_capturing_factory(captured)):
            try:
                main()
            except SystemExit:
                pass

    goal = captured["goal"]
    assert goal.goal_statement == "Find ML papers"
    assert goal.keywords == ["ml", "papers"]


def test_session_browser(_installed, tmp_path):
    """Asking to crawl as someone and getting plain httpx would crawl
    the logged-out site and report it as the site.

    Asserted on where a candidate lands rather than on a settings
    value: the run is free to fetch a shop the analyser endorsed with
    plain HTTP, and does, because the cookies mean nothing there.
    """
    captured: dict = {}
    # A real file: the run refuses to start without one, deliberately.
    session = tmp_path / "state.json"
    session.write_text('{"cookies": [{"name": "s", "value": "x"}], "origins": []}')
    state = str(session)
    argv = ["crawl", "run", "test prompt", "--seeds", "https://example.com", "--session", state, "--fetcher", "auto"]
    with patch("sys.argv", argv):
        with patch("crawlme.ui.cli.run.create_crawl", side_effect=_capturing_factory(captured)):
            try:
                main()
            except SystemExit:
                pass
    from crawlme.digest import PlaywrightFetcher
    from crawlme.scheduler.pipelines.factory import _build_fetcher

    cfg = captured["cfg"]
    assert cfg.browser_storage_state == [state]
    from crawlme.browser import BrowserSession

    merged = BrowserSession.load(cfg.browser_storage_state).storage_state
    fetcher = _build_fetcher(cfg, storage_state=merged)
    platform = fetcher._pick("https://www.instagram.com/someone/")
    assert isinstance(platform, PlaywrightFetcher)
    assert platform._storage_state is merged
    assert not isinstance(fetcher._pick("https://a-shop.example.com/promo"), PlaywrightFetcher)


def test_analysis_off():
    """--analysis off disables the whole subsystem via Settings."""
    captured: dict = {}
    argv = ["crawl", "run", "test prompt", "--seeds", "https://example.com", "--analysis", "off"]
    with patch("sys.argv", argv):
        with patch("crawlme.ui.cli.run.create_crawl", side_effect=_capturing_factory(captured)):
            try:
                main()
            except SystemExit:
                pass
    assert captured["cfg"].analysis_enabled is False


def test_prints_summary(capsys):
    """After a run, the terminal report shows the numbers that matter."""

    def _capture(cfg, goal=None, **overrides):
        sched = _capturing_factory({})(cfg, goal, **overrides)
        sched.summary = lambda: {
            "pages_fetched": 5,
            "tokens_used": 1234,
            "candidates_discovered": 100,
            "candidates_ranked": 30,
            "fetch_errors": 1,
            "analyses": {"RELEVANT": 2, "IRRELEVANT": 1},
            "duration_sec": 7.5,
        }
        return sched

    with patch("sys.argv", ["crawl", "run", "test prompt", "--seeds", "https://example.com"]):
        with patch("crawlme.ui.cli.run.create_crawl", side_effect=_capture):
            try:
                main()
            except SystemExit:
                pass

    out = capsys.readouterr().out
    assert "crawl finished" in out
    assert "5 fetched" in out
    assert "100 links discovered" in out
    assert "2 RELEVANT" in out
    assert "7.5s" in out


@pytest.mark.parametrize("log_format", ["console", "json"])
@pytest.mark.parametrize("log_level", ["INFO", "WARNING", "OFF"])
def test_summary_in_log(tmp_path, capsys, log_format, log_level):
    import asyncio
    import logging

    from crawlme.config import Settings
    from crawlme.llm import TokenBudget
    from crawlme.logging import setup_logging, to_file
    from crawlme.ui.cli import _dispatch
    from crawlme.ui.cli.report import make_report

    scheduler = MagicMock()
    scheduler.pipeline.summary.return_value = {
        "pages_fetched": 2,
        "seeds": {"seed": {"url": "https://example.com/", "funnel": (3, 2, 2, 2, 2, 1)}},
    }
    root = logging.getLogger()
    path = tmp_path / "log"
    with patch.object(root, "handlers", []), patch.object(root, "level", logging.INFO):
        setup_logging(Settings(log_level=log_level, log_format=log_format), force=True)
        to_file(str(path))
        try:
            budget = TokenBudget(limit=100)
            budget.record(12, 8, stage="dedup")
            report = make_report({**scheduler.pipeline.summary(), "state": "COMPLETED", "usage": budget.dump()})
            with patch("crawlme.ui.cli.run.cmd_run", AsyncMock(return_value=report)):
                asyncio.run(_dispatch(argparse.Namespace(command="run")))
            captured = capsys.readouterr()
            saved = path.read_text()
            assert captured.out.strip() in saved
            assert "https://example.com/" in saved
            assert "dedup" in saved
            assert "12 in / 8 out" in saved
            assert saved.count("crawl finished") == 1
            assert captured.out.count("crawl finished") == 1
            assert "crawl finished" not in captured.err
        finally:
            for handler in root.handlers:
                handler.close()


# reading a moment off the command line ---------------------------------


def test_since_relative() -> None:
    from crawlme.ui.cli.cutoff import read_cutoff

    cutoff = read_cutoff("1 week", flag="--since")
    delta = datetime.datetime.now(datetime.timezone.utc) - cutoff
    assert 6.9 < delta.days + delta.seconds / 86400 < 7.1


def test_since_absolute() -> None:
    from crawlme.ui.cli.cutoff import read_cutoff

    cutoff = read_cutoff("2026-08-01", flag="--since")
    assert cutoff.tzinfo is not None
    assert (cutoff.year, cutoff.month, cutoff.day) == (2026, 8, 1)


def test_offset_turns_around() -> None:
    """The same words mean a week back for what was published and a week
    forward for what is still to come."""
    from crawlme.ui.cli.cutoff import read_cutoff

    back = read_cutoff("1 week", flag="--since")
    ahead = read_cutoff("1 week", flag="--during", ahead=True)
    assert back < datetime.datetime.now(datetime.timezone.utc) < ahead
    assert 13.9 < (ahead - back).days + 0.1 < 14.2


def test_since_garbage() -> None:
    from crawlme.ui.cli.cutoff import read_cutoff

    with pytest.raises(ValueError):
        read_cutoff("whenever", flag="--since")


# where the entry points come from ---------------------------------------


def test_seeds_file(tmp_path):
    path = tmp_path / "seeds.json"
    path.write_text('{"seeds":["https://example.com/a,b"],"allowed_domains":["example.com"]}')
    captured: dict = {}
    argv = ["crawl", "run", "news", "--seeds", str(path), "--since", "7 days", "--draining", "--dedup", "off"]
    with patch("sys.argv", argv), patch("crawlme.ui.cli.run.create_crawl", side_effect=_capturing_factory(captured)):
        main()
    cfg = captured["cfg"]
    assert cfg.prompt == "news"
    assert cfg.seeds == ["https://example.com/a,b"]
    assert cfg.allowed_domains == ["example.com"]
    assert cfg.since == "7 days"
    assert cfg.max_pages == 0
    assert not cfg.dedup_enabled


def test_recall_flag(tmp_path):
    """Trading tokens for coverage is a per-run choice, so it is a flag."""
    captured: dict = {}
    argv = ["crawl", "run", "p", "--seeds", "https://example.com", "--recall", "--result-dir", str(tmp_path)]
    with patch("sys.argv", argv):
        with patch("crawlme.ui.cli.run.create_crawl", side_effect=_capturing_factory(captured)):
            try:
                main()
            except SystemExit:
                pass
    assert captured["cfg"].recall is True


def test_no_domain_limit(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("DOMAIN_BUDGET", raising=False)
    captured = {}
    with (
        patch("sys.argv", ["crawl", "run", "news", "--seeds", "https://example.org/"]),
        patch("crawlme.ui.cli.run.create_crawl", side_effect=_capturing_factory(captured)),
    ):
        main()
    assert captured["goal"].domain_budget == 0


def test_budget_explicit(_installed, tmp_path):
    captured: dict = {}
    argv = [
        "crawl",
        "run",
        "p",
        "--seeds",
        "https://instagram.com/a/",
        "--session",
        _session(tmp_path),
        "--domain-budget",
        "5",
        "--result-dir",
        str(tmp_path),
    ]
    with patch("sys.argv", argv):
        with patch("crawlme.ui.cli.run.create_crawl", side_effect=_capturing_factory(captured)):
            try:
                main()
            except SystemExit:
                pass
    assert captured["goal"].domain_budget == 5


def test_budget_aliases(tmp_path):
    """--max-pages is in every command line already written."""
    captured: dict = {}
    argv = ["crawl", "run", "p", "--seeds", "https://example.com", "--max-pages", "7", "--result-dir", str(tmp_path)]
    with patch("sys.argv", argv):
        with patch("crawlme.ui.cli.run.create_crawl", side_effect=_capturing_factory(captured)):
            try:
                main()
            except SystemExit:
                pass
    assert captured["goal"].max_pages == 7


def _session(tmp_path) -> str:
    """An Instagram session with a custom filename."""
    f = tmp_path / "session.json"
    f.write_text('{"cookies": [{"domain": ".instagram.com", "name": "s", "value": "x"}], "origins": []}')
    return str(f)


@pytest.fixture
def _installed():
    """Say every optional extra is present, whatever this machine has.

    A session implies a browser, and a browser is an optional install
    that CI does not carry: without this, tests about flags reaching
    Settings would fail on the extras check instead, several steps
    before the thing they are about.
    """
    with patch("crawlme.ui.cli.run.importlib.util.find_spec", return_value=object()):
        yield


# the session preflight ---------------------------------------------------


@pytest.mark.parametrize(
    "content, message",
    [
        (None, "Session file not found"),
        ("{", "not readable JSON"),
        ('{"cookies":[{"name":"id","value":"x","expires":1}]}', "expired"),
    ],
)
def test_session_file_error(tmp_path, capsys, _installed, content, message):
    if content is not None:
        (tmp_path / "my session.json").write_text(content)
    argv = [
        "crawl",
        "run",
        "p",
        "--seeds",
        "https://instagram.com/x/",
        "--session",
        str(tmp_path / "my session.json"),
    ]
    with patch("sys.argv", argv):
        with pytest.raises(SystemExit):
            main()
    err = capsys.readouterr().err
    assert message in err
    assert "my session.json" in err
    assert f"crawl session '{tmp_path / 'my session.json'}' --feed PLATFORM" in err
    assert ("--force" in err) == (content is not None)
    assert "use --session" in err


@pytest.mark.parametrize("file", [False, True])
def test_missing_instagram(tmp_path, capsys, monkeypatch, file):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("BROWSER_STORAGE_STATE", "[]")
    seeds = "https://www.instagram.com/cafe/"
    if file:
        path = tmp_path / "seeds.json"
        path.write_text('{"seeds": ["https://www.instagram.com/cafe/"]}')
        seeds = str(path)
    with (
        patch("sys.argv", ["crawl", "run", "test", "--seeds", seeds]),
        patch("crawlme.ui.cli.run.create_crawl") as create,
    ):
        with pytest.raises(SystemExit):
            main()
    create.assert_not_called()
    err = capsys.readouterr().err
    assert "crawling instagram needs a session" in err
    assert "crawl session .crawlme/ig-session.json --feed instagram" in err


@pytest.mark.parametrize(
    "flags",
    [
        ["--platform", "reddit"],
        ["--seeds", "https://reddit.com/r/coffee/", "--expand-seeds"],
        ["--seeds", "https://reddit.com/r/coffee/", "--platform", "instagram"],
    ],
)
def test_reddit_search_requires_matching_session(tmp_path, capsys, monkeypatch, flags):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("LLM_API_KEY", "test")
    path = _session(tmp_path)
    with (
        patch("sys.argv", ["crawl", "run", "test", *flags, "--session", path]),
        patch("crawlme.ui.cli.run.create_crawl") as create,
        pytest.raises(SystemExit),
    ):
        main()
    create.assert_not_called()
    err = capsys.readouterr().err
    assert "searching reddit needs a session" in err
    assert f"--session {path} .crawlme/reddit-session.json" in err


def test_multi_platform_session_check(tmp_path, monkeypatch, capsys, _installed):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("LLM_API_KEY", "test")
    instagram = _session(tmp_path)
    reddit = tmp_path / "custom.json"
    reddit.write_text('{"cookies": [{"domain": ".reddit.com", "name": "s", "value": "x"}]}')
    argv = ["crawl", "run", "test", "--platform", "instagram,reddit", "--session", instagram]
    with patch("sys.argv", argv), pytest.raises(SystemExit):
        main()
    err = capsys.readouterr().err
    assert "--feed reddit" in err
    assert "--feed instagram" not in err
    captured = {}
    with (
        patch("sys.argv", [*argv, str(reddit)]),
        patch("crawlme.ui.cli.run.create_crawl", side_effect=_capturing_factory(captured)),
    ):
        main()
    assert captured["cfg"].browser_storage_state == [instagram, str(reddit)]


def test_reddit_fetch_without_search(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("LLM_API_KEY", "test")
    monkeypatch.setenv("BROWSER_STORAGE_STATE", "[]")
    monkeypatch.setenv("EXPAND_SEEDS", "false")
    captured = {}
    with (
        patch("sys.argv", ["crawl", "run", "test", "--seeds", "https://reddit.com/r/coffee/"]),
        patch("crawlme.ui.cli.run.create_crawl", side_effect=_capturing_factory(captured)),
    ):
        main()
    assert not captured["cfg"].expand_seeds


def test_instagram_env_session(tmp_path, monkeypatch, _installed):
    session = tmp_path / "state.json"
    session.write_text('{"cookies": [{"domain": ".instagram.com", "name": "s", "value": "x"}]}')
    monkeypatch.setenv("BROWSER_STORAGE_STATE", str(session))
    captured: dict = {}
    with (
        patch("sys.argv", ["crawl", "run", "test", "--seeds", "https://www.instagram.com/cafe/"]),
        patch("crawlme.ui.cli.run.create_crawl", side_effect=_capturing_factory(captured)),
    ):
        main()
    assert captured["cfg"].browser_storage_state == [str(session)]
    assert captured["overrides"]["session"].storage_state["cookies"][0]["domain"] == ".instagram.com"


# optional installs -------------------------------------------------------


def test_no_feedparser(capsys):
    """It used to surface as an ImportError from inside seed discovery,
    naming a package the user never asked for."""
    from crawlme.config import Settings
    from crawlme.ui.cli.run import _check_extras

    with patch("importlib.util.find_spec", return_value=None):
        with pytest.raises(ValueError) as error:
            _check_extras(Settings(seeds=["https://x/feed.xml"]))
    err = str(error.value)
    assert "a feed among the seeds needs feedparser" in err
    assert "crawl-me-maybe[rss]" in err


def test_no_playwright(capsys):
    """By the first fetch the run directory exists and the goal has
    already cost an LLM call."""
    from crawlme.config import Settings
    from crawlme.ui.cli.run import _check_extras

    with patch("importlib.util.find_spec", return_value=None):
        with pytest.raises(ValueError) as error:
            _check_extras(Settings(fetcher="browser", browser_storage_state=["s.json"]), explicit_session=True)
    err = str(error.value)
    assert "--session needs playwright" in err
    assert "playwright install chromium" in err, "the package alone does not fetch a browser"


@pytest.mark.parametrize(
    ("reason", "code"),
    [
        ("BUDGET_PAGES", 0),
        ("FRONTIER_DRAINED", 0),
        ("MAX_RELEVANT", 0),
        ("FRONTIER_DRAINED", 0),
        ("LOGIN_REQUIRED", 1),
        ("RATE_LIMITED", 1),
        ("FATAL", 1),
        ("FRONTIER_DRAINED+DOMAIN_BUDGET", 0),
        ("BUDGET_PAGES+LOGIN_REQUIRED", 1),
        (None, 0),
        ("", 0),
    ],
)
def test_refused_exits_one(reason, code):
    """A crawl the platform refused is not a crawl that found nothing.

    A scheduled job cannot tell the two apart from a zero exit code, and
    weekly that is the difference between "no new posts" and "the
    session expired a month ago".
    """
    from crawlme.ui.cli.report import exit_code

    assert exit_code(reason) == code


@pytest.mark.parametrize(
    ("flags", "expected_depth"),
    [
        ([], 5),
        (["--depth-limit", "1"], 1),
        (["--depth-limit", "3"], 3),
    ],
)
def test_session_sets_no_depth(_installed, tmp_path, flags, expected_depth):
    """A session file must not change the configured traversal depth."""
    session = tmp_path / "state.json"
    session.write_text('{"cookies": [{"name": "s", "value": "x"}], "origins": []}')
    captured: dict = {}
    argv = [
        "crawl",
        "run",
        "test prompt",
        "--seeds",
        "https://example.com",
        "--session",
        str(session),
        *flags,
    ]
    with patch("sys.argv", argv):
        with patch("crawlme.ui.cli.run.create_crawl", side_effect=_capturing_factory(captured)):
            try:
                main()
            except SystemExit:
                pass
    assert captured["goal"].depth_limit == expected_depth


@pytest.mark.parametrize(
    "domains, platform, expected",
    [
        ([["reddit.com"], [".Instagram.com"]], "instagram", "--feed instagram --force"),
        ([["instagram.com"], [".reddit.com"]], "reddit", "--feed reddit --force"),
        ([["instagram.com"], ["www.instagram.com"]], "instagram", "These files contain Instagram data"),
        ([["instagram.com", "reddit.com"]], "instagram", "could remove data for other sites"),
        ([["instagram.com", "other.org"]], "instagram", "could remove data for other sites"),
        ([["notinstagram.com"]], "instagram", "No session file could be matched"),
        ([["instagram.com"]], "", "crawl session --help"),
    ],
)
def test_login_refusal_advice(tmp_path, domains, platform, expected, capsys, _installed):
    paths = []
    for index, hosts in enumerate(domains):
        path = tmp_path / f"custom {index}.json"
        cookies = [{"domain": host, "name": "id", "value": "secret"} for host in hosts]
        path.write_text(json.dumps({"cookies": cookies}))
        paths.append(str(path))
    summary = {"state": "COMPLETED", "reason": "LOGIN_REQUIRED", "refused_platform": platform}

    def capture(cfg, goal=None, **overrides):
        pipeline = _capturing_factory({})(cfg, goal, **overrides)
        pipeline.summary.return_value = summary
        return pipeline

    with (
        patch("sys.argv", ["crawl", "run", "test", "--seeds", "https://example.com", "--session", *paths]),
        patch("crawlme.ui.cli.run.create_crawl", side_effect=capture),
        pytest.raises(SystemExit) as error,
    ):
        main()
    assert error.value.code == 1
    assert "secret" not in json.dumps(summary)
    out = capsys.readouterr().out
    assert expected in out
    assert "secret" not in out
    if "--force" in expected:
        assert f"crawl session '{paths[1]}' {expected}" in out
        assert paths[0] not in out
    else:
        assert "--force" not in out
        if len(paths) > 1:
            assert all(path in out for path in paths)


def test_unjudged_page_count():
    """Fetching outruns analysis, so a run that stops on a target leaves
    pages it paid to fetch and never judged. Without this line, "not in
    the results" and "never looked at" read the same."""
    from crawlme.ui.cli.report import format_summary

    out = format_summary(
        {"state": "COMPLETED", "reason": "MAX_RELEVANT", "pages_fetched": 78, "analyses": {"RELEVANT": 41}}
    )
    assert "37 fetched pages were never judged" in out


def test_target_overshoot():
    """Work already dispatched keeps landing after the target is met.
    Without the target beside the tally, one run asking for 15 and
    reporting 24 reads as the run ignoring what it was asked for."""
    from crawlme.ui.cli.report import format_summary

    out = format_summary(
        {"state": "COMPLETED", "reason": "MAX_RELEVANT", "max_relevant": 15, "analyses": {"RELEVANT": 24}}
    )
    assert "24 relevant against a target of 15" in out


def test_retired_sources():
    """A run now ends by every source retiring, so without this it just
    reads as a drained frontier."""
    from crawlme.ui.cli.report import format_summary

    out = format_summary(
        {
            "state": "COMPLETED",
            "reason": "FRONTIER_DRAINED",
            "retired_seeds": ["nothing in its last 20 pages", "nothing in its last 20 pages", "5 pages in a row older"],
        }
    )
    assert "3 sources" in out
    assert "nothing in its last 20 pages (2 sources)" in out


def test_survivors_and_rejects():
    from crawlme.ui.cli.report import format_summary

    out = format_summary(
        {
            "state": "COMPLETED",
            "reason": "FRONTIER_DRAINED",
            "seeds_asked": 2,
            "proposed_seeds": {"https://good.test/": ("worth it", (3, 8, 8, 12, 40, 45))},
            "rejected_seeds": [("https://bad.test/", "does not exist")],
        }
    )
    assert "3 relevant" in out
    assert "1 more it named that did not survive" in out
    assert "https://bad.test/  --  does not exist" in out


def test_tokens_split_by_stage():
    """A single total cannot be argued with. One run spent 500k and the
    report could not say which stage to turn down."""
    from crawlme.ui.cli.report import format_summary

    out = format_summary(
        {
            "state": "COMPLETED",
            "reason": "FRONTIER_DRAINED",
            "llm_calls": 3,
            "tokens_by_stage": {
                "seeds": {"used": 250, "calls": 1, "in": 100, "out": 150, "cached": 0, "thinking": 140},
                "analysis": {"used": 750, "calls": 2, "in": 700, "out": 50, "cached": 400, "thinking": 0},
            },
        }
    )
    assert "analysis  750 (75%), 2 calls, 700 in / 50 out, 400 cached, 0 thinking" in out
    # Stage order, not size order: analysis leads whichever spent more.
    assert out.index("analysis") < out.index("seeds")


@pytest.mark.parametrize("command", ["run", "resume", "replay", "dedup"])
@pytest.mark.parametrize("outcome", ["completed", "failed", "cancelled", "exception", "invalid"])
async def test_dispatch_cleanup_report(monkeypatch, capsys, outcome, command):
    import asyncio
    import logging

    from crawlme.goals import Goal
    from crawlme.llm import TokenBudget
    from crawlme.runtime import Task
    from crawlme.scheduler.pipelines import Pipeline
    from crawlme.scheduler.pipelines.crawl import CrawlInput
    from crawlme.ui.cli import _dispatch
    from crawlme.ui.cli.report import make_report

    order = []

    class Crawl(Pipeline[CrawlInput, Task]):
        async def run(self, input, context):
            if outcome == "cancelled":
                raise asyncio.CancelledError
            if outcome == "exception":
                raise RuntimeError("unhandled")
            if outcome == "invalid":
                raise ValueError("invalid input")
            input.task.state = "FAILED" if outcome == "failed" else "COMPLETED"
            input.task.stopping_reason = "FATAL" if outcome == "failed" else "FRONTIER_DRAINED"
            return input.task

        async def aclose(self):
            order.append("pipeline closed")

        def summary(self):
            assert order == ["pipeline closed"]
            return {"pages_fetched": 3}

    async def close_clients():
        order.append("clients closed")

    monkeypatch.setattr("crawlme.llm.close_litellm_clients", close_clients)
    monkeypatch.setattr(logging.getLogger(), "level", logging.INFO)
    pipeline = Crawl()
    engine = create_engine(pipeline)
    input = CrawlInput(Goal(prompt="test"), Task(task_id="example"))

    async def cmd(args):
        await engine.run(input)
        return make_report(
            {
                **pipeline.summary(),
                "state": input.task.state,
                "reason": input.task.stopping_reason,
                "usage": TokenBudget(0).dump(),
            }
        )

    def write(text):
        assert order == ["pipeline closed", "clients closed"]

    monkeypatch.setattr(f"crawlme.ui.cli.{command}.cmd_{command}", cmd)
    monkeypatch.setattr("crawlme.logging.config.write_report", write)
    call = _dispatch(argparse.Namespace(command=command))
    if outcome in {"failed", "invalid"}:
        with pytest.raises(SystemExit) as exc:
            await call
        assert exc.value.code == 1
    elif outcome == "cancelled":
        with pytest.raises(asyncio.CancelledError):
            await call
    elif outcome == "exception":
        with pytest.raises(RuntimeError, match="unhandled"):
            await call
    else:
        await call
    assert order == ["pipeline closed", "clients closed"]
    output = capsys.readouterr().out
    assert output.count("crawl finished") == (1 if outcome in {"completed", "failed"} else 0)


@pytest.mark.parametrize("command", ["crawl", "replay", "dedup"])
def test_shared_report_sections(command):
    from crawlme.llm import TokenBudget
    from crawlme.ui.cli.report import make_report

    budget = TokenBudget(0)
    budget.record(12, 4, cached_tokens=8, reasoning_tokens=2, stage="dedup")
    statistics = {
        "command": command,
        "state": "COMPLETED",
        "usage": budget.dump(),
        "dedup": {"status": "complete", "sources": 2, "items": 3, "groups": 1},
    }
    if command == "crawl":
        statistics.update(pages_fetched=2, fetch_errors=0, analyses={"RELEVANT": 2})
    elif command == "replay":
        statistics.update(pages_total=5, analyzed=1, retried_ok=1, published=2, skipped=2, empty=1)
    report = make_report(statistics)
    assert report.code == 0
    assert "tokens:     16 (12 in / 4 out), 1 calls" in report.text
    assert "3 items from 2 pages -> 1 results" in report.text
    assert "8 (67% of input)" in report.text
    assert "2 (50% of output)" in report.text
    assert "by stage:" in report.text
    if command == "replay":
        assert "2 written (1 first-try, 1 retried)" in report.text
        assert "2 identical, 1 empty text" in report.text
    if command != "crawl":
        assert "fetched" not in report.text
        assert "fetch failures" not in report.text
    assert "tokens_used" not in statistics  # Formatting does not mutate its input.


@pytest.fixture(autouse=True)
def no_cli_monitor(monkeypatch):
    monkeypatch.setattr("crawlme.ui.cli.run.create_monitor", lambda pipeline: None)


@pytest.mark.parametrize(
    "seeds, conflict",
    [(None, False), ("https://www.reddit.com/r/toronto/", False), ("https://example.com/", True)],
)
def test_platform_expansion_flags(tmp_path, seeds, conflict, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("LLM_API_KEY", "")
    monkeypatch.setenv("LLM_BASE_URL", "")
    captured: dict = {}
    argv = ["crawl", "run", "test", "--platform", "reddit"]
    if seeds:
        argv += ["--seeds", seeds]
    with (
        patch("sys.argv", argv),
        patch("crawlme.ui.cli.run.create_crawl", side_effect=_capturing_factory(captured)),
        patch("crawlme.ui.cli.run.logger.warning") as warning,
    ):
        main()
    assert captured["cfg"].expand_seeds is True
    assert captured["cfg"].search_platforms == ["reddit"]
    assert warning.called is conflict


@pytest.mark.parametrize("repeated", [False, True])
def test_multiple_session_files(tmp_path, repeated, _installed):
    from pathlib import Path

    from crawlme.config import Settings
    from crawlme.scheduler.pipelines.factory import _build_fetcher, _build_seed_expander

    paths = [str(tmp_path / "first.json"), str(tmp_path / "second.json")]
    for path in paths:
        Path(path).write_text('{"cookies": [{"name": "session", "value": "test"}]}')
    flags = ["--session", paths[0], "--session", paths[1]] if repeated else ["--session", *paths]
    captured = {}
    with (
        patch("sys.argv", ["crawl", "run", "test", *flags]),
        patch("crawlme.ui.cli.run.create_crawl", side_effect=_capturing_factory(captured)),
    ):
        main()
    cfg = captured["cfg"]
    assert cfg.browser_storage_state == paths
    restored = Settings.model_validate(cfg.model_dump())
    from crawlme.browser import BrowserSession

    state = BrowserSession.load(restored.browser_storage_state).storage_state
    assert _build_fetcher(restored, storage_state=state)._browser._storage_state is state
    search = _build_seed_expander(restored, storage_state=state)._search
    assert search._missing_session is None
    assert search._fetcher_factory()._storage_state is state


def test_run_preset(tmp_path, monkeypatch):
    from crawlme.config import Settings, preset

    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("LLM_MODEL", "current")
    monkeypatch.setenv("LLM_ANALYZE_REASONING_EFFORT", "low")
    monkeypatch.setenv("FETCH_CONCURRENCY", "3")
    config = Settings(
        prompt="news",
        log_level="WARNING",
        seeds=["https://example.com/a,b"],
        max_pages=13,
        since="7 days",
        ignore_robots=True,
        fetch_concurrency=9,
        llm_model="previous",
        llm_analyze_reasoning_effort="high",
        browser_storage_state=[],
    )
    path = preset.save("weekly", config)
    before = path.read_bytes()
    captured = {}
    with (
        patch("sys.argv", ["crawl", "run", "--preset", "weekly"]),
        patch("crawlme.ui.cli.run.create_crawl", side_effect=_capturing_factory(captured)),
    ):
        main()
    cfg = captured["cfg"]
    assert cfg.prompt == "news"
    assert cfg.log_level == "WARNING"
    assert cfg.llm_model == "current"
    assert cfg.fetch_concurrency == 3
    assert cfg.llm_analyze_reasoning_effort == "low"
    assert cfg.seeds == config.seeds
    assert captured["goal"].since is not None
    assert captured["goal"].max_pages == 13

    argv = [
        "crawl",
        "run",
        "updates",
        "--preset",
        "weekly",
        "--page-budget",
        "0",
        "--log-level",
        "INFO",
        "--no-ignore-robots",
        "--dedup",
        "off",
    ]
    with patch("sys.argv", argv), patch("crawlme.ui.cli.run.create_crawl", side_effect=_capturing_factory(captured)):
        main()
    cfg = captured["cfg"]
    assert cfg.prompt == "updates"
    assert cfg.log_level == "INFO"
    assert not cfg.ignore_robots
    assert not cfg.dedup_enabled
    assert cfg.max_pages == 0
    assert path.read_bytes() == before


@pytest.mark.parametrize("flags", [[], ["--preset", "unknown"]])
def test_run_missing_input(tmp_path, monkeypatch, flags):
    monkeypatch.chdir(tmp_path)
    with patch("sys.argv", ["crawl", "run", *flags]), pytest.raises(SystemExit) as exc:
        main()
    assert exc.value.code != 0
    assert not (tmp_path / "results").exists()


def test_save_run_preset(tmp_path, monkeypatch):
    from crawlme.config import preset

    monkeypatch.chdir(tmp_path)
    path = tmp_path / "seeds.json"
    path.write_text('{"seeds":["https://example.org/a,b"], "allowed_domains":["example.org"]}')
    argv = ["crawl", "run", "news", "--seeds", str(path), "--save-preset", "weekly", "--draining"]
    with patch("sys.argv", argv), patch("crawlme.ui.cli.run.create_crawl", side_effect=_capturing_factory({})):
        main()
    path.unlink()
    saved = preset.load("weekly")
    assert saved["seeds"] == ["https://example.org/a,b"]
    assert saved["allowed_domains"] == ["example.org"]
    assert saved["max_pages"] == 0

    argv = ["crawl", "run", "--preset", "weekly", "--page-budget", "8", "--save-preset", "copy"]
    with patch("sys.argv", argv), patch("crawlme.ui.cli.run.create_crawl", side_effect=_capturing_factory({})):
        main()
    assert preset.load("copy")["max_pages"] == 8
    assert preset.load("weekly") == saved
    with patch("sys.argv", argv), patch("crawlme.ui.cli.run.create_crawl") as create, pytest.raises(SystemExit):
        main()
    create.assert_not_called()


def test_update_preset(tmp_path, monkeypatch):
    from crawlme.config import Settings, preset

    monkeypatch.chdir(tmp_path)
    preset.save("daily", Settings(prompt="news", seeds=["https://example.org"], max_pages=5))
    argv = ["crawl", "run", "--preset", "daily", "--page-budget", "8"]
    for flags, expected in [([], 5), (["--update-preset"], 8)]:
        with (
            patch("sys.argv", argv + flags),
            patch("crawlme.ui.cli.run.create_crawl", side_effect=_capturing_factory({})),
        ):
            main()
        assert preset.load("daily")["max_pages"] == expected


@pytest.mark.parametrize("flags", [[], ["--preset", "daily", "--save-preset", "new"]])
def test_invalid_update(flags):
    with patch("sys.argv", ["crawl", "run", "news", "--update-preset", *flags]), pytest.raises(SystemExit) as exc:
        main()
    assert exc.value.code == 2


@pytest.mark.parametrize("use_seeds", [False, True])
def test_default_sessions(tmp_path, monkeypatch, _installed, use_seeds):
    from crawlme.platforms import session_path

    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("BROWSER_STORAGE_STATE", "[]")
    monkeypatch.setenv("LLM_API_KEY", "test")
    (tmp_path / ".crawlme").mkdir()
    for name in ("instagram", "reddit"):
        (tmp_path / session_path(name)).write_text(
            json.dumps({"cookies": [{"domain": f".{name}.com", "name": "id", "value": name}]})
        )
    flags = ["--platform", "instagram,reddit"]
    if use_seeds:
        flags = ["--seeds", "https://instagram.com/a/,https://reddit.com/r/coffee/"]
    captured = {}
    with (
        patch("sys.argv", ["crawl", "run", "news", *flags]),
        patch("crawlme.ui.cli.run.create_crawl", side_effect=_capturing_factory(captured)),
    ):
        main()
    expected = {"instagram"} if use_seeds else {"instagram", "reddit"}
    assert set(captured["cfg"].browser_storage_state) == {session_path(name) for name in expected}
    assert captured["goal"].domain_budget == 0
    cookies = captured["overrides"]["session"].storage_state["cookies"]
    assert {cookie["value"] for cookie in cookies} == expected


def test_skip_unrelated_sessions(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("BROWSER_STORAGE_STATE", "[]")
    folder = tmp_path / ".crawlme"
    folder.mkdir()
    (folder / "ig-session.json").write_text("invalid")
    captured = {}
    with (
        patch("sys.argv", ["crawl", "run", "news", "--seeds", "https://example.org/"]),
        patch("crawlme.ui.cli.run.create_crawl", side_effect=_capturing_factory(captured)),
    ):
        main()
    assert not captured["cfg"].browser_storage_state


@pytest.mark.parametrize("explicit", [True, False])
def test_session_precedence(tmp_path, monkeypatch, _installed, explicit):
    monkeypatch.chdir(tmp_path)
    folder = tmp_path / ".crawlme"
    folder.mkdir()
    (folder / "ig-session.json").write_text("invalid")
    custom = _session(tmp_path)
    monkeypatch.setenv("BROWSER_STORAGE_STATE", "[]" if explicit else custom)
    argv = ["crawl", "run", "news", "--seeds", "https://instagram.com/a/"]
    if explicit:
        argv.extend(["--session", custom])
    captured = {}
    with patch("sys.argv", argv), patch("crawlme.ui.cli.run.create_crawl", side_effect=_capturing_factory(captured)):
        main()
    assert captured["cfg"].browser_storage_state == [custom]


@pytest.mark.parametrize(
    "flags", [["--platform", "reddit", "--no-expand-seeds"], ["--no-expand-seeds", "--platform", "reddit"]]
)
def test_platform_conflict(flags, capsys):
    with patch("sys.argv", ["crawl", "run", "news", *flags]), pytest.raises(SystemExit):
        main()
    assert "--platform and --no-expand-seeds" in capsys.readouterr().err


def test_preserve_other_login(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("BROWSER_STORAGE_STATE", "[]")
    folder = tmp_path / ".crawlme"
    folder.mkdir()
    (folder / "ig-session.json").write_text('{"cookies":[{"name":"id","value":"x","domain":".reddit.com"}]}')
    with patch("sys.argv", ["crawl", "run", "news", "--seeds", "https://instagram.com/a/"]), pytest.raises(SystemExit):
        main()
    err = capsys.readouterr().err
    assert "crawl session .crawlme/ig-session.json --feed instagram" in err
    assert "--force" in err and "replace the entire file" in err


def test_clear_preset(tmp_path, monkeypatch):
    from crawlme.config import Settings, preset

    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("BROWSER_STORAGE_STATE", "from-env.json")
    preset.save(
        "weekly",
        Settings(
            prompt="news",
            seeds=["https://example.org"],
            since="7 days",
            allowed_domains=["example.org"],
            search_platforms=["reddit"],
            browser_storage_state=["old.json"],
        ),
    )
    captured = {}
    flags = [
        "--seeds",
        "https://example.com",
        "--since",
        "",
        "--session",
        "",
        "--allowed-domains",
        "",
        "--platform",
        "",
    ]
    with (
        patch("sys.argv", ["crawl", "run", "--preset", "weekly", *flags]),
        patch("crawlme.ui.cli.run.create_crawl", side_effect=_capturing_factory(captured)),
    ):
        main()
    cfg = captured["cfg"]
    assert cfg.seeds == ["https://example.com"]
    assert cfg.allowed_domains is None and cfg.since is None
    assert not cfg.browser_storage_state and not cfg.search_platforms
    assert not cfg.expand_seeds
    assert preset.load("weekly")["allowed_domains"] == ["example.org"]
