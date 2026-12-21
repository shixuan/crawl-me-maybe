"""Tests for the Analyzer with a stub LLM client.

The analyzer depends only on the chat(prompt, system=..., ...)
interface, so the client is faked with a scripted responder.
"""

from __future__ import annotations

import datetime

import pytest

from crawlme.analysis import AnalysisError, Analyzer
from crawlme.analysis.models import Evidence
from crawlme.analysis.validator import _parse_extracted, validate_analysis
from crawlme.digest import Page
from crawlme.errors import Kind
from crawlme.goals import Goal
from crawlme.llm import LLMResponse, RemoteError, TokenBudgetError
from crawlme.prompts import analysis_input
from crawlme.urls import URL


class _StubClient:
    def __init__(self, script: list) -> None:
        self._script = list(script)
        self.calls: list[dict] = []

    async def chat(self, prompt: str, *, system: str = "", max_tokens: int = 512, json_mode: bool = False):
        self.calls.append({"prompt": prompt, "system": system, "json_mode": json_mode})
        item = self._script.pop(0)
        if isinstance(item, BaseException):
            raise item
        return item


def _resp(content: str) -> LLMResponse:
    return LLMResponse(content=content, input_tokens=300, output_tokens=60, model="stub")


def _goal() -> Goal:
    goal = Goal(prompt="find rust compiler internals posts")
    goal.goal_statement = "Find Rust compiler internals posts"
    return goal


def _page(text: str = "The Rust compiler borrow checker explained in detail.") -> Page:
    return Page(
        page_id="p1",
        url_key="k1",
        url=URL(
            raw="https://example.com/rust",
            canonical="https://example.com/rust",
            url_key="k1",
            reg_domain="example.com",
        ),
        title="Borrow Checker Deep Dive",
        plain_text=text,
    )


def _valid_json() -> str:
    return (
        '{"classification": "RELEVANT", "relevance_score": 0.9, '
        '"summary": "Explains the borrow checker.", "tags": ["rust", "compiler"], '
        '"topics": ["borrow checking"], "entities": ["rustc"]}'
    )


def _analyzer(client: _StubClient) -> Analyzer:
    return Analyzer(client)


# -- happy path ---------------------------------------------------------


@pytest.mark.asyncio
async def test_full_result():
    client = _StubClient([_resp(_valid_json())])
    result = await _analyzer(client).analyze(_page(), _goal())
    assert result is not None
    assert result.classification == "RELEVANT"
    assert result.relevance_score == pytest.approx(0.9)
    assert result.summary == "Explains the borrow checker."
    assert result.tags == ["rust", "compiler"]
    assert result.model == "stub"
    assert result.tokens_used == 360
    assert result.page_id == "p1"
    assert result.url_key == "k1"
    assert result.goal_id
    # Feedback carries the scheduler-facing signals.
    fb = result.feedback
    assert fb.classification == "RELEVANT"
    assert fb.domain == "example.com"
    # Page identity rides along so the feedback signals can build the
    # ranker's "seen so far" history without the Page itself.
    assert fb.url == "https://example.com/rust"
    assert fb.title == "Borrow Checker Deep Dive"


@pytest.mark.asyncio
async def test_char_cap():
    """The settings knob dials the page-text cap (the benchmark's C arm)."""
    long_text = "word " * 4000
    client = _StubClient([_resp(_valid_json())])
    analyzer = Analyzer(client, max_page_chars=200)
    await analyzer.analyze(_page(long_text), _goal())
    prompt = client.calls[0]["prompt"]
    assert len(prompt) < 400  # 200-char cap plus headers


@pytest.mark.asyncio
async def test_empty_skipped():
    client = _StubClient([])
    result = await _analyzer(client).analyze(_page(""), _goal())
    assert result is None
    assert client.calls == []


# -- parsing tolerance --------------------------------------------------


