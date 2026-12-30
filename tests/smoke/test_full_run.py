"""Exercise the real CLI and provider HTTP transport through persisted dashboard results."""

from __future__ import annotations

import json
import os
import re
import sqlite3
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

import httpx
import pytest

from crawlme.ui.dashboard.serve import Handler as DashboardHandler


@pytest.fixture(scope="module")
def completed_run(tmp_path_factory):
    root = tmp_path_factory.mktemp("full-run")
    requests, calls, failures = [], [], []
    pages = {
        "/": (
            "Workshop directory",
            "Browse the workshop announcements.",
            ["/a", "/b", "/expired", "/old", "/unrelated", "/notes.pdf"],
        ),
        "/extra": ("Another directory", "Browse more workshop announcements.", ["/a"]),
        "/a": ("Open workshop", "Free workshop. Registration ends December 31, 2099.", []),
        "/b": ("Workshop announcement", "Free workshop. Registration ends December 31, 2099.", []),
        "/expired": ("Expired workshop", "Past workshop. Registration ends January 1, 2001.", []),
        "/old": ("Old publication", "An old announcement of a free workshop.", []),
        "/unrelated": ("Store catalog", "Ordinary products for sale, with no workshops.", []),
    }

    class Provider(BaseHTTPRequestHandler):
        def do_GET(self):
            requests.append(self.path)
            if self.path not in pages:
                self.send_error(404)
                return
            title, body, links = pages[self.path]
            published = "2000-01-01" if self.path == "/old" else "2026-10-01"
            html = (
                f"<html><head><title>{title}</title>"
                f'<meta property="article:published_time" content="{published}"></head>'
                f"<body><article><h1>{title}</h1>"
                + f"<p>{body}</p>" * 10
                + "".join(f'<a href="{link}">{pages.get(link, ("Download notes",))[0]}</a>' for link in links)
                + "</article></body></html>"
            )
            self.send_body(html.encode(), "text/html")

        def do_POST(self):
            try:
                assert self.path == "/v1/chat/completions"
                data = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                prompt = data["messages"][-1]["content"]
                system = data["messages"][0]["content"]
                if "## Seeds already chosen" in prompt:
                    calls.append("seeds")
                    answer = {"seeds": [{"url": site + "/extra", "why": "More workshops"}]}
                elif "## Candidate links" in prompt:
                    calls.append("ranking")
                    answer = {
                        "rankings": [{"id": name, "priority": 0.9} for name in re.findall(r"^(c\d+):", prompt, re.M)],
                        "candidates_to_drop": [],
                    }
                elif "## Page\n" in prompt:
                    path = urlsplit(prompt.split("## Page\n", 1)[1].splitlines()[0]).path
                    calls.append(path)
                    assert path in pages
                    if path in {"/a", "/b", "/expired"}:
                        title, body, _ = pages[path]
                        date = "2001-01-01" if path == "/expired" else "2099-12-31"
                        answer = {
                            "classification": "RELEVANT",
                            "relevance_score": 0.9,
                            "items": [
                                {
                                    "summary": title,
                                    "relevance_score": 0.9,
                                    "evidence": [body],
                                    "extracted": {"offer": {"value": body.split(".")[0], "evidence": body}},
                                    "time": {"status": "extracted", "ends_on": {"value": date, "evidence": [body]}},
                                }
                            ],
                        }
                    else:
                        answer = {
                            "classification": "IRRELEVANT",
                            "relevance_score": 0,
                            "summary": "No workshop is offered on this page.",
                            "items": [],
                        }
                elif prompt.startswith("{"):
                    calls.append("dedup")
                    rows = json.loads(prompt)["results"]
                    duplicates = [r["ref"] for r in rows if urlsplit(r["url"]).path in {"/a", "/b"}]
                    assert len(duplicates) == 2
                    answer = {
                        "groups": [{"members": duplicates, "overview": "Open workshop"}],
                        "singletons": [r["ref"] for r in rows if r["ref"] not in duplicates],
                    }
                else:
                    assert "goal_statement" in system
                    calls.append("goal")
                    answer = {
                        "goal_statement": "Find free workshops",
                        "keywords": ["workshop"],
                        "time_policy": "Registration deadline",
                        "extraction_spec": {"fields": {"offer": "The workshop offered"}},
                    }
                response = {
                    "id": "local",
                    "object": "chat.completion",
                    "created": 0,
                    "model": "gpt-4o-mini",
                    "choices": [
                        {
                            "index": 0,
                            "message": {"role": "assistant", "content": json.dumps(answer)},
                            "finish_reason": "stop",
                        }
                    ],
                    "usage": {"prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15},
                }
                self.send_body(json.dumps(response).encode(), "application/json")
            except Exception as exc:
                failures.append(repr(exc))
                self.send_error(500)

        def send_body(self, body, content_type):
            self.send_response(200)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Provider)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    site = f"http://127.0.0.1:{server.server_port}"
    env = {
        "PATH": os.environ["PATH"],
        "HOME": str(root),
        "PYTHONPATH": str(Path(__file__).resolve().parents[2] / "src"),
        "LLM_API_KEY": "local-test",
        "LLM_BASE_URL": site + "/v1",
        "LLM_MODEL": "openai/gpt-4o-mini",
        "LLM_DEDUP_REASONING_EFFORT": "",
        "LITELLM_LOCAL_MODEL_COST_MAP": "True",
        "FETCH_CONCURRENCY": "2",
        "LLM_CONCURRENCY": "2",
        "NO_PROXY": "127.0.0.1",
        "EXPAND_SEEDS_COUNT": "1",
    }
    try:
        proc = subprocess.run(  # noqa: S603
            [
                sys.executable,
                "-c",
                "from crawlme.ui.cli import main; main()",
                "run",
                "Find free workshops",
                "--seeds",
                site + "/",
                "--expand-seeds",
                "--since",
                "2026-01-01",
                "--draining",
                "--ignore-robots",
                "--max-duration",
                "30",
                "--max-tokens",
                "5000",
                "--result-dir",
                str(root / "results"),
            ],
            cwd=root,
            env=env,
            capture_output=True,
            text=True,
            timeout=45,
        )
        assert not failures, failures
        assert proc.returncode == 0, proc.stdout + proc.stderr
        assert "(state=COMPLETED)" in proc.stdout, proc.stdout
        assert "dedup" in proc.stdout
        assert {"goal", "seeds", "ranking", "dedup", "/a", "/b", "/expired", "/unrelated", "/extra"} <= set(calls), (
            calls
        )
        assert calls.count("dedup") == 1
        assert "/old" in requests and "/old" not in calls
        assert "/notes.pdf" not in requests
        assert requests.count("/extra") >= 1
        dbs = list((root / "results").glob("*/db/crawl.db"))
        assert len(dbs) == 1
        with sqlite3.connect(dbs[0]) as db:
            task, state = db.execute("SELECT task_id, state FROM tasks").fetchone()
            assert f"crawl finished: {task} (FRONTIER_DRAINED)" in proc.stdout, proc.stdout
            assert f"  task:       {task}" in proc.stdout, proc.stdout
            assert state == "COMPLETED"
            assert db.execute("SELECT count(*) FROM dedup_snapshots").fetchone()[0] == 1
            assert db.execute("SELECT count(*) FROM page_analyses WHERE classification='IRRELEVANT'").fetchone()[0] >= 1
        inspect_env = {**env, "RESULT_DIR": str(root / "results")}
        exported = subprocess.run(  # noqa: S603
            [sys.executable, "-c", "from crawlme.ui.cli import main; main()", "inspect", task, "--export", "json"],
            cwd=root,
            env=inspect_env,
            capture_output=True,
            text=True,
            timeout=15,
        )
        assert exported.returncode == 0, exported.stderr
        assert any(r["classification"] == "IRRELEVANT" for r in json.loads(exported.stdout))
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)

    class Dashboard(DashboardHandler):
        results_dir = root / "results"

    dashboard = ThreadingHTTPServer(("127.0.0.1", 0), Dashboard)
    thread = threading.Thread(target=dashboard.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{dashboard.server_port}", dbs[0].parent.parent.name
    finally:
        dashboard.shutdown()
        dashboard.server_close()
        thread.join(timeout=5)


def test_full_run(completed_run):
    url, run = completed_run
    with httpx.Client(trust_env=False) as client:
        response = client.get(f"{url}/api/run/{run}")
        response.raise_for_status()
        data = response.json()
    (entry,) = data["token_usage"]
    assert entry["command"] == "crawl"
    usage = entry["usage"]
    assert usage["by_stage"]["dedup"]["calls"] == 1
    assert usage["used"] == sum(s["input_tokens"] + s["output_tokens"] for s in usage["by_stage"].values())
    rows = {urlsplit(row["url"]).path: row for row in data["rows"]}
    assert rows["/a"]["extracted"]["offer"]["value"] == "Free workshop"
    assert rows["/unrelated"]["classification"] == "IRRELEVANT"
    assert rows["/unrelated"]["summary"]
    assert rows["/expired"]["when"] == "over"
    assert rows["/a"]["when"] == rows["/b"]["when"] == "open"
    assert "/old" not in rows
    assert len(data["groups"]) == 2
    assert any(set(g["members"]) == {rows["/a"]["item_id"], rows["/b"]["item_id"]} for g in data["groups"])


def test_dashboard_assets(completed_run):
    url, _ = completed_run
    with httpx.Client(base_url=url, trust_env=False) as client:
        assert 'src="js/app.js"' in client.get("/").text
        assert client.get("/js/app.js").status_code == 200
        assert "version" in client.get("/api/version").json()
        assert client.get("/css/base.css").status_code == 200
        assert client.get("/serve.py").status_code == 404
        assert client.get("/reader.py").status_code == 404


@pytest.fixture
def dashboard_page(completed_run):
    pytest.importorskip("playwright")
    from playwright.sync_api import sync_playwright

    url, _ = completed_run
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True)
        try:
            page = browser.new_page()
            page.route(
                "**/*", lambda route: route.continue_() if route.request.url.startswith(url + "/") else route.abort()
            )
            errors = []
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.goto(url)
            yield page
            assert not errors
        finally:
            browser.close()


