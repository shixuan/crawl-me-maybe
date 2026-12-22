"""Item boundaries, revision replacement and grouping through the stored result path."""

import csv
import datetime
import io
import json
import sqlite3
from unittest.mock import AsyncMock, MagicMock

import pytest

from crawlme.analysis import AnalysisError, AnalysisResult, Analyzer
from crawlme.analysis.models import Evidence
from crawlme.analysis.validator import validate_analysis
from crawlme.dedup.grouper import Grouper
from crawlme.digest import Page
from crawlme.digest.models import PageSource
from crawlme.errors import Error, ErrorHandler, Kind
from crawlme.goals import Goal
from crawlme.llm import LLMResponse
from crawlme.persist import Storage, read_results
from crawlme.scheduler.engine import create_engine
from crawlme.scheduler.pipelines.dedup import DedupPipeline
from crawlme.ui.dashboard import reader
from crawlme.urls import URL


def page(text):
    return Page(
        url=URL(raw="https://example.com/list", canonical="https://example.com/list", url_key="list"),
        url_key="list",
        plain_text=text,
    )


def response(entries):
    return {
        "classification": "RELEVANT",
        "relevance_score": 0.9,
        "summary": "Matching entries",
        "items": [
            {
                "summary": text,
                "relevance_score": 0.8,
                "evidence": [text],
                "extracted": {"name": {"value": text, "evidence": text}},
            }
            for text in entries
        ],
    }


@pytest.mark.parametrize("refs", [None, [], ["9"], [1], ["1", "1"], ["2"], ["1", "2"]])
def test_sources_reject_unknown_or_unrelated_passages(refs):
    p = page("Alice measured 30. Bob measured 40.")
    p.sources = [
        PageSource(url="https://example.com/a", author="Alice", text="Alice measured 30."),
        PageSource(url="https://example.com/b", author="Bob", text="Bob measured 40."),
    ]
    raw = response(["Alice measured 30."])
    raw["items"][0]["sources"] = refs
    with pytest.raises(AnalysisError):
        validate_analysis(raw, Evidence.from_page(p, 3000), Goal(prompt="measurements"), model="test", tokens_used=0)


async def test_item_sources_survive_storage_and_dedup_input(tmp_path):
    p = page("Alice measured 30.")
    p.sources = [PageSource(url="https://example.com/a", author="Alice", text=p.plain_text)]
    raw = response([p.plain_text])
    raw["items"][0]["sources"] = ["1"]
    goal = Goal(prompt="measurements")
    result = validate_analysis(raw, Evidence.from_page(p, 3000), goal, model="test", tokens_used=0)
    storage = Storage.create(tmp_path)
    await storage.start()
    try:
        storage.save_page(p)
        storage.save_analysis(result.model_dump(mode="json"))
        rows = await storage.dedup_inputs(goal.goal_id)
        assert rows[0]["sources"] == [{"url": "https://example.com/a", "author": "Alice", "published_at": None}]
        from crawlme.persist.read import page_from_row

        assert page_from_row((await storage.list_pages())[0]).sources == p.sources
    finally:
        await storage.close()


@pytest.mark.parametrize(
    "goal_text,entries",
    [
        ("Find software jobs", ["Aster seeks a Python engineer.", "Birch seeks a database engineer."]),
        ("Find compact cameras", ["Aster camera weighs 200g.", "Birch camera weighs 220g."]),
        ("Find compiler articles", ["An introduction to register allocation."]),
        ("Find free workshops", ["Aster hosts a free pottery class.", "Birch hosts a free drawing class."]),
    ],
)
def test_general_item_protocol(goal_text, entries):
    goal = Goal(prompt=goal_text, extraction_spec={"fields": {"name": "matching entry"}})
    result = validate_analysis(
        response(entries), Evidence.from_page(page("\n".join(entries)), 3000), goal, model="test", tokens_used=10
    )
    assert len(result.items) == len(entries)
    assert len({item.item_id for item in result.items}) == len(entries)
    assert [item.summary for item in result.items] == entries
    assert [item.extracted["name"].evidence for item in result.items] == entries
    assert result.classification == "RELEVANT"


@pytest.mark.parametrize("items", [None, {}, ["bad"], [], [{"summary": "invented", "evidence": ["missing"]}]])
def test_invalid_items_rejected(items):
    with pytest.raises(AnalysisError) as caught:
        validate_analysis(
            {"classification": "RELEVANT", "items": items},
            Evidence.from_page(page("source"), 3000),
            Goal(prompt="find entries"),
            model="test",
            tokens_used=0,
        )
    assert isinstance(caught.value, Error)
    assert caught.value.source == "analysis" and caught.value.kind == Kind.INVALID_OUTPUT