@pytest.mark.asyncio
async def test_prose_json():
    content = "Sure:\n" + _valid_json() + "\nDone."
    client = _StubClient([_resp(content)])
    result = await _analyzer(client).analyze(_page(), _goal())
    assert result is not None
    assert result.classification == "RELEVANT"


@pytest.mark.parametrize(
    ("content", "classification", "relevance"),
    [
        # A label outside the vocabulary degrades rather than guesses.
        ('{"classification": "totally-relevant", "relevance_score": 0.5}', "UNKNOWN", 0.5),
        ('{"classification": "IRRELEVANT", "relevance_score": 1.7}', "IRRELEVANT", 1.0),
        # True is not a score, however happily JSON carries it.
        ('{"classification": "IRRELEVANT", "relevance_score": true}', "IRRELEVANT", 0.0),
    ],
)
@pytest.mark.asyncio
async def test_field_coercion(content, classification, relevance):
    result = await _analyzer(_StubClient([_resp(content)])).analyze(_page(), _goal())
    assert result is not None
    assert result.classification == classification
    assert result.relevance_score == relevance


@pytest.mark.asyncio
async def test_missing_fields():
    content = "{}"
    client = _StubClient([_resp(content)])
    result = await _analyzer(client).analyze(_page(), _goal())
    assert result is not None
    assert result.classification == "UNKNOWN"
    assert result.summary == ""
    assert result.tags == []


# -- failure and retry policy --------------------------------------------


# -- construction -------------------------------------------------------


# extraction ------------------------------------------------------------

_OFFER_PAGE = "Free sago topping for members at Union Square, until August 31 2026. Come by."


def _spec_goal() -> Goal:
    goal = _goal()
    goal.extraction_spec = {"fields": {"offer": "what is given away", "deadline": "when it ends"}}
    return goal


def _extract_json(body: str) -> str:
    return _valid_json()[:-1] + ', "extracted": ' + body + "}"


async def test_field_evidence():
    client = _StubClient(
        [
            _resp(
                _extract_json(
                    '{"offer": {"value": "free sago topping", "evidence": "Free sago topping for members"}, '
                    '"deadline": {"value": "2026-08-31", "evidence": "until August 31 2026"}}'
                )
            )
        ]
    )
    result = await _analyzer(client).analyze(_page(_OFFER_PAGE), _spec_goal())
    assert result is not None
    assert result.extracted["offer"].value == "free sago topping"
    assert result.extracted["deadline"].evidence == "until August 31 2026"


async def test_no_evidence():
    """The check is what separates acting on a result from trusting it."""
    client = _StubClient(
        [_resp(_extract_json('{"deadline": {"value": "2026-09-30", "evidence": "offer ends Sept 30"}}'))]
    )
    result = await _analyzer(client).analyze(_page(_OFFER_PAGE), _spec_goal())
    assert result is not None
    assert result.extracted == {}


async def test_field_unstated():
    """Omission is the correct answer, and must not become a guess."""
    client = _StubClient(
        [_resp(_extract_json('{"offer": {"value": "free sago topping", "evidence": "Free sago topping for members"}}'))]
    )
    result = await _analyzer(client).analyze(_page(_OFFER_PAGE), _spec_goal())
    assert result is not None
    assert set(result.extracted) == {"offer"}


async def test_field_offspec():
    client = _StubClient([_resp(_extract_json('{"phone": {"value": "555", "evidence": "Come by"}}'))])
    result = await _analyzer(client).analyze(_page(_OFFER_PAGE), _spec_goal())
    assert result is not None
    assert result.extracted == {}


async def test_evidence_case():
    client = _StubClient([_resp(_extract_json('{"offer": {"value": "sago", "evidence": "FREE SAGO   TOPPING"}}'))])
    result = await _analyzer(client).analyze(_page(_OFFER_PAGE), _spec_goal())
    assert result is not None
    assert "offer" in result.extracted