@pytest.mark.browser
def test_usage_history(dashboard_page):
    from playwright.sync_api import expect

    page = dashboard_page

    def history(route):
        data = route.fetch().json()
        entry = data["token_usage"][0]
        data["token_usage"] = [
            {**entry, "command": "replay"},
            {**entry, "usage": {"used": 42}},
        ]
        route.fulfill(json=data)

    page.route("**/api/run/**", history)
    page.set_viewport_size({"width": 360, "height": 740})
    page.reload()
    page.locator("#open-usage").click()
    expect(page.locator("#usage-total")).to_contain_text("replay")
    expect(page.locator(".usage-stage")).to_have_count(5)
    assert page.locator("#token-usage").evaluate("el => el.scrollWidth <= el.clientWidth")
    page.locator("#usage-entry-trigger").click()
    page.locator('#usage-entry-choices [data-value="1"]').click()
    expect(page.locator("#usage-total")).to_have_text("crawl · 42")
    expect(page.locator(".usage-stage")).to_have_count(0)


@pytest.mark.browser
def test_dashboard_results(dashboard_page):
    from playwright.sync_api import expect

    page = dashboard_page
    panel = page.locator("#token-usage")
    page.locator("#open-usage").click()
    expect(panel).to_be_visible()
    expect(panel.locator("#usage-total")).to_contain_text("crawl")
    stage = panel.locator(".usage-stage").filter(has_text="dedup")
    stage.locator("summary").click()
    expect(stage.locator("dd").last).to_have_text("1")
    panel.get_by_role("button", name="close").click()
    expect(panel).to_be_hidden()
    expect(page.locator("#cards > .result")).to_have_count(1)
    expect(page.locator("#cards")).to_contain_text("Open workshop")
    page.locator("#open-filters").click()
    expect(page.locator("#filter-dialog")).to_be_visible()
    page.locator("#when-chips button", has_text="past").click()
    expect(page.locator("#cards > .result")).to_have_count(2)
    expect(page.locator("#cards")).to_contain_text("Expired workshop")
    page.locator("#chips button", has_text="irrelevant").click()
    page.keyboard.press("Escape")
    expect(page.locator("#filter-dialog")).to_be_hidden()
    expect(page.locator("#cards")).to_contain_text("No workshop is offered on this page.")


