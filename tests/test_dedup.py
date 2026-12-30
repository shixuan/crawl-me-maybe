"""Validate grouping boundaries, persistence and scheduler failure isolation."""

import json
import sqlite3
from contextlib import closing
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock

import pytest

from crawlme.analysis import AnalysisResult
from crawlme.dedup.grouper import DedupError, Grouper, fingerprint
from crawlme.digest import Page
from crawlme.errors import Error, ErrorHandler, Kind
from crawlme.goals import Goal
from crawlme.llm import LLMResponse, TokenBudget
from crawlme.persist import Storage
from crawlme.persist.read import connect
from crawlme.scheduler.engine import create_engine
from crawlme.ui.dashboard import reader
from crawlme.urls import URL


def client_response(groups, *, singletons=(), truncated=False):
    client = MagicMock()
    client.chat = AsyncMock(
        return_value=LLMResponse(
            json.dumps({"groups": groups, "singletons": list(singletons)}), 100, 20, "test", truncated
        )
    )
    return client


@pytest.mark.parametrize(
    "groups",
    [
        [{"members": ["1", "1", "2"], "overview": "duplicate"}],
        [{"members": ["1", "2", "invented"], "overview": "unknown"}],
        [{"members": [], "overview": "empty"}],
        [{"members": ["1"], "overview": "singleton in groups"}],
    ],
)
async def test_bad_partition(groups):
    grouper = Grouper(client_response(groups), max_chars=10000)
    with pytest.raises(DedupError) as caught:
        await grouper.group(Goal(prompt="gifts"), [{"analysis_id": "a"}, {"analysis_id": "b"}])
    assert isinstance(caught.value, Error)
    assert caught.value.source == "dedup" and caught.value.kind == Kind.INVALID_OUTPUT
    if len(groups[0]["members"]) < 2:
        assert caught.value.code == "invalid_groups" and isinstance(caught.value.__cause__, ValueError)
    else:
        assert caught.value.code == "invalid_members"


async def test_group_evidence_and_score():
    client = client_response([{"members": ["1", "2"], "overview": "Same offer; terms differ."}])
    rows = [
        {"analysis_id": "a", "extracted": {"condition": {"value": "two large", "evidence": "two large"}}},
        {"analysis_id": "b", "extracted": {"condition": {"value": "any two", "evidence": "any two"}}},
    ]
    result = await Grouper(client, max_chars=10000).group(Goal(prompt="gifts"), rows)
    assert result[0].members == ["a", "b"]
    assert json.loads(client.chat.call_args.args[0])["results"] == [
        {"ref": "1", "extracted": rows[0]["extracted"]},
        {"ref": "2", "extracted": rows[1]["extracted"]},
    ]
    assert set(result[0].model_dump()) == {"members", "overview"}


async def test_oversized_input_skips_llm():
    client = client_response([])
    with pytest.raises(DedupError, match="exceeds"):
        await Grouper(client, max_chars=10).group(Goal(prompt="gifts"), [{"analysis_id": "a"}, {"analysis_id": "b"}])
    client.chat.assert_not_called()


async def test_truncated_output_rejected():
    client = client_response([{"members": ["1", "2"], "overview": "offer"}], truncated=True)
    with pytest.raises(DedupError, match="truncated"):
        await Grouper(client, max_chars=10000).group(Goal(prompt="gifts"), [{"analysis_id": "a"}, {"analysis_id": "b"}])


async def test_singleton_needs_no_llm():
    client = client_response([])
    groups = await Grouper(client, max_chars=10000).group(
        Goal(prompt="gifts"), [{"analysis_id": "a", "summary": "offer"}]
    )
    assert groups[0].members == ["a"]
    client.chat.assert_not_called()