async def test_no_spec_quiet():
    """Goals without requested fields still require evidence for result items."""
    client = _StubClient([_resp(_valid_json())])
    result = await _analyzer(client).analyze(_page(), _goal())
    assert result is not None
    assert result.extracted == {}
    assert "## Extract" not in client.calls[0]["prompt"]
    assert '"extracted"' not in client.calls[0]["system"]


async def test_spec_version():
    """Different field lists change spec_version without changing prompt-derived goal identity."""
    client = _StubClient([_resp(_valid_json()), _resp(_valid_json())])
    analyzer = _analyzer(client)
    first = await analyzer.analyze(_page(_OFFER_PAGE), _spec_goal())

    other = _spec_goal()
    other.extraction_spec = {"fields": {"offer": "what is given away"}}
    second = await analyzer.analyze(_page(_OFFER_PAGE), other)

    assert first is not None and second is not None
    assert first.goal_id == second.goal_id, "same prompt is still the same goal"
    assert first.spec_version != second.spec_version
    assert first.spec_version and second.spec_version


async def test_spec_reworded():
    """The description steers the extraction, so it counts as identity."""
    client = _StubClient([_resp(_valid_json()), _resp(_valid_json())])
    analyzer = _analyzer(client)
    a = await analyzer.analyze(_page(_OFFER_PAGE), _spec_goal())
    reworded = _spec_goal()
    reworded.extraction_spec = {"fields": {"offer": "the giveaway", "deadline": "when it ends"}}
    b = await analyzer.analyze(_page(_OFFER_PAGE), reworded)
    assert a is not None and b is not None
    assert a.spec_version != b.spec_version


@pytest.mark.parametrize(("value", "quote"), [("no", "No purchase required."), ("否", "无需购买。")])
def test_explicit_negative_field(value, quote):
    goal = Goal(prompt="p", extraction_spec={"fields": {"purchase_required": "whether purchase is required"}})
    data = {"extracted": {"purchase_required": {"value": value, "evidence": quote}}}
    assert _parse_extracted(data, Evidence.from_page(_page(quote), 3000), goal)["purchase_required"].value == value


def test_null_field_is_omitted():
    goal = Goal(prompt="p", extraction_spec={"fields": {"limited_edition": "whether it is limited"}})
    text = "Only $5.80 all month!"
    data = {"extracted": {"limited_edition": {"value": None, "evidence": text}}}
    assert _parse_extracted(data, Evidence.from_page(_page(text), 3000), goal) == {}


def test_keeps_descriptive_field_value():
    goal = Goal(prompt="p", extraction_spec={"fields": {"variant": "which variant"}})
    page = _page("Now with a no-sugar option at every store.")

    kept = _parse_extracted(
        {"extracted": {"variant": {"value": "no-sugar option", "evidence": "a no-sugar option"}}},
        Evidence.from_page(page, 3000),
        goal,
    )

    assert kept["variant"].value == "no-sugar option"


def test_grouping_input():
    rule = "Group reports of the same incident."
    goal = Goal(prompt="news", extraction_spec={"fields": {}, "grouping": rule})
    prompt = analysis_input(goal, Evidence.from_page(_page("body"), 3000))
    assert rule in prompt
    assert "## Extract" not in prompt


def test_window_told() -> None:
    """It judges relevance against the statement, which is the user's
    wording and need not match the window being enforced."""
    goal = Goal(prompt="events this month")
    goal.since = datetime.datetime(2026, 8, 20, tzinfo=datetime.timezone.utc)
    prompt = analysis_input(goal, Evidence.from_page(_page("body"), 3000))
    assert "2026-08-20" in prompt