@pytest.mark.browser
@pytest.mark.parametrize("width", [390, 1280])
def test_drawer_history(dashboard_page, width):
    from playwright.sync_api import expect

    page = dashboard_page
    page.set_viewport_size({"width": width, "height": 720})
    page.locator("#q").fill("workshop")
    menu = page.locator("#menu")
    drawer = page.locator("#drawer")
    menu.click()
    expect(drawer.locator('[aria-current="page"]')).to_have_text("dashboard")
    page.keyboard.press("Escape")
    expect(drawer).to_be_hidden()
    menu.click()
    drawer.get_by_text("model", exact=True).click()
    expect(drawer).to_be_hidden()
    expect(page.locator('[data-page="settings/model"]')).to_be_visible()
    page.go_back()
    expect(page.locator("#q")).to_have_value("workshop")
    expect(page.locator("#q")).to_be_visible()
    page.go_forward()
    expect(page.locator('[data-page="settings/model"]')).to_be_visible()


@pytest.mark.browser
def test_form_rules(dashboard_page):
    from playwright.sync_api import expect

    page = dashboard_page

    expected = []

    def preferences(route):
        data = route.fetch().json()
        expected.extend(data["data"])
        data["data"]["fetch_concurrency"].update(minimum=2, maximum=20)
        route.fulfill(json=data)

    page.route("**/api/settings/advanced", preferences)
    page.goto(page.url.split("#")[0] + "#/settings/advanced")
    form = page.locator("#advanced-settings")
    downloads = form.locator('[name="fetch_concurrency"]')
    expect(downloads).to_have_attribute("min", "2")
    names = form.locator("input[name], select[name]").evaluate_all("fields => fields.map(field => field.name)")
    assert sorted(names) == sorted(expected)
    expect(downloads).to_have_attribute("max", "20")
    expect(downloads).to_have_attribute("step", "1")
    downloads.fill("21")
    assert not downloads.evaluate("input => input.checkValidity()")
    timeout = form.locator('[name="fetch_timeout_read"]')
    expect(timeout).to_have_attribute("step", "any")
    timeout.fill("0")
    assert not timeout.evaluate("input => input.checkValidity()")
    timeout.fill("0.5")
    assert timeout.evaluate("input => input.checkValidity()")

    page.goto(page.url.split("#")[0] + "#/new")
    budget = page.locator('#new-crawl [name="page-budget"]')
    expect(budget).to_have_attribute("min", "0")
    expect(budget).to_have_attribute("step", "1")


