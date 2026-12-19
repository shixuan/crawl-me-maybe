"""Manual login controls without a browser or real session files."""

import asyncio
from unittest.mock import AsyncMock, Mock, patch

import pytest

from crawlme.browser import login
from dashboard.sessions import Sessions
from scripts.wizard import session


@pytest.fixture
def manager(monkeypatch, tmp_path):
    monkeypatch.setattr(session, "ROOT", tmp_path)
    monkeypatch.setattr("dashboard.sessions.ROOT", tmp_path)
    return Sessions()


@pytest.mark.parametrize("option", [{"port": 0}, {"port": True}, {"port": "9222"}, {"path": "other.json"}])
def test_login_input(manager, option):
    with pytest.raises(ValueError):
        manager.handle({"action": "start", "source": "instagram", **option})


def test_login_replace(manager, tmp_path):
    path = tmp_path / manager.status()["platforms"]["instagram"]["path"]
    path.parent.mkdir()
    path.write_text("private")
    with pytest.raises(ValueError, match="replacement"):
        manager.handle({"action": "start", "source": "instagram"})
    assert "private" not in str(manager.status())


def test_cancel_login(manager):
    start = {"action": "start", "source": "reddit", "port": 9222}
    with patch("dashboard.sessions.Thread") as thread:
        manager.handle(start)
        current = manager.status()
        assert current["port"] == 9222
        with pytest.raises(ValueError):
            manager.handle(start)
        with pytest.raises(ValueError):
            manager.handle({"action": "save", "id": "stale"})
        manager.handle({"action": "cancel", "id": current["id"]})
        job = thread.call_args.kwargs
        with patch.object(login, "capture", AsyncMock(side_effect=asyncio.CancelledError)):
            job["target"](*job["args"])
    assert manager.status()["state"] == "cancelled"


@pytest.mark.asyncio
async def test_capture_conflict(tmp_path):
    out = tmp_path / "session.json"

    async def capture_state(*args, **kwargs):
        out.write_text("created while logging in")
        return {"cookies": [{"name": "example", "value": "value"}]}

    with patch.object(login, "_browser_state", capture_state), pytest.raises(FileExistsError):
        await login.capture("reddit", out, wait=Mock())
    assert out.read_text() == "created while logging in"
    assert list(tmp_path.iterdir()) == [out]


@pytest.mark.parametrize("options", [{"desktop": "chrome.exe"}, {"desktop": True, "port": 9222}])
def test_desktop_input(manager, options):
    with pytest.raises(ValueError):
        manager.handle({"action": "start", "source": "reddit", **options})
