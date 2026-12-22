"""First-run dashboard behavior without installing packages on the test host."""

import json
from contextlib import contextmanager
from http.server import ThreadingHTTPServer
from importlib import metadata
from threading import Thread
from unittest.mock import Mock, call, patch

import httpx
import pytest

from crawlme.ui import install
from crawlme.ui.dashboard import bootstrap
from crawlme.ui.dashboard.jobs import BusyError
from crawlme.ui.dashboard.serve import Handler, SetupHandler


@contextmanager
def _client(handler):
    with ThreadingHTTPServer(("127.0.0.1", 0), handler) as server:
        thread = Thread(target=server.serve_forever, kwargs={"poll_interval": 0.01})
        thread.start()
        try:
            with httpx.Client(base_url=f"http://127.0.0.1:{server.server_port}", trust_env=False) as client:
                yield client
        finally:
            server.shutdown()
            thread.join()


@pytest.fixture
def setup_client():
    class Setup(SetupHandler):
        installer = bootstrap.Installer(Mock())

    with _client(Setup) as client:
        yield client


def test_setup_access(setup_client):
    client = setup_client
    path = "/api/setup"
    assert "install crawl me maybe?" in client.get("/").text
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


@pytest.fixture
def setup_request():
    handler = object.__new__(SetupHandler)
    handler.headers = {"Content-Length": "5"}
    handler.path = "/api/setup"
    handler.connection = Mock()
    handler.connection.gettimeout.return_value = None
    handler.rfile = Mock()
    handler._authorized = Mock(return_value=True)
    handler._json = Mock()
    return handler


def test_setup_body(setup_request):
    handler = setup_request
    handler.rfile.read1.side_effect = [b"ex", b"tra"]
    handler.do_POST()
    assert handler.rfile.read1.call_args_list == [call(5), call(3)]
    handler.connection.settimeout.assert_called_with(None)
    handler._json.assert_called_once_with({"error": "no request body expected"}, 400)


@pytest.mark.parametrize(
    "headers", [{"Content-Length": "32769"}, {"Content-Length": "-1"}, {"Transfer-Encoding": "chunked"}]
)
def test_setup_body_limit(setup_request, headers):
    setup_request.headers.update(headers)
    setup_request.do_POST()
    setup_request.rfile.read1.assert_not_called()


def test_setup_deadline(setup_request):
    setup_request.rfile.read1.return_value = b"x"
    with patch("crawlme.ui.dashboard.serve.monotonic", side_effect=[0, 0.25, 1.1]):
        setup_request.do_POST()
    setup_request.rfile.read1.assert_called_once_with(5)
    setup_request.connection.settimeout.assert_any_call(0.75)


def test_setup_timeout(setup_request):
    setup_request.rfile.read1.side_effect = TimeoutError
    setup_request.do_POST()
    setup_request.connection.settimeout.assert_called_with(None)
    setup_request._json.assert_called_once_with({"error": "no request body expected"}, 400)


@pytest.mark.parametrize("target", ["crawlme.cli:main", "crawlme.ui.cli:main", None])
def test_cli_entry(tmp_path, monkeypatch, target):
    monkeypatch.setattr(install, "ROOT", tmp_path)
    (tmp_path / "pyproject.toml").write_text(
        '[project]\nname = "demo"\nversion = "1"\ndependencies = []\n[project.scripts]\ncrawl = "crawlme.ui.cli:main"\n'
    )
    origin = {"url": tmp_path.as_uri(), "dir_info": {"editable": True}}
    dist = Mock(version="1")
    dist.read_text.return_value = json.dumps(origin)
    dist.entry_points = [metadata.EntryPoint("crawl", target, "console_scripts")] if target else []
    with patch.object(metadata, "distribution", return_value=dist), patch.object(install.subprocess, "run") as run:
        run.return_value.returncode = 0
        current = target == "crawlme.ui.cli:main"
        assert bootstrap.installed() is current
        run.assert_not_called()
        assert install.dependencies_ready([]) is current
        assert run.called is current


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


@pytest.mark.parametrize("ready", [True, False])
def test_external_python(tmp_path, monkeypatch, ready):
    monkeypatch.setattr(bootstrap, "ROOT", tmp_path)
    results = tmp_path / "custom"
    with (
        patch.object(bootstrap, "installed", return_value=True) as installed,
        patch.object(bootstrap, "project_ready", return_value=ready),
        patch.object(bootstrap, "launch_project", side_effect=SystemExit) as launch,
    ):
        if ready:
            with pytest.raises(SystemExit):
                bootstrap.use_project(8888, results)
            launch.assert_called_once_with(8888, results)
        else:
            assert not bootstrap.use_project(8888, results)
            launch.assert_not_called()
        installed.assert_not_called()


@pytest.mark.parametrize("ready", [True, False])
def test_project_python(tmp_path, monkeypatch, ready):
    monkeypatch.setattr(bootstrap, "ROOT", tmp_path)
    monkeypatch.setattr(bootstrap.sys, "prefix", str(tmp_path / ".venv"))
    with (
        patch.object(bootstrap, "installed", return_value=ready),
        patch.object(bootstrap, "project_ready") as probe,
    ):
        assert bootstrap.use_project(8765, tmp_path) is ready
        probe.assert_not_called()


def test_invalid_env(tmp_path, monkeypatch):
    from crawlme.ui.dashboard import crawls

    monkeypatch.setattr(crawls, "ROOT", tmp_path)
    monkeypatch.delenv("LLM_CONCURRENCY", raising=False)
    env = tmp_path / ".env"
    env.write_text("LLM_CONCURRENCY=private-value\n", encoding="utf-8")
    with _client(Handler) as client:
        response = client.get("/api/crawl-options")
        assert response.status_code == 400
        assert "LLM_CONCURRENCY" in response.json()["error"]
        assert "private-value" not in response.text
        env.write_text("LLM_CONCURRENCY=2\n", encoding="utf-8")
        assert client.get("/api/crawl-options").status_code == 200


def test_job_errors():
    with _client(Handler) as client:
        headers = {"Origin": str(client.base_url).rstrip("/"), "X-Setup-Token": Handler.token}
        path = "/api/jobs/stop"
        assert client.post(path, json={}).status_code == 403
        response = client.post(path, json={}, headers=headers)
        assert response.status_code == 400
        assert "job ID" in response.json()["error"]
        with patch.object(Handler.jobs, "stop", side_effect=BusyError("Already stopped")):
            response = client.post(path, json={"id": 1}, headers=headers)
            assert response.status_code == 409
            assert response.json()["error"] == "Already stopped"


def test_api_failure():
    with _client(Handler) as client:
        with patch.object(Handler.jobs, "status", side_effect=RuntimeError("private-value")):
            response = client.get("/api/jobs")
            assert response.status_code == 500
            assert response.json()["error"]
            assert "private-value" not in response.text
        assert client.get("/api/jobs").status_code == 200
        assert client.get("/api/run/missing").status_code == 404
