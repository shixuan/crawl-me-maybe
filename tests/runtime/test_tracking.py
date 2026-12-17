from __future__ import annotations

import pytest

from crawlme.analysis import AnalysisResult, AnalyzerFeedback, ResultItem
from crawlme.digest import Page
from crawlme.discovery import Harvest
from crawlme.goals import Goal
from crawlme.pioneer import Candidate, FrontierItem
from crawlme.platforms import PageProblem
from crawlme.runtime import Limits, Progress, RunState, Stats, Tracker, why_retire
from crawlme.urls import URL


def _tracking():
    return Tracker(RunState(limits=Limits(), progress=Progress(), stats=Stats()))


def test_items_do_not_inflate_pages():
    tracking = _tracking()
    result = AnalysisResult(
        url_key="p",
        classification="RELEVANT",
        relevance_score=0.9,
        feedback=AnalyzerFeedback(url="https://example.com/p"),
        items=[ResultItem(summary="A"), ResultItem(summary="B")],
    )
    tracking.analysis(result)
    assert tracking.state.progress.relevant_found == 1
    assert tracking.state.stats.items_found == 2
    assert tracking.state.stats.analyses_by_class == {"RELEVANT": 1}


def test_feedback_isolated():
    tracking = _tracking()
    tracking.record_page_context("parent", {"title": "before"})
    tracking.record_page_context("other", {"title": "unrelated"})
    batch = [
        Candidate(
            url=URL(raw="https://example.com/p", canonical="https://example.com/p", url_key="p"),
            source_url_key="parent",
        )
    ]
    _, contexts = tracking.feedback(Goal(prompt="test"), batch)
    tracking.record_page_context("parent", {"title": "after"})
    assert contexts == {"parent": {"title": "before"}}
    contexts["parent"]["title"] = "local"
    assert tracking.state.page_contexts["parent"]["title"] == "after"


def test_reset_uses_current_state():
    tracking = _tracking()
    old_progress = tracking.state.progress
    tracking.state.reset(goal=Goal(prompt="test"))
    tracking.analysis(AnalysisResult(url_key="p", relevance_score=0.9))
    assert tracking.state.progress.relevant_found == 1
    assert old_progress.relevant_found == 0


def test_login_refusal_platform_survives_restore():
    tracking = _tracking()
    url = URL(raw="https://instagram.com/p", canonical="https://instagram.com/p", url_key="p")
    tracking.state.pages.open("p", url.canonical, "seed")
    tracking.discovered(
        Page(url=url, url_key="p"),
        FrontierItem(url=url, url_key="p", seed_url_key="seed"),
        Harvest([], PageProblem.LOGIN_REQUIRED, platform="instagram"),
    )
    saved = tracking.state.dump()
    restored = _tracking().state
    restored.restore(saved)
    assert restored.progress.refused_platform == "instagram"

    del saved["progress"]["refused_platform"]
    restored.restore(saved)
    assert restored.progress.refused_by == "login_required"
    assert restored.progress.refused_platform == ""


def test_late_analysis_joins_run_state():
    tracking = _tracking()
    state = tracking.state
    url = URL(raw="https://example.com/p", canonical="https://example.com/p", url_key="p")
    page = Page(url=url, url_key="p")
    item = FrontierItem(url=url, url_key="p", seed_url_key="seed")
    state.pages.open("p", url.canonical, "seed")
    assert tracking.discovered(page, item, Harvest([])) is None

    # A later sink result needs only page identity, not a surviving per-page container.
    result = AnalysisResult(
        url_key="p", classification="RELEVANT", relevance_score=0.9, feedback=AnalyzerFeedback(url=url.canonical)
    )
    assert tracking.analysis(result) == "seed"
    assert state.seeds["seed"].funnel.relevant == 1
    assert list(state.seeds["seed"].window) == [True]
    assert tracking.vote("p") is None
    assert state.progress.relevant_found == 1


def test_trackers_share_one_state():
    first = _tracking()
    second = Tracker(first.state)
    first.record_page_context("p", {"title": "shared"})
    candidate = Candidate(
        url=URL(raw="https://example.com/p", canonical="https://example.com/p", url_key="p"), source_url_key="p"
    )
    _, contexts = second.feedback(Goal(prompt="test"), [candidate])
    assert contexts == {"p": {"title": "shared"}}


@pytest.mark.parametrize(
    ("window", "stale", "why"),
    [
        ([False] * 20, 0, "nothing in its last 20 pages"),
        ([True] * 2 + [False] * 18, 0, None),  # two hits is enough to keep it
        ([False] * 19, 0, None),  # a window that is not full yet says nothing
        ([], 5, "5 pages in a row older than the window"),
        ([], 4, None),
    ],
)
def test_why_retire(window, stale, why):
    assert why_retire(window, stale) == why


def test_a_full_window_of_hits_keeps_it():
    assert why_retire([True] * 20, 0) is None