@pytest.mark.browser
def test_crawl_defaults(dashboard_page):
    from playwright.sync_api import expect

    page = dashboard_page
    defaults = {"fetcher": "auto", "analysis": "off", "dedup": "on", "log-level": "INFO"}

    def options(route):
        data = route.fetch().json()
        data["data"]["choice_defaults"] = defaults
        route.fulfill(json=data)

    page.route("**/api/crawl-options", options)
    page.route("**/api/jobs", lambda route: route.fulfill(status=400, json={"error": "Test stopped"}))
    page.goto(page.url.split("#")[0] + "#/new")
    form = page.locator("#new-crawl")
    form.locator("summary", has_text="sources and analysis").click()
    for name, value in defaults.items():
        expect(form.locator(f"#{name}-trigger")).to_have_text(value)
    form.locator("#analysis-trigger").click()
    form.locator('#analysis-choices [data-value="on"]').click()
    defaults["log-level"] = "DEBUG"
    form.dispatch_event("revisit")
    expect(form.locator("#log-level-trigger")).to_have_text("DEBUG")
    expect(form.locator("#analysis-trigger")).to_have_text("on")
    form.locator('[name="prompt"]').fill("Find workshops")
    form.locator('[name="seeds"]').fill("https://example.org")
    with page.expect_request("**/api/jobs") as request:
        form.locator('button[type="submit"]').click()
    payload = request.value.post_data_json
    assert payload["analysis"] == "on"
    assert not {"log-level", "fetcher", "dedup"} & payload.keys()