async def test_singleton_summaries():
    rows = [{"analysis_id": "a", "summary": "one"}, {"analysis_id": "b", "summary": "two"}]
    groups = await Grouper(client_response([], singletons=["1", "2"]), max_chars=10000).group(
        Goal(prompt="gifts"), rows
    )
    assert [g.members for g in groups] == [["a"], ["b"]]
    assert [g.overview for g in groups] == ["one", "two"]


@pytest.mark.parametrize("singletons", [[], ["1"]])
async def test_missing_refs(singletons):
    client = client_response([], singletons=singletons)
    with pytest.raises(DedupError) as caught:
        await Grouper(client, max_chars=10000).group(Goal(prompt="gifts"), [{"item_id": "a"}, {"item_id": "b"}])
    assert caught.value.code == "invalid_members"
    assert "2" in caught.value.details["missing"]
    assert client.chat.await_count == 2


@pytest.mark.parametrize(
    ("groups", "singletons"),
    [
        ([{"members": ["1", "2"], "overview": "same"}], ["2"]),
        ([], ["1", "1", "2"]),
    ],
)
async def test_overlap_fallback(groups, singletons):
    client = client_response(groups, singletons=singletons)
    results = await Grouper(client, max_chars=10000).group(Goal(prompt="gifts"), [{"item_id": "a"}, {"item_id": "b"}])
    assert sorted(group.members for group in results) == [["a"], ["b"]]
    assert client.chat.await_count == 2


async def test_unknown_singleton():
    client = client_response([], singletons=["1", "2", "3"])
    with pytest.raises(DedupError) as caught:
        await Grouper(client, max_chars=10000).group(Goal(prompt="gifts"), [{"item_id": "a"}, {"item_id": "b"}])
    assert caught.value.code == "invalid_members"
    assert caught.value.details["unknown"] == ["3"]


async def test_stable_refs_and_item_ids():
    rows = [
        {"item_id": "z-real", "analysis_id": "parent-z", "summary": "unique"},
        {"item_id": "b-real", "analysis_id": "parent-b", "summary": "second"},
        {"item_id": "a-real", "analysis_id": "parent-a", "summary": "first"},
    ]
    before = json.dumps(rows)
    before_fingerprint = fingerprint(rows)
    client = client_response([{"members": ["1", "2"], "overview": "same"}], singletons=["3"])
    grouper = Grouper(client, max_chars=10000)
    groups = await grouper.group(Goal(prompt="gifts"), rows)
    first_prompt = client.chat.call_args.args[0]
    again = await grouper.group(Goal(prompt="gifts"), list(reversed(rows)))
    assert client.chat.call_args.args[0] == first_prompt
    assert json.loads(first_prompt)["results"] == [
        {"ref": "1", "summary": "first"},
        {"ref": "2", "summary": "second"},
        {"ref": "3", "summary": "unique"},
    ]
    assert [g.members for g in groups] == [["a-real", "b-real"], ["z-real"]]
    assert groups == again
    assert json.dumps(rows) == before
    assert fingerprint(rows) == before_fingerprint


async def test_duplicate_input_ids():
    client = client_response([], singletons=["1", "2"])
    with pytest.raises(DedupError) as caught:
        await Grouper(client, max_chars=10000).group(Goal(prompt="gifts"), [{"item_id": "a"}, {"item_id": "a"}])
    assert caught.value.kind == Kind.INVALID_INPUT
    client.chat.assert_not_called()