async def test_item_time_correction():
    entries = ["Aster ends May 12, 2027.", "Birch ends June 9, 2027."]
    raw = response(entries)
    raw["items"][0]["time"] = {"status": "extracted", "ends_on": {"value": "2027-05-12", "evidence": [entries[0]]}}
    raw["items"][1]["time"] = {
        "status": "extracted",
        "ends_on": {"value": "2027-06-09", "evidence": ["Missing quote"]},
    }
    client = MagicMock()
    client.chat = AsyncMock(
        side_effect=[
            LLMResponse(json.dumps(raw), 100, 50, "test"),
            LLMResponse(
                json.dumps(
                    {"time": {"status": "extracted", "ends_on": {"value": "2027-06-09", "evidence": [entries[1]]}}}
                ),
                100,
                50,
                "test",
            ),
        ]
    )
    analyzer = Analyzer(client)
    result = await analyzer.analyze(page("\n".join(entries)), Goal(prompt="find offers", time_policy="offer expiry"))
    assert [i.ends_on for i in result.items] == [datetime.date(2027, 5, 12), datetime.date(2027, 6, 9)]
    assert result.tokens_used == 300
    assert client.chat.await_count == 2


async def test_items_replay_and_groups(tmp_path, capsys):
    from pathlib import Path

    storage = Storage.create(tmp_path)
    await storage.start()
    goal = Goal(prompt="find products", extraction_spec={"fields": {"name": "product name"}})
    source = page("Aster camera.\nBirch camera.")
    storage.save_goal(goal.model_dump(mode="json"))
    storage.save_page(source)
    result = validate_analysis(
        response(["Aster camera.", "Birch camera."]),
        Evidence.from_page(source, 3000),
        goal,
        model="test",
        tokens_used=5,
    )
    storage.save_analysis(result.model_dump(mode="json"))
    try:
        rows = await storage.dedup_inputs(goal.goal_id)
        assert len(rows) == 2
        assert {row["item_id"] for row in rows} == {i.item_id for i in result.items}
        assert len({row["url"] for row in rows}) == 1
        client = MagicMock()
        client.chat = AsyncMock(return_value=LLMResponse('{"groups": [], "singletons": ["1", "2"]}', 20, 10, "test"))
        report = await create_engine(
            DedupPipeline(Grouper(client, max_chars=10000), storage=storage, model="test", error_handler=ErrorHandler())
        ).run(goal)
        assert report["groups"] == 2
        stored = read_results(Path(storage.db_path))
        assert len(stored.analyses) == 1 and len(stored.items) == 2
        shown = reader.read_run(tmp_path, Path(storage.db_path).parent.parent.name, goal.goal_id)
        assert len(shown["rows"]) == 2 and len(shown["groups"]) == 2
        other = Page(
            url=URL(raw="https://example.com/aster", canonical="https://example.com/aster", url_key="aster"),
            url_key="aster",
            plain_text="Aster camera.",
        )
        duplicate = validate_analysis(
            response(["Aster camera."]), Evidence.from_page(other, 3000), goal, model="test", tokens_used=5
        )
        storage.save_page(other)
        storage.save_analysis(duplicate.model_dump(mode="json"))
        pair = [result.items[0].item_id, duplicate.items[0].item_id]
        refs = {row["item_id"]: str(index) for index, row in enumerate(await storage.dedup_inputs(goal.goal_id), 1)}
        client.chat.return_value = LLMResponse(
            json.dumps(
                {
                    "groups": [{"members": [refs[item_id] for item_id in pair], "overview": "Aster camera"}],
                    "singletons": [ref for item_id, ref in refs.items() if item_id not in pair],
                }
            ),
            20,
            10,
            "test",
        )
        report = await create_engine(
            DedupPipeline(Grouper(client, max_chars=10000), storage=storage, model="test", error_handler=ErrorHandler())
        ).run(goal)
        assert report == {"status": "complete", "sources": 2, "items": 3, "groups": 2}
        shown = reader.read_run(tmp_path, Path(storage.db_path).parent.parent.name, goal.goal_id)
        assert len(shown["rows"]) == 3 and len(shown["groups"]) == 2
        replacement = AnalysisResult(
            page_id=source.page_id, url_key=source.url_key, goal_id=goal.goal_id, classification="IRRELEVANT", items=[]
        )
        storage.save_analysis(replacement.model_dump(mode="json"))
        assert [r["item_id"] for r in await storage.dedup_inputs(goal.goal_id)] == [duplicate.items[0].item_id]
    finally:
        await storage.close()
    stored = read_results(Path(storage.db_path))
    relevant = [i for i in stored.items if i["classification"] == "RELEVANT"]
    assert [i["item_id"] for i in relevant] == [duplicate.items[0].item_id]
    rejected = [i for i in stored.items if i["classification"] == "IRRELEVANT"]
    assert len(rejected) == 1
    assert rejected[0]["analysis_id"] == replacement.analysis_id
    assert len(stored.analyses) == 2
    shown = reader.read_run(tmp_path, Path(storage.db_path).parent.parent.name, goal.goal_id)
    assert shown["groups"] == []
    assert sorted(row["classification"] for row in shown["rows"]) == ["IRRELEVANT", "RELEVANT"]

    from crawlme.ui.cli.inspect import InspectData, _export

    data = InspectData(
        task_id="test",
        run_dir=Path(storage.db_path).parent.parent,
        state="COMPLETED",
        reason="",
        goal_id=goal.goal_id,
        task_goal_id=goal.goal_id,
        goals=stored.goals,
        pages=stored.pages,
        analyses=stored.analyses,
        goal_counts={goal.goal_id: 2},
        items=stored.items,
    )
    _export(data, "json")
    exported = json.loads(capsys.readouterr().out)
    assert sorted(row["classification"] for row in exported) == ["IRRELEVANT", "RELEVANT"]
    _export(data, "csv")
    exported = list(csv.DictReader(io.StringIO(capsys.readouterr().out)))
    assert sorted(row["classification"] for row in exported) == ["IRRELEVANT", "RELEVANT"]