@pytest.mark.browser
def test_draining_toggle(dashboard_page):
    from playwright.sync_api import expect

    page = dashboard_page
    page.goto(page.url.split("#")[0] + "#/new")
    form = page.locator("#new-crawl")
    form.locator("summary", has_text="budgets and limits").click()
    draining = form.locator('[name="draining"]')
    pages = form.locator('[name="page-budget"]')
    pages.fill("20")
    draining.check()
    expect(pages).to_be_disabled()
    draining.uncheck()
    expect(pages).to_have_value("20")
    pages.fill("0")
    expect(draining).to_be_checked()
    expect(pages).to_be_disabled()
    draining.uncheck()
    expect(pages).to_have_value("20")


@pytest.mark.browser
def test_crawl_preset(dashboard_page):
    from playwright.sync_api import expect

    page = dashboard_page

    def options(route):
        data = route.fetch().json()
        data["data"]["presets"] = ["demo"]
        data["data"]["choice_defaults"]["analysis"] = "on"
        data["data"]["limits"]["page-budget"]["default"] = 37
        route.fulfill(json=data)

    preset = {
        "prompt": "Find workshops",
        "seeds": "https://example.org/a,b",
        "page-budget": 0,
        "expand-seeds": True,
        "session": ["saved.json"],
        "analysis": "off",
    }
    page.route("**/api/crawl-options", options)
    page.route("**/api/presets", lambda route: route.fulfill(json=preset))
    page.route("**/api/jobs", lambda route: route.fulfill(status=400, json={"error": "Test stopped"}))
    page.goto(page.url.split("#")[0] + "#/new")
    form = page.locator("#new-crawl")
    picker = form.locator("#preset-dropdown")
    picker.get_by_role("combobox").click()
    picker.get_by_role("option", name="demo").click()
    expect(form.locator('[name="prompt"]')).to_have_value(preset["prompt"])
    expect(form.locator("#analysis-trigger")).to_have_text("off")
    expect(form.locator('[name="page-budget"]')).to_be_disabled()
    skip = form.get_by_role("radio", name="Run without saving")
    update = form.locator('[name="saving"][value="update"]')
    create = form.get_by_role("radio", name="save as a new preset")
    save = form.locator('[name="save-preset"]')
    expect(skip).to_be_checked()
    expect(save).to_be_hidden()
    expect(form.locator("#update-name")).to_have_text("demo")
    create.check()
    save.fill("copy")
    with page.expect_request("**/api/jobs") as request:
        form.locator('button[type="submit"]').click()
    payload = request.value.post_data_json
    assert payload["save-preset"] == "copy" and "update-preset" not in payload
    assert "saving" not in payload
    update.check()
    expect(save).to_be_hidden()
    expect(create).not_to_be_checked()
    expect(form.locator("#preset-sessions")).to_be_checked()
    expect(form.locator("#search-platforms")).to_be_hidden()
    with page.expect_request("**/api/jobs") as request:
        form.locator('button[type="submit"]').click()
    payload = request.value.post_data_json
    assert payload["update-preset"] == "on" and "save-preset" not in payload
    assert payload["seed-file"] == [preset["seeds"]]
    assert payload["draining"] == "on" and payload["analysis"] == "off"
    assert "session" not in payload and "page-budget" not in payload
    form.locator("summary", has_text="budgets and limits").click()
    draining = form.locator('[name="draining"]')
    pages = form.locator('[name="page-budget"]')
    draining.uncheck()
    expect(pages).to_have_value("37")
    with page.expect_request("**/api/jobs") as request:
        form.locator('button[type="submit"]').click()
    payload = request.value.post_data_json
    assert payload["page-budget"] == "37" and "draining" not in payload
    picker.get_by_role("combobox").click()
    picker.get_by_role("option", name="no preset").click()
    expect(form.locator('[name="prompt"]')).to_have_value("")
    expect(form.locator('[name="page-budget"]')).to_be_enabled()
    expect(form.locator("#analysis-trigger")).to_have_text("on")
    expect(update).to_be_hidden()
    expect(skip).to_be_checked()
    expect(save).to_be_hidden()
    expect(form.locator("#preset-sessions")).to_be_hidden()
    form.locator('[name="expand-seeds"]').check()
    expect(form.locator("#search-platforms")).to_be_visible()


