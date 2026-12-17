"""Session files are validated and merged before browser startup."""

import json
from pathlib import Path

import pytest

from crawlme.browser import BrowserSession
from crawlme.errors import Error
from crawlme.platforms import SessionRequirement


def test_state_loads(tmp_path: Path) -> None:
    p = tmp_path / "session.json"
    p.write_text(json.dumps({"cookies": [{"name": "sessionid", "value": "x"}], "origins": []}))
    assert BrowserSession.load([str(p)]).storage_state["cookies"][0]["name"] == "sessionid"


@pytest.mark.parametrize(
    ("content", "match"),
    [
        (None, "not found"),
        ("not json at all", "readable JSON"),
        (json.dumps({"cookies": [], "origins": []}), "no cookies"),
    ],
)
def test_state_bad_path(tmp_path: Path, content, match) -> None:
    """Silently falling back to anonymous would crawl a login wall.

    On a login-walled platform that means a few hundred fetches of the
    same sign-in page and a conclusion that the site is empty.
    """
    p = tmp_path / "session.json"
    if content is not None:
        p.write_text(content)
    with pytest.raises(Error, match=match):
        BrowserSession.load([str(p)])


def test_sessions_merge_in_order_without_changing_files(tmp_path):
    cookie = {"name": "session", "value": "old", "domain": ".reddit.com", "path": "/"}
    first = {
        "cookies": [cookie, {**cookie, "partitionKey": "https://example.com"}],
        "origins": [
            {
                "origin": "https://www.reddit.com",
                "localStorage": [{"name": "token", "value": "old"}, {"name": "keep", "value": "yes"}],
            }
        ],
    }
    second = {
        "cookies": [{**cookie, "value": "new"}, {**cookie, "domain": ".instagram.com"}, {**cookie, "path": "/other"}],
        "origins": [
            {"origin": "https://www.reddit.com", "localStorage": [{"name": "token", "value": "new"}]},
            {"origin": "https://www.instagram.com", "localStorage": [{"name": "token", "value": "ig"}]},
        ],
    }
    paths = [tmp_path / "first.json", tmp_path / "second.json"]
    contents = [json.dumps(first), json.dumps(second)]
    for path, content in zip(paths, contents):
        path.write_text(content)
    result = BrowserSession.load([str(path) for path in paths]).storage_state
    assert len(result["cookies"]) == 4
    assert result["cookies"][0]["value"] == "new"
    assert result["cookies"][1]["partitionKey"] == "https://example.com"
    assert result["cookies"][1]["value"] == "old"
    assert result["origins"][0]["localStorage"] == [{"name": "token", "value": "new"}, {"name": "keep", "value": "yes"}]
    assert result["origins"][1] == second["origins"][1]
    assert [path.read_text() for path in paths] == contents


@pytest.mark.parametrize(
    "bad", ["not json", '{"cookies": [null]}', '{"origins": [{"origin": "https://example.com", "localStorage": null}]}']
)
def test_multiple_sessions_reject_invalid_file(tmp_path, bad):
    good = tmp_path / "good.json"
    good.write_text('{"cookies": [{"name": "s", "value": "ok"}]}')
    invalid = tmp_path / "invalid.json"
    invalid.write_text(bad)
    with pytest.raises(Error, match=r"invalid\.json"):
        BrowserSession.load([str(good), str(invalid)])


def test_multiple_sessions_reject_missing_file(tmp_path):
    good = tmp_path / "good.json"
    good.write_text('{"cookies": [{"name": "s", "value": "ok"}]}')
    with pytest.raises(Error, match=r"missing\.json"):
        BrowserSession.load([str(good), str(tmp_path / "missing.json")])


def test_session_platforms_use_stored_domains_across_files(tmp_path):
    domains = {"reddit": ("reddit.com",), "instagram": ("instagram.com",)}
    first = tmp_path / "custom.json"
    second = tmp_path / "other.json"
    cookie = {"name": "id", "value": "x", "domain": ".REDDIT.com"}
    origin = {"origin": "https://www.instagram.com", "localStorage": [{"name": "token", "value": "x"}]}
    first.write_text(json.dumps({"cookies": [cookie]}))
    second.write_text(json.dumps({"origins": [origin]}))
    assert BrowserSession.load([]).detect_platforms(domains) == set()
    assert BrowserSession.load([str(first)]).detect_platforms(domains) == {"reddit"}
    assert BrowserSession.load([str(second)]).detect_platforms(domains) == {"instagram"}
    assert BrowserSession.load([str(first), str(second)]).detect_platforms(domains) == set(domains)
    first.write_text(json.dumps({"cookies": [cookie], "origins": [origin]}))
    assert BrowserSession.load([str(first)]).detect_platforms(domains) == set(domains)


def test_session_platforms_match_domain_boundaries_and_ignore_empty_origins():
    domains = {"example": ("example.com", "example.net")}
    state = {
        "cookies": [{"domain": ".notexample.com"}, {"domain": "example.net.other.org"}],
        "origins": [{"origin": "https://example.com", "localStorage": []}],
    }
    assert BrowserSession(state).detect_platforms(domains) == set()
    state["cookies"].append({"domain": "login.example.net"})
    assert BrowserSession(state).detect_platforms(domains) == {"example"}


def test_prepare_reports_only_uncovered_platforms(tmp_path):
    path = tmp_path / "custom.json"
    path.write_text(json.dumps({"cookies": [{"name": "s", "value": "x", "domain": ".example.org"}]}))
    paths = [str(path)]
    fetch = SessionRequirement("fetch", ("example.org",))
    search = SessionRequirement("search", ("example.net",))
    session, missing = BrowserSession.prepare(paths, {"first": fetch, "second": search})
    assert missing == {"second": search}
    assert session.storage_state["cookies"][0]["value"] == "x"
    _, missing = BrowserSession.prepare(paths, {"first": fetch})
    assert missing == {}


def test_expired_cookies_do_not_mask_usable_session_data(monkeypatch):
    monkeypatch.setattr("crawlme.browser.session.time.time", lambda: 100)
    cookies = [{"domain": ".example.org", "expires": 99}]
    domains = {"example": ("example.org",)}
    session = BrowserSession({"cookies": cookies})
    assert session.detect_platforms(domains) == set()
    for expires in (-1, 101):
        cookies.append({"domain": ".example.org", "expires": expires})
        assert session.detect_platforms(domains) == {"example"}
        cookies.pop()


def test_session_files_keep_original_domains_after_merge(tmp_path):
    first, second = tmp_path / "first.json", tmp_path / "second.json"
    cookie = {"domain": ".Example.org", "name": "id", "value": "first"}
    origin = {"origin": "https://login.example.net", "localStorage": [{"name": "id", "value": "x"}]}
    first.write_text(json.dumps({"cookies": [cookie], "origins": [origin]}))
    second.write_text(json.dumps({"cookies": [{**cookie, "value": "second"}]}))
    session = BrowserSession.load([str(first), str(second)])
    assert session.files_for_domain("example.org") == ([str(first), str(second)], True)
    assert session.files_for_domain("example.net") == ([str(first)], True)
    assert session.files_for_domain("other.org") == ([], False)
    assert session.storage_state["cookies"][0]["value"] == "second"