async def test_item_write_is_atomic(tmp_path):
    storage = Storage.create(tmp_path)
    await storage.start()
    data = {"analysis_id": "bad", "items": [{"item_id": "duplicate", "summary": "A"}] * 2}
    storage.save_analysis(data)
    with pytest.raises(RuntimeError, match="database write failed") as error:
        await storage.close()
    assert isinstance(error.value.__cause__, sqlite3.IntegrityError)
    with sqlite3.connect(storage.db_path) as con:
        assert con.execute("SELECT count(*) FROM page_analyses").fetchone()[0] == 0
        assert con.execute("SELECT count(*) FROM result_items").fetchone()[0] == 0


@pytest.mark.parametrize("part", ["title", "url", "markdown"])
async def test_page_evidence(part):
    source = page("")
    source.title = "Sale | Men | Blue Button Shop"
    source.markdown = "Selected shirts 20% off"
    quote = {"title": source.title, "url": source.url.canonical, "markdown": source.markdown}[part]
    goal = Goal(prompt="sales", extraction_spec={"fields": {"name": "name"}})
    client = MagicMock()
    client.chat = AsyncMock(return_value=LLMResponse(json.dumps(response([quote])), 1, 1, "test"))
    result = await Analyzer(client).analyze(source, goal)
    assert quote in client.chat.call_args.args[0]
    assert result.items[0].extracted["name"].evidence == quote


async def test_visible_text_only():
    source = page("Visible hidden")
    client = MagicMock()
    client.chat = AsyncMock(return_value=LLMResponse(json.dumps(response(["hidden"])), 1, 1, "test"))
    with pytest.raises(AnalysisError, match="quote 1 not found"):
        await Analyzer(client, max_page_chars=7).analyze(source, Goal(prompt="news"))
    assert "hidden" not in client.chat.call_args.args[0]
    assert source.plain_text == "Visible hidden"


def test_source_scope():
    source = page("Outer body")
    source.title = "Outer title"
    source.sources = [
        PageSource(url="https://example.org/1", text="First"),
        PageSource(url="https://example.org/2", text="Second"),
    ]
    evidence = Evidence.from_page(source, 8)
    assert [s.text for s in evidence.sources] == ["First", "Sec"]
    assert source.sources[1].text == "Second"
    assert not evidence.contains("First Sec")
    assert not evidence.contains("Second")
    item = evidence.for_sources(["2"])
    assert item.contains("Sec")
    for text in ("First", source.title, source.plain_text, source.url.canonical):
        assert not item.contains(text)


def test_date_scope():
    source = page("Conditions apply")
    source.title = "Sale ends 2027-06-12"
    source.url = source.url.model_copy(update={"canonical": "https://example.org/2026-12-21"})
    evidence = Evidence.from_page(source, 100)
    assert not evidence.contains("2027-06-12 Conditions")
    assert evidence.contains("2026-12-21")
    assert not evidence.contains("2026-12-21", temporal=True)
    raw = response(["Sale ends 2027-06-12"])
    raw["items"][0]["time"] = {"status": "extracted", "ends_on": {"value": "2027-06-12", "evidence": source.title}}
    goal = Goal(prompt="sales", time_policy="offer validity")
    result = validate_analysis(raw, evidence, goal, model="test", tokens_used=0)
    assert result.items[0].ends_on == datetime.date(2027, 6, 12)


async def test_time_correction_uses_cited_source():
    source = page("")
    source.sources = [
        PageSource(url="https://example.org/1", text="Aster workshop"),
        PageSource(url="https://example.org/2", text="Birch ends June 9, 2027."),
    ]
    raw = response(["Aster workshop"])
    raw["items"][0].update(
        sources=["1"],
        time={
            "status": "extracted",
            "ends_on": {"value": "2027-06-09", "evidence": ["Birch ends June 9, 2027."]},
        },
    )
    correction = {"time": {"status": "not_stated", "reason": "Aster gives no dates."}}
    client = MagicMock()
    client.chat = AsyncMock(side_effect=[LLMResponse(json.dumps(x), 1, 1, "test") for x in (raw, correction)])
    goal = Goal(prompt="workshops", time_policy="event dates")
    result = await Analyzer(client).analyze(source, goal)
    assert client.chat.await_count == 2
    assert result.items[0].ends_on is None
