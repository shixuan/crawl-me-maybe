"""Tests for the Goal Enhancer, with a stub LLM client.

The enhancer depends only on the chat(prompt, system=..., ...)
interface, so the client is faked with a scripted responder.
"""

from __future__ import annotations

import datetime
import json
import logging
from unittest.mock import patch

import pytest

from crawlme.errors import Kind
from crawlme.goals import Goal
from crawlme.goals.enhancer import GoalEnhancer
from crawlme.llm import LLMResponse, RemoteError, TokenBudgetError


class _StubClient:
    def __init__(self, script: list) -> None:
        self._script = list(script)
        self.calls: list[dict] = []

    async def chat(self, prompt: str, *, system: str = "", max_tokens: int | None = None, json_mode: bool = False):
        self.calls.append({"prompt": prompt, "system": system, "json_mode": json_mode, "max_tokens": max_tokens})
        item = self._script.pop(0)
        if isinstance(item, BaseException):
            raise item
        return item


def _resp(content: str) -> LLMResponse:
    return LLMResponse(content=content, input_tokens=10, output_tokens=5, model="stub")


def _goal(prompt: str = "find machine learning papers") -> Goal:
    return Goal(prompt=prompt)


def _valid_json() -> str:
    return (
        '{"goal_statement": "Find machine learning research papers", '
        '"keywords": ["machine learning", "papers"], "since": null}'
    )


async def test_no_client():
    enhanced = await GoalEnhancer(None).enhance(_goal())
    assert enhanced is None


@pytest.mark.parametrize("policy", ["event occurrence", None, {}, ""])
async def test_time_policy_without_extraction_fields(policy):

    data = {"goal_statement": "Find events", "time_policy": policy}
    result = await GoalEnhancer(_StubClient([_resp(json.dumps(data))])).enhance(_goal("find events"))
    assert result.time_policy == (policy if isinstance(policy, str) and policy else None)
    assert result.extraction_spec is None


async def test_json_fills_all():
    enhancer = GoalEnhancer(_StubClient([_resp(_valid_json())]))
    enhanced = await enhancer.enhance(_goal("找机器学习论文"))
    assert enhanced is not None
    assert enhanced.statement == "Find machine learning research papers"
    assert enhanced.keywords == ["machine learning", "papers"]
    assert enhanced.since is None


async def test_prompt_date_updates_after_midnight():
    client = _StubClient([_resp(_valid_json()), _resp(_valid_json())])
    enhancer = GoalEnhancer(client)
    goal = _goal()
    with patch("crawlme.prompts.datetime", wraps=datetime) as clock:
        clock.timezone = datetime.timezone
        clock.datetime.now.side_effect = [
            datetime.datetime(2026, 9, 19, 23, 59, 59, tzinfo=datetime.timezone.utc),
            datetime.datetime(2026, 9, 20, 0, 0, 0, tzinfo=datetime.timezone.utc),
        ]
        await enhancer.enhance(goal)
        await enhancer.enhance(goal)
        assert all(call.args == (datetime.timezone.utc,) for call in clock.datetime.now.call_args_list)
    assert client.calls[0]["system"].startswith("Today is 2026-09-19 (UTC). ")
    assert client.calls[1]["system"].startswith("Today is 2026-09-20 (UTC). ")


async def test_llm_error_propagates():
    enhancer = GoalEnhancer(_StubClient([RemoteError("provider down", kind=Kind.UNAVAILABLE)]))
    with pytest.raises(RemoteError):
        await enhancer.enhance(_goal())


async def test_budget_propagates():
    enhancer = GoalEnhancer(_StubClient([TokenBudgetError("token budget exhausted")]))
    with pytest.raises(TokenBudgetError):
        await enhancer.enhance(_goal())


async def test_garbage_none():
    assert await GoalEnhancer(_StubClient([_resp("not json at all")])).enhance(_goal()) is None
    assert await GoalEnhancer(_StubClient([_resp("{broken")])).enhance(_goal()) is None


async def test_empty_none():
    content = '{"goal_statement": "", "keywords": ["machine learning"]}'
    assert await GoalEnhancer(_StubClient([_resp(content)])).enhance(_goal()) is None


async def test_keywords_sanitized():
    content = (
        '{"goal_statement": "s", "keywords": ["ml", "ml", "", "papers", 42, "k3", "k4", "k5", "k6", "k7", '
        '"k8", "k9", "k10", "k11", "k12", "k13"]}'
    )
    enhanced = await GoalEnhancer(_StubClient([_resp(content)])).enhance(_goal())
    assert enhanced is not None
    assert enhanced.keywords == ["ml", "papers", "k3", "k4", "k5", "k6", "k7", "k8", "k9", "k10", "k11", "k12"]


async def test_keywords_from_prompt():
    content = '{"goal_statement": "Find Rust jobs", "since": null}'
    enhanced = await GoalEnhancer(_StubClient([_resp(content)])).enhance(_goal("find rust jobs"))
    assert enhanced is not None
    assert enhanced.keywords == ["find", "rust", "jobs"]