async def test_stored_groups_replay(tmp_path):
    storage = Storage.create(tmp_path)
    await storage.start()
    goal = Goal(prompt="gifts")
    storage.save_goal(goal.model_dump(mode="json"))
    for n, score in enumerate([0.9, 0.7]):
        page = Page(
            url=URL(raw=f"https://example.com/{n}", canonical=f"https://example.com/{n}", url_key=str(n)),
            url_key=str(n),
        )
        storage.save_page(page)
        result = AnalysisResult(
            page_id=page.page_id,
            url_key=str(n),
            goal_id=goal.goal_id,
            classification="RELEVANT",
            relevance_score=score,
            summary="offer",
        )
        storage.save_analysis(result.model_dump(mode="json"))
    try:
        rows = await storage.dedup_inputs(goal.goal_id)
        ids = [r["item_id"] for r in rows]
        await storage.save_groups(
            goal.goal_id, fingerprint(rows), [{"members": ids, "overview": "one offer"}], model="test"
        )
        with sqlite3.connect(storage.db_path) as con:
            con.row_factory = sqlite3.Row
            assert reader.read_groups(con, goal.goal_id)[0]["members"] == ids
            # Failed publication must roll back the snapshot as well as its groups.
            with pytest.raises(sqlite3.IntegrityError):
                await storage.save_groups(
                    goal.goal_id,
                    fingerprint(rows),
                    [{"members": ids + ids, "overview": "bad"}],
                    model="test",
                )
            assert con.execute("SELECT count(*) FROM dedup_snapshots").fetchone()[0] == 1
            assert con.execute("SELECT count(*) FROM page_analyses").fetchone()[0] == 2
            con.execute("UPDATE page_analyses SET summary = 'changed after replay'")
            con.commit()
            assert reader.read_groups(con, goal.goal_id) == []
    finally:
        await storage.close()


async def test_group_reader_inputs(tmp_path, monkeypatch):
    """Both consumers use the same goal, page revision and evidence for fingerprints."""
    storage = Storage.create(tmp_path)
    await storage.start()
    try:
        for key in ("b", "a"):
            page = Page(
                page_id=f"page-{key}",
                url_key="shared-url",
                url=URL(raw="https://example.com/offer", canonical="https://example.com/offer", url_key="shared-url"),
            )
            storage.save_page(page)
            storage.save_analysis(
                {
                    "analysis_id": key,
                    "page_id": page.page_id,
                    "url_key": page.url_key,
                    "goal_id": "chosen",
                    "classification": "RELEVANT",
                    "relevance_score": 0.9,
                    "summary": key,
                    "extracted": {"offer": {"value": key, "evidence": f"offer {key}"}},
                }
            )
        for key, goal, classification, page_id in (
            ("other-goal", "other", "RELEVANT", "page-a"),
            ("discarded", "chosen", "IRRELEVANT", "page-a"),
            ("orphan", "chosen", "RELEVANT", "missing-page"),
        ):
            storage.save_analysis(
                {"analysis_id": key, "goal_id": goal, "classification": classification, "page_id": page_id}
            )
        rows = await storage.dedup_inputs("chosen")
        assert [row["item_id"] for row in rows] == ["a"]
        assert [row["extracted"]["offer"]["value"] for row in rows] == ["a"]
        await storage.save_groups("chosen", fingerprint(rows), [{"members": ["a"], "overview": "offer"}], model="test")
        observed = []

        def record_inputs(inputs):
            observed.append(inputs)
            return fingerprint(inputs)

        monkeypatch.setattr(reader, "fingerprint", record_inputs)
        with closing(connect(Path(storage.db_path))) as db:
            assert reader.read_groups(db, "chosen")[0]["members"] == ["a"]
            assert observed[-1] == rows
            assert reader.read_groups(db, "other") == []
            with closing(sqlite3.connect(storage.db_path)) as writer:
                writer.execute("UPDATE page_analyses SET summary = 'unrelated edit' WHERE goal_id = 'other'")
                writer.commit()
                assert reader.read_groups(db, "chosen")
                writer.execute("UPDATE page_analyses SET summary = 'old revision edit' WHERE analysis_id = 'b'")
                writer.commit()
                assert reader.read_groups(db, "chosen")
                writer.execute("UPDATE page_analyses SET extracted_json = '{}' WHERE analysis_id = 'a'")
                writer.commit()
            assert reader.read_groups(db, "chosen") == []
    finally:
        await storage.close()


