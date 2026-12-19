"""First-run dashboard behavior without installing packages on the test host."""

from http.server import ThreadingHTTPServer
from threading import Thread
from unittest.mock import Mock, patch

import httpx
import pytest

from dashboard import bootstrap
from dashboard.serve import SetupHandler


@pytest.fixture
def setup_client():
    class Handler(SetupHandler):
        installer = bootstrap.Installer(Mock())

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        thread = Thread(target=server.serve_forever, kwargs={"poll_interval": 0.01})
        thread.start()
        try:
            with httpx.Client(base_url=f"http://127.0.0.1:{server.server_port}", trust_env=False) as client:
                yield client
        finally:
            server.shutdown()
            thread.join()


def test_setup_access(setup_client):
    client = setup_client
    path = "/api/setup"
    assert "Install crawl me maybe?" in client.get("/").text
    assert client.get("/api/runs").status_code == 404
    assert client.get(path, headers={"Host": "example.org"}).status_code == 403
    token = client.get(path).json()["token"]
    origin = str(client.base_url).rstrip("/")
    headers = {"Origin": origin, "X-Setup-Token": token}
    with patch.object(bootstrap.Installer, "start", return_value=True) as start:
        assert client.post(path, headers={"Origin": origin}).status_code == 403
        assert client.post(path, headers={**headers, "Origin": "https://example.org"}).status_code == 403
        assert client.post(path, headers=headers, content="extra").status_code == 400
        start.assert_not_called()
        assert client.post(path, headers=headers).status_code == 202
        start.assert_called_once()


def test_install_retry():
    ready = Mock()
    installer = bootstrap.Installer(ready)
    with (
        patch.object(bootstrap, "Thread") as thread,
        patch.object(bootstrap.subprocess, "Popen") as popen,
        patch.object(bootstrap, "project_ready", return_value=True),
    ):
        process = popen.return_value.__enter__.return_value
        process.stdout = ["https://user:secret@example.org/index"]
        process.wait.side_effect = [1, 0]
        assert installer.start()
        assert not installer.start()
        thread.assert_called_once()
        thread.call_args.kwargs["target"](*thread.call_args.kwargs["args"])
        ready.assert_not_called()
        assert installer.status()["state"] == "failed"
        assert "secret" not in str(installer.status()["lines"])
        assert installer.start()
        thread.call_args.kwargs["target"](*thread.call_args.kwargs["args"])
        assert installer.status()["state"] == "starting"
        ready.assert_called_once()
