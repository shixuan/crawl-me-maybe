"""Check command imports in a fresh interpreter, independent of pytest collection."""

import json
import subprocess
import sys

import pytest

_PROBE = """
from crawlme.ui.cli import main

try:
    main()
except SystemExit as exc:
    if exc.code:
        raise

"""


def _modules(probe, *args):
    script = probe + "\nimport json, sys\nprint(json.dumps(sorted(sys.modules)))"
    result = subprocess.run(  # noqa: S603
        [sys.executable, "-c", script, *args], capture_output=True, text=True, check=True, timeout=15
    )
    return set(json.loads(result.stdout.splitlines()[-1]))


@pytest.mark.parametrize("args", [("--help",), ("list",), ("preset", "list")])
def test_light_commands(tmp_path, args):
    if args == ("list",):
        args = (*args, "--result-dir", str(tmp_path))
    modules = _modules(_PROBE, *args)
    assert not modules.intersection(
        {
            "crawlme.browser",
            "crawlme.digest.fetcher.browser",
            "crawlme.digest.fetcher.http",
            "crawlme.digest.extractor",
            "crawlme.llm",
            "crawlme.platforms.instagram",
            "crawlme.scheduler",
            "trafilatura",
        }
    )


def test_dedup_imports():
    modules = _modules("""
from crawlme.ui.cli.dedup import cmd_dedup
from crawlme.config import Settings
from crawlme.llm import TokenBudget
from crawlme.scheduler.pipelines.factory import create_dedup

create_dedup(Settings(_env_file=None), storage=None, budget=TokenBudget(0), enabled=False)
""")
    assert not modules.intersection(
        {
            "crawlme.browser",
            "crawlme.digest.extractor",
            "crawlme.scheduler.pipelines.crawl",
            "crawlme.scheduler.pipelines.replay",
            "crawlme.scheduler.workers",
            "trafilatura",
        }
    )