async def test_since_aware():
    content = '{"goal_statement": "s", "keywords": ["k"], "since": "2026-07-01"}'
    enhanced = await GoalEnhancer(_StubClient([_resp(content)])).enhance(_goal())
    assert enhanced is not None
    assert enhanced.since == datetime.datetime(2026, 7, 1, tzinfo=datetime.timezone.utc)


async def test_since_absurd():
    future = '{"goal_statement": "s", "keywords": ["k"], "since": "2999-01-01"}'
    ancient = '{"goal_statement": "s", "keywords": ["k"], "since": "1990-01-01"}'
    garbage = '{"goal_statement": "s", "keywords": ["k"], "since": "not a date"}'
    for content in (future, ancient, garbage):
        enhanced = await GoalEnhancer(_StubClient([_resp(content)])).enhance(_goal())
        assert enhanced is not None
        assert enhanced.since is None


# extraction spec --------------------------------------------------------


def _spec_json(fields: str) -> str:
    return (
        '{"goal_statement": "Find giveaways", "keywords": ["giveaway"], '
        '"since": null, "extraction_spec": {"fields": ' + fields + "}}"
    )


@pytest.mark.parametrize("rule", ["  One result per author  ", None, "  ", ["author"]])
async def test_grouping_without_fields(rule):
    data = json.loads(_spec_json("{}"))
    data["extraction_spec"]["grouping"] = rule
    enhanced = await GoalEnhancer(_StubClient([_resp(json.dumps(data))])).enhance(_goal())
    assert enhanced is not None
    expected = {"fields": {}, "grouping": "One result per author"} if isinstance(rule, str) and rule.strip() else None
    assert enhanced.extraction_spec == expected


async def test_spec_from_goal():
    enhancer = GoalEnhancer(_StubClient([_resp(_spec_json('{"merchant": "who runs it", "deadline": "when it ends"}'))]))
    enhanced = await enhancer.enhance(_goal())
    assert enhanced is not None
    assert enhanced.extraction_spec == {"fields": {"merchant": "who runs it", "deadline": "when it ends"}}


@pytest.mark.parametrize(
    "fields",
    [
        '{"Merchant Name": "spaces and caps"}',
        '{"9lives": "leading digit"}',
        '{"merchant-name": "hyphen"}',
        '{"merchant": 5}',
        "[]",
    ],
)
async def test_odd_names_drop(fields):
    """A field name becomes a key the whole downstream depends on.

    Anything the model invents that is not a snake_case name is dropped
    rather than carried into the analyzer's prompt and into results.
    """
    enhancer = GoalEnhancer(_StubClient([_resp(_spec_json(fields))]))
    enhanced = await enhancer.enhance(_goal())
    assert enhanced is not None
    assert enhanced.extraction_spec is None


async def test_names_normed():
    many = ", ".join(f'"f{i}": "d{i}"' for i in range(12))
    enhancer = GoalEnhancer(_StubClient([_resp(_spec_json("{" + many + "}"))]))
    enhanced = await enhancer.enhance(_goal())
    assert enhanced is not None
    assert len(enhanced.extraction_spec["fields"]) == 8


async def test_empty_reported(caplog):
    """A reasoning model can spend the whole ceiling before writing JSON.

    It reads as "unparseable" unless it is named, and the cure is a
    bigger ceiling rather than a better parser, so the log has to tell
    the two apart.
    """
    enhancer = GoalEnhancer(_StubClient([LLMResponse(content="", input_tokens=300, output_tokens=4096, model="stub")]))
    with caplog.at_level(logging.WARNING):
        assert await enhancer.enhance(_goal()) is None
    assert "empty content" in caplog.text
    assert "unparseable" not in caplog.text


@pytest.mark.parametrize("preserve_since", [False, True])
@pytest.mark.parametrize("explicit_since", [None, datetime.datetime(2026, 7, 1, tzinfo=datetime.timezone.utc)])
def test_apply_cutoff(preserve_since, explicit_since):
    from crawlme.goals.enhancer import EnhancedGoal, apply_enhancement

    goal = Goal(prompt="find events", since=explicit_since, max_pages=17, recall=True)
    before = goal.model_dump()
    inferred = datetime.datetime(2026, 6, 1, tzinfo=datetime.timezone.utc)
    enhanced = EnhancedGoal(
        statement="Find upcoming events",
        keywords=["events"],
        since=inferred,
        extraction_spec={"fields": {"date": "event date"}},
        time_policy="event occurrence",
    )
    apply_enhancement(goal, enhanced, preserve_since=preserve_since)
    expected = before | {
        "goal_statement": enhanced.statement,
        "keywords": enhanced.keywords,
        "since": explicit_since if preserve_since else inferred,
        "extraction_spec": enhanced.extraction_spec,
        "time_policy": enhanced.time_policy,
    }
    assert goal.model_dump() == expected