async def test_failure_preserves_results():
    from crawlme.dedup import DedupError
    from crawlme.scheduler.pipelines.dedup import DedupPipeline

    grouper = MagicMock(group=AsyncMock(side_effect=DedupError("bad model reply")))
    storage = MagicMock(dedup_inputs=AsyncMock(return_value=[{"analysis_id": "a"}]), save_groups=AsyncMock())
    worker = DedupPipeline(grouper, storage=storage, model="test", error_handler=ErrorHandler())
    await create_engine(worker).run(Goal(prompt="gifts"))
    assert worker.report == {"status": "failed", "error": "bad model reply"}
    storage.save_groups.assert_not_called()


@pytest.mark.parametrize(
    "bad",
    [
        "not json",
        '{"groups":[{"members":["1","2"],"overview":"x"}],"singletons":["2"]}',
        '{"groups":[{"members":["1","invented"],"overview":"x"}],"singletons":[]}',
        '{"groups":[{"members":[],"overview":"x"}],"singletons":["1","2"]}',
        '{"groups":[],"singletons":["1"]}',
        '{"groups":[]}',
        '{"singletons":["1","2"]}',
        '{"groups":[],"singletons":[1,2]}',
    ],
)
async def test_invalid_reply_retried(bad, caplog):
    caplog.set_level("DEBUG", logger="crawlme.dedup.grouper")
    client = client_response([{"members": ["1", "2"], "overview": "offer"}])
    good = client.chat.return_value
    client.chat.side_effect = [LLMResponse(bad, 1, 1, "test"), good]
    groups = await Grouper(client, max_chars=10000).group(
        Goal(prompt="gifts"), [{"analysis_id": "a"}, {"analysis_id": "b"}]
    )
    assert [g.members for g in groups] == [["a", "b"]]
    assert client.chat.await_count == 2
    repair = json.loads(client.chat.call_args.args[0])["repair"]
    assert repair["previous_response"] == bad
    assert repair["error"]
    assert any(bad in r.getMessage() and getattr(r, "file_only", False) for r in caplog.records)


async def test_invalid_retry_stops(caplog):
    client = client_response([{"members": ["1", "1", "unknown"], "overview": "offer"}])
    with pytest.raises(DedupError, match=r"duplicate refs.*1.*unknown refs.*unknown.*missing refs.*2"):
        await Grouper(client, max_chars=10000).group(Goal(prompt="gifts"), [{"analysis_id": "a"}, {"analysis_id": "b"}])
    assert client.chat.await_count == 2


async def test_repair_respects_budget(monkeypatch):
    from types import SimpleNamespace

    from crawlme.llm import Client, TokenBudgetError

    budget = TokenBudget(limit=10)
    client = Client("test", budget=budget)
    complete = AsyncMock(
        return_value=SimpleNamespace(
            choices=[SimpleNamespace(message=SimpleNamespace(content="not json"))],
            usage=SimpleNamespace(prompt_tokens=10, completion_tokens=1),
        )
    )
    monkeypatch.setattr(client, "_complete", complete)
    with pytest.raises(TokenBudgetError):
        await Grouper(client, max_chars=10000).group(Goal(prompt="gifts"), [{"analysis_id": "a"}, {"analysis_id": "b"}])
    complete.assert_awaited_once()
    assert budget.calls == 1


async def test_repair_input_limit():
    client = client_response([])
    client.chat.return_value = LLMResponse("x" * 10000, 1, 1, "test")
    with pytest.raises(DedupError, match="exceeds"):
        await Grouper(client, max_chars=10000).group(Goal(prompt="gifts"), [{"analysis_id": "a"}, {"analysis_id": "b"}])
    client.chat.assert_awaited_once()