@pytest.mark.browser
def test_manage_presets(dashboard_page):
    from playwright.sync_api import expect

    page = dashboard_page
    page.set_viewport_size({"width": 390, "height": 844})

    def presets(route):
        data = route.request.post_data_json
        if data["action"] == "save":
            assert data["task"] and data["name"] == "daily"
            route.fulfill(json={"presets": ["daily"], "form": {"prompt": "Saved goal"}})
        else:
            assert data["action"] == "delete" and data["name"] == "daily"
            route.fulfill(json={"presets": []})

    page.route("**/api/presets", presets)
    page.goto(page.url.split("#")[0] + "#/new")
    manage = page.locator("#manage-presets")
    manage.click()
    dialog = page.locator("#preset-dialog")
    picker = dialog.locator("#preset-task-dropdown")
    expect(picker.get_by_role("combobox")).to_have_text("choose a run")
    picker.get_by_role("combobox").click()
    picker.get_by_role("option").nth(1).click()
    dialog.get_by_label("preset name").fill("daily")
    dialog.get_by_role("button", name="save and load").click()
    expect(dialog).to_be_hidden()
    expect(page.locator("#preset-dropdown button")).to_have_text("daily")
    expect(page.locator('#new-crawl [name="prompt"]')).to_have_value("Saved goal")
    manage.click()
    page.once("dialog", lambda confirmation: confirmation.accept())
    dialog.get_by_role("button", name="delete daily").click()
    expect(dialog.locator("#saved-presets li")).to_have_count(0)
    dialog.get_by_role("button", name="close").click()
    expect(page.locator("#preset-dropdown button")).to_have_text("no preset")


@pytest.mark.browser
def test_preset_pages(dashboard_page):
    from playwright.sync_api import expect

    page = dashboard_page

    def options(route):
        data = route.fetch().json()
        data["data"]["presets"] = [f"item{i:03}" for i in range(41)]
        route.fulfill(json=data)

    page.route("**/api/crawl-options", options)
    page.route("**/api/presets", lambda route: route.fulfill(json={"prompt": route.request.post_data_json["name"]}))
    page.goto(page.url.split("#")[0] + "#/new")
    picker = page.locator("#preset-dropdown")
    picker.get_by_role("combobox").click()
    picker.get_by_role("option", name="find more presets…").click()
    rows = page.locator("#saved-presets li")
    expect(rows).to_have_count(20)
    page.locator("#preset-pages").get_by_text("next").click()
    expect(rows.first).to_contain_text("item020")
    page.locator("#find-preset").fill("ITEM040")
    expect(rows).to_have_count(1)
    rows.get_by_role("button", name="load item040").click()
    expect(picker.get_by_role("combobox")).to_have_text("item040")
    expect(page.locator('#new-crawl [name="prompt"]')).to_have_value("item040")


@pytest.mark.browser
@pytest.mark.parametrize("width", [390, 1280])
def test_form_styles(dashboard_page, width):
    from playwright.sync_api import expect

    page = dashboard_page
    page.set_viewport_size({"width": width, "height": 800})
    page.goto(page.url.split("#")[0] + "#/new")
    expect(page.locator("#preset-trigger")).to_be_visible()

    def typography(selector):
        values = page.locator(selector).evaluate_all(
            """nodes => nodes.map(node => {
              const s = getComputedStyle(node);
              return [s.fontFamily, s.fontSize, s.fontWeight, s.color, s.textDecorationLine].join('|');
            })"""
        )
        assert len(set(values)) == 1, selector
        return values[0]

    headings = typography(".settings h3, .settings summary, .settings fieldset:not(.choice-field) > legend")
    labels = typography(".settings label:not(.check), .settings .choice-field legend")
    choices = typography(".settings .check")
    hints = typography(".settings .hint, .settings small")
    assert "|16px|700|" in headings
    assert "|14px|600|" in labels
    assert "|14px|500|" in choices
    assert "|13px|500|" in hints
    page.locator('label[for="preset-trigger"]').click()
    expect(page.locator("#preset-choices")).to_be_visible()
    typography(".settings .select, .settings .select-option, .settings textarea")
    page.mouse.move(0, 0)
    assert typography(".job-actions a[href='#/new'], #manage-presets, #choose-seeds").endswith("|none")
