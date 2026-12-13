import sys
from pathlib import Path

if sys.version_info >= (3, 11):
    import tomllib
else:
    from pip._vendor import tomli as tomllib

from crawlme.platforms import ADAPTERS, FEEDS, SOURCES


def test_platform_metadata_matches_install_and_session_support():
    project = Path(__file__).resolve().parents[1] / "pyproject.toml"
    extras = tomllib.loads(project.read_text())["project"]["optional-dependencies"]
    assert {adapter.PLATFORM for adapter in ADAPTERS} <= SOURCES.keys()
    for platform, source in SOURCES.items():
        assert set(source["extras"]) <= extras.keys()
        if session := source.get("session"):
            assert platform in FEEDS
            assert set(session["required_for"]) <= {"fetch", "search"}
            assert session["filename"]
