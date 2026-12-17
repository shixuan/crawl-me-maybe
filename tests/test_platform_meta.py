import sys
from pathlib import Path

if sys.version_info >= (3, 11):
    import tomllib
else:
    from pip._vendor import tomli as tomllib

from crawlme.platforms import ADAPTERS, FEEDS, SOURCES, SessionRequirement, resolve_sessions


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


def test_resolve_sessions_by_operation():
    reddit = "https://reddit.com/r/coffee/"
    instagram = "https://instagram.com/cafe/"
    assert resolve_sessions([reddit], []) == {}
    assert resolve_sessions([], ["instagram"]) == {"instagram": SessionRequirement("search", ("instagram.com",))}
    assert resolve_sessions([reddit, instagram], ["instagram", "reddit"]) == {
        "instagram": SessionRequirement("fetch", ("instagram.com",)),
        "reddit": SessionRequirement("search", ("reddit.com",)),
    }