@pytest.mark.parametrize("evidence", ["Offer ends August 16, 2027.", "invented evidence", ""])
def test_dates_require_validated_evidence(evidence):
    text = "Offer ends August 16, 2027."
    goal = Goal(
        prompt="find offers",
        extraction_spec={
            "fields": {"deadline": "when the offer ends"},
            "time_field": {"name": "deadline", "kind": "until"},
        },
    )
    result = validate_analysis(
        {
            "classification": "RELEVANT",
            "extracted": {"deadline": {"value": "August 16, 2027", "evidence": evidence}},
        },
        Evidence.from_page(_page(text), 3000),
        goal,
        model="stub",
        tokens_used=0,
    )
    assert result.starts_on is None
    if evidence == text:
        assert result.ends_on == datetime.date(2027, 8, 16)
        assert "deadline" in result.extracted
    else:
        assert result.ends_on is None
        assert result.extracted == {}


@pytest.mark.parametrize("policy", [None, "offer validity"])
def test_time_policy_is_independent_of_requested_fields(policy):
    text = "Offer ends August 16, 2027."
    goal = Goal(prompt="find offers", time_policy=policy)
    result = validate_analysis(
        {
            "classification": "RELEVANT",
            "time": {"status": "extracted", "ends_on": {"value": "2027-08-16", "evidence": text}},
        },
        Evidence.from_page(_page(text), 3000),
        goal,
        model="stub",
        tokens_used=0,
    )
    assert result.ends_on == (datetime.date(2027, 8, 16) if policy else None)
    assert result.extracted == {}


@pytest.mark.parametrize(
    "value,evidence",
    [
        ("August 16, 2027", "invented quote"),
        ("August 20, 2027", "Offer ends August 16, 2027."),
    ],
)
def test_time_requires_date_inside_source_evidence(value, evidence):
    with pytest.raises(AnalysisError):
        validate_analysis(
            {
                "classification": "RELEVANT",
                "time": {"status": "extracted", "ends_on": {"value": value, "evidence": evidence}},
            },
            Evidence.from_page(_page("Offer ends August 16, 2027."), 3000),
            Goal(prompt="offers", time_policy="offer validity"),
            model="stub",
            tokens_used=0,
        )


def test_inverted_time_window_rejected():
    text = "Starts August 20, 2027. Ends August 16, 2027."
    with pytest.raises(AnalysisError):
        validate_analysis(
            {
                "classification": "RELEVANT",
                "time": {
                    "status": "extracted",
                    "starts_on": {"value": "2027-08-20", "evidence": text},
                    "ends_on": {"value": "2027-08-16", "evidence": text},
                },
            },
            Evidence.from_page(_page(text), 3000),
            Goal(prompt="offers", time_policy="offer validity"),
            model="stub",
            tokens_used=0,
        )


@pytest.mark.parametrize(
    "value,evidence,endpoint,expected",
    [
        ("2026-09-27", "Valid September 25\u201327, 2026.", "ends_on", datetime.date(2026, 9, 27)),
        ("2026-09-25", "Valid September 25\u201327, 2026.", "starts_on", datetime.date(2026, 9, 25)),
        ("2026-11-22", "Valid from 11/19-11/22.", "ends_on", datetime.date(2026, 11, 22)),
        (
            "2026-10-31",
            "From \U0001d5e2\U0001d5f0\U0001d601. \U0001d7ed\u2013\U0001d7ef\U0001d7ed.",
            "ends_on",
            datetime.date(2026, 10, 31),
        ),
    ],
)
def test_time_range_evidence(value, evidence, endpoint, expected):
    page = _page(evidence)
    page.published_at = datetime.datetime(2026, 9, 24, tzinfo=datetime.timezone.utc)
    result = validate_analysis(
        {
            "classification": "RELEVANT",
            "time": {"status": "extracted", endpoint: {"value": value, "evidence": evidence}},
        },
        Evidence.from_page(page, 3000),
        Goal(prompt="offers", time_policy="offer validity"),
        model="stub",
        tokens_used=0,
    )
    assert getattr(result, endpoint) == expected