async def test_filter_latest_verdict(tmp_path):
    storage = Storage.create(tmp_path)
    await storage.start()
    try:
        page = Page(url=URL(raw="https://example.com", canonical="https://example.com", url_key="page"), url_key="page")
        storage.save_page(page)
        for key, verdict, stamp in [
            ("old", "RELEVANT", "2026-01-01"),
            ("new", "IRRELEVANT", "2026-01-02"),
            ("late-insert", "RELEVANT", "2026-01-01"),
        ]:
            storage.save_analysis(
                {
                    "analysis_id": key,
                    "page_id": page.page_id,
                    "url_key": page.url_key,
                    "goal_id": "goal",
                    "classification": verdict,
                    "analyzed_at": stamp,
                }
            )
        assert await storage.dedup_inputs("goal") == []
    finally:
        await storage.close()


async def test_grouping_policy():
    goal = Goal(prompt="papers", extraction_spec={"fields": {"author": "writer"}})
    rows = [{"analysis_id": "a"}, {"analysis_id": "b"}]
    client = client_response([], singletons=["1", "2"])
    grouper = Grouper(client, max_chars=10000)
    await grouper.group(goal, rows)
    strict = client.chat.call_args.kwargs["system"]
    rule = "One result per author"
    goal.extraction_spec["grouping"] = rule
    await grouper.group(goal, rows)
    grouped = client.chat.call_args.kwargs["system"]
    assert "spec.grouping" in grouped and "spec.grouping" not in strict
    assert "Do not broaden" in strict and "Do not broaden" not in grouped
    assert json.loads(client.chat.call_args.args[0])["spec"]["grouping"] == rule


async def test_compact_input_boundary():
    from crawlme import prompts

    goal = Goal(prompt="offers")
    rows = [{"analysis_id": "a", "summary": "A café offer"}, {"analysis_id": "b"}]
    payload = {
        "goal": goal.prompt,
        "spec": goal.extraction_spec,
        "results": [{"summary": "A café offer", "ref": "1"}, {"ref": "2"}],
    }
    compact = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
    limit = len(compact) + len(prompts.dedup_system(goal))
    client = client_response([], singletons=["1", "2"])
    await Grouper(client, max_chars=limit).group(goal, rows)
    assert client.chat.call_args.args[0] == compact
    client.chat.reset_mock()
    with pytest.raises(DedupError, match="exceeds"):
        await Grouper(client, max_chars=limit - 1).group(goal, rows)
    client.chat.assert_not_called()


async def test_storage_failure_no_retry():
    from crawlme.scheduler.pipelines.dedup import DedupPipeline

    failure = OSError("disk full")
    grouper = MagicMock(group=AsyncMock(return_value=[]))
    storage = MagicMock(dedup_inputs=AsyncMock(return_value=[]), save_groups=AsyncMock(side_effect=failure))
    worker = DedupPipeline(grouper, storage=storage, model="test", error_handler=ErrorHandler())
    with pytest.raises(OSError) as caught:
        await create_engine(worker).run(Goal(prompt="gifts"))
    assert caught.value is failure
    grouper.group.assert_awaited_once()
    storage.save_groups.assert_awaited_once()


@pytest.mark.parametrize("repair_ok", [True, False])
async def test_retry_disputed_items(repair_ok):
    original = {
        "groups": [{"members": members, "overview": "offer"} for members in (["1", "2"], ["3", "4"], ["4", "5"])],
        "singletons": ["6"],
    }
    repair = {"groups": [{"members": ["3", "4", "5"], "overview": "corrected"}], "singletons": []}
    client = client_response([])
    client.chat.side_effect = [
        LLMResponse(json.dumps(value), 1, 1, "test") for value in (original, repair if repair_ok else original)
    ]
    groups = await Grouper(client, max_chars=10000).group(
        Goal(prompt="offers"), [{"item_id": str(i)} for i in range(1, 7)]
    )
    assert {row["ref"] for row in json.loads(client.chat.call_args.args[0])["results"]} == {"3", "4", "5"}
    expected = {("1", "2"), ("6",)}
    expected.update([("3", "4", "5")] if repair_ok else [("3",), ("4",), ("5",)])
    assert {tuple(g.members) for g in groups} == expected