@pytest.mark.parametrize("value", ["September 26, 2026", "September 27, 2027", "October 27, 2026"])
def test_time_rejects_unsupported(value):
    evidence = "Valid September 25\u201327, 2026."
    with pytest.raises(AnalysisError):
        validate_analysis(
            {
                "classification": "RELEVANT",
                "time": {"status": "extracted", "ends_on": {"value": value, "evidence": evidence}},
            },
            Evidence.from_page(_page(evidence), 3000),
            Goal(prompt="offers", time_policy="offer validity"),
            model="stub",
            tokens_used=0,
        )


def _time_reply(evidence):
    import json

    return json.dumps(
        {
            "classification": "RELEVANT",
            "summary": "A one-day event.",
            "time": {
                "status": "extracted",
                "starts_on": {"value": "2027-05-12", "evidence": "May 12, 2027"},
                "ends_on": {"value": "2027-05-12", "evidence": evidence},
            },
        }
    )


@pytest.mark.asyncio
async def test_split_time_evidence():
    client = _StubClient([_resp(_time_reply(["One day only.", "May 12, 2027"]))])
    result = await _analyzer(client).analyze(
        _page("One day only.\nMay 12, 2027"), Goal(prompt="events", time_policy="event dates")
    )
    assert result.starts_on == result.ends_on == datetime.date(2027, 5, 12)
    assert len(client.calls) == 1


@pytest.mark.asyncio
async def test_time_correction():
    client = _StubClient(
        [
            _resp(_time_reply("One day only.")),
            _resp(_time_reply(["One day only.", "May 12, 2027"])),
        ]
    )
    result = await _analyzer(client).analyze(
        _page("One day only.\nMay 12, 2027"), Goal(prompt="events", time_policy="event dates")
    )
    assert result.ends_on == datetime.date(2027, 5, 12)
    assert result.tokens_used == 720
    assert "ends_on" in client.calls[1]["prompt"]
    assert "date" in client.calls[1]["prompt"]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "failure",
    [
        _resp(_time_reply(["Invented quote", "May 12, 2027"])),
        _resp("not json"),
        RemoteError("unavailable", kind=Kind.UNAVAILABLE),
        TokenBudgetError("exhausted"),
    ],
)
async def test_time_correction_fails(failure, caplog):
    client = _StubClient([_resp(_time_reply("One day only.")), failure])
    if isinstance(failure, Exception):
        with pytest.raises(type(failure)):
            await _analyzer(client).analyze(
                _page("One day only.\nMay 12, 2027"), Goal(prompt="events", time_policy="event dates")
            )
        assert len(client.calls) == 2
        return
    with pytest.raises(AnalysisError):
        await _analyzer(client).analyze(
            _page("One day only.\nMay 12, 2027"), Goal(prompt="events", time_policy="event dates")
        )
    assert len(client.calls) == 2
    assert "analysis.invalid" in caplog.text


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "time",
    [
        {"status": "not_stated", "reason": "No validity date is stated."},
        {"status": "ambiguous", "reason": "The date's role is unclear."},
        {"status": "extracted", "starts_on": {"value": "2027-05-12", "evidence": ["May 12, 2027"]}},
    ],
)
async def test_unknown_time_no_retry(time):
    import json

    client = _StubClient([_resp(json.dumps({"classification": "RELEVANT", "time": time}))])
    result = await _analyzer(client).analyze(_page("May 12, 2027"), Goal(prompt="events", time_policy="event dates"))
    assert result.ends_on is None
    assert len(client.calls) == 1


@pytest.mark.asyncio
async def test_correction_keeps_analysis():
    client = _StubClient(
        [
            _resp(_time_reply("One day only.")),
            _resp(
                '{"classification": "IRRELEVANT", "summary": "Changed", '
                '"time": {"status":"ambiguous","reason":"Date role unclear"}}'
            ),
        ]
    )
    result = await _analyzer(client).analyze(
        _page("One day only.\nMay 12, 2027"), Goal(prompt="events", time_policy="event dates")
    )
    assert result.classification == "RELEVANT"
    assert result.summary == "A one-day event."
    assert result.starts_on is None and result.ends_on is None
    assert result.tokens_used == 720


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "time",
    [
        None,
        {},
        {"status": "extracted"},
        {"status": "not_stated"},
        {"status": "ambiguous", "reason": "Unclear", "ends_on": {"value": "2027-05-12"}},
    ],
)
async def test_missing_time_corrected(time):
    import json

    item = {
        "summary": "Event",
        "evidence": ["May 12, 2027"],
        "extracted": {"deadline": {"value": "2027-05-12", "evidence": "May 12, 2027"}},
    }
    if time is not None:
        item["time"] = time
    client = _StubClient(
        [
            _resp(json.dumps({"classification": "RELEVANT", "items": [item]})),
            _resp(_time_reply("May 12, 2027")),
        ]
    )
    result = await _analyzer(client).analyze(_page("May 12, 2027"), Goal(prompt="events", time_policy="event dates"))
    assert result.items[0].ends_on == datetime.date(2027, 5, 12)
    assert result.structured_data["items"][0]["extracted"] == item["extracted"]
    assert len(client.calls) == 2


@pytest.mark.asyncio
@pytest.mark.parametrize("truncated", [False, True])
async def test_missing_time_fails(truncated):
    correction = LLMResponse(
        content=_time_reply("May 12, 2027") if truncated else '{"time": {}}',
        input_tokens=300,
        output_tokens=60,
        model="stub",
        truncated=truncated,
    )
    client = _StubClient([_resp('{"classification": "RELEVANT"}'), correction])
    with pytest.raises(AnalysisError) as error:
        await _analyzer(client).analyze(_page("May 12, 2027"), Goal(prompt="events", time_policy="event dates"))
    assert error.value.code == "invalid_dates"
    assert len(client.calls) == 2


@pytest.mark.parametrize(
    ("value", "reason"),
    [
        (None, "missing evidence"),
        ("text", "expected an evidence array"),
        ([], "empty evidence array"),
        ([" "], "quote 1 must be a nonempty string"),
        (["Rust", "missing phrase"], "quote 2 not found in page content"),
    ],
)
def test_evidence_diagnostics(value, reason, caplog):
    items = [{"summary": "First", "evidence": ["Rust"]}, {"summary": "Second", "evidence": value}]
    with pytest.raises(AnalysisError) as error:
        validate_analysis(
            {"classification": "RELEVANT", "items": items},
            Evidence.from_page(_page(), 3000),
            _goal(),
            model="stub",
            tokens_used=0,
        )
    assert error.value.code == "unsupported_evidence"
    assert str(error.value) == f"item 2: {reason}"
    record = caplog.records[-1]
    assert record.file_only
    assert f"url_key=k1 item=2 reason={reason}" in record.getMessage()
    if isinstance(value, list) and value:
        assert repr(value[-1]) in record.getMessage()


def test_cited_evidence():
    from crawlme.digest.models import PageSource

    page = _page().model_copy(
        update={
            "sources": [
                PageSource(url="https://example.org/a", text="Part one"),
                PageSource(url="https://example.org/b", text="Part two"),
            ]
        }
    )
    item = {"summary": "Parts", "sources": ["2", "1"], "evidence": ["Part one"]}
    data = {"classification": "RELEVANT", "items": [item]}
    with pytest.raises(AnalysisError, match="no quote supports source 2"):
        validate_analysis(data, Evidence.from_page(page, 3000), _goal(), model="stub", tokens_used=0)
    item["evidence"] = ["Part two Part one"]
    with pytest.raises(AnalysisError, match="quote 1 not found in cited sources"):
        validate_analysis(data, Evidence.from_page(page, 3000), _goal(), model="stub", tokens_used=0)
    item["evidence"] = ["PART  two", "Part one"]
    result = validate_analysis(data, Evidence.from_page(page, 3000), _goal(), model="stub", tokens_used=0)
    assert len(result.items) == 1
