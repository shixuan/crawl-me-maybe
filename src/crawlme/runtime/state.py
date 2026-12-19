"""Run-scoped execution progress and reporting state."""

from __future__ import annotations

import collections
import dataclasses
import datetime
from typing import Any

from crawlme.checkpoint import Checkpointable
from crawlme.config import DEFAULTS
from crawlme.digest import Page
from crawlme.goals import Goal
from crawlme.pioneer import FrontierItem
from crawlme.runtime.clock import RunClock
from crawlme.util import notify

# How many of a source's own analyzed pages its window keeps.
RELEVANCE_WINDOW = 20
_SEEN_SO_FAR = 5


@dataclasses.dataclass
class Funnel:
    """Per-seed counts at discovery, ranking, fetching and analysis stages."""

    discovered: int = 0
    scored: int = 0
    wanted: int = 0
    fetched: int = 0
    judged: int = 0
    relevant: int = 0

    def as_tuple(self) -> tuple[int, int, int, int, int, int]:
        return (self.relevant, self.judged, self.fetched, self.wanted, self.scored, self.discovered)


@dataclasses.dataclass
class SeedState:
    """One seed's funnel, and whether it is still worth reading."""

    # The address it was given as, kept here so the report can name a
    # seed without a second map from key to URL.
    url: str = ""
    funnel: Funnel = dataclasses.field(default_factory=Funnel)
    # Its own recent content pages, one bool each. Per seed because a
    # feed is productive per account and never as a whole.
    window: collections.deque[bool] = dataclasses.field(
        default_factory=lambda: collections.deque(maxlen=RELEVANCE_WINDOW)
    )
    stale: int = 0
    retired: str = ""
    # Pages of this listing already asked for, against _MAX_LISTING_PAGES.
    listing_pages: int = 0


@dataclasses.dataclass
class PageRecord:
    """Join a page seed, listing status and verdict as they arrive independently."""

    seed: str = ""
    listing: bool | None = None
    relevant: bool | None = None
    counted: bool = False

    def ready(self) -> bool:
        """Both halves in, and not counted yet."""
        return self.listing is not None and self.relevant is not None and not self.counted


class PageBook(Checkpointable):
    """The pages this run fetched, and the index from address to key.

    The index exists because the analyzer's feedback names a URL while
    everything else is keyed by url_key.
    """

    def __init__(self) -> None:
        self._by_key: dict[str, PageRecord] = {}
        self._key_of: dict[str, str] = {}

    def open(self, url_key: str, canonical: str, seed: str) -> PageRecord:
        """Start a record, before anything is known about the page."""
        self._key_of[canonical] = url_key
        rec = self._by_key.setdefault(url_key, PageRecord())
        rec.seed = seed
        return rec

    def of(self, url_key: str) -> PageRecord:
        return self._by_key.setdefault(url_key, PageRecord())

    def by_url(self, canonical: str) -> PageRecord | None:
        key = self._key_of.get(canonical, "")
        return self._by_key.get(key)

    def seed_of(self, url_key: str, default: str = "") -> str:
        rec = self._by_key.get(url_key)
        return rec.seed if rec and rec.seed else default

    def retain(self, keys: set[str]) -> None:
        self._by_key = {k: v for k, v in self._by_key.items() if k in keys}
        self._key_of = {url: k for url, k in self._key_of.items() if k in self._by_key}

    def __len__(self) -> int:
        return len(self._by_key)

    def dump(self) -> dict[str, Any]:
        return {"records": {k: dataclasses.asdict(v) for k, v in self._by_key.items()}, "urls": dict(self._key_of)}

    def restore(self, data: dict[str, Any]) -> None:
        self._by_key = {k: PageRecord(**v) for k, v in data["records"].items()}
        self._key_of = dict(data["urls"])

    def key_of(self, canonical: str, default: str = "") -> str:
        return self._key_of.get(canonical, default)


@dataclasses.dataclass(frozen=True)
class Limits:
    """Immutable run budgets and goal constraints."""

    max_pages: int = DEFAULTS.max_pages
    max_tokens: int = DEFAULTS.max_tokens
    max_relevant: int = DEFAULTS.max_relevant
    relevance_threshold: float = DEFAULTS.relevance_threshold
    # Diagnostic mode: nothing the ranker rejects is discarded, it ranks
    # last, and the page budget decides where to stop.
    recall: bool = DEFAULTS.recall
    # since=None leaves the time horizon dormant, which is every run that
    # does not ask for a window.
    since: datetime.datetime | None = None


@dataclasses.dataclass
class Progress:
    """Run counters read by stopping policies."""

    pages_fetched: int = 0
    in_flight: int = 0
    relevant_found: int = 0
    # The first failure that was about the run rather than one page.
    fatal_error: str = ""
    # Record the first run-wide platform refusal.
    refused_by: str = ""
    # A platform that changed shape answers every listing and holds
    # nothing, which is not the same as a quiet week.
    listings_seen: int = 0
    listings_empty: int = 0
    refused_platform: str = ""


# Statistics are small enough to live with run state for now.
# They may move to a separate module as their scope grows.
@dataclasses.dataclass
class Stats:
    """Reporting state that stopping policies do not read."""

    links_discovered: int = 0
    candidates_ranked: int = 0
    fetch_errors: int = 0
    analyses_by_class: dict[str, int] = dataclasses.field(default_factory=dict)
    items_found: int = 0
    # Count page problems separately from relevance judgments.
    not_content: dict[str, int] = dataclasses.field(default_factory=dict)
    # URLs robots.txt refused. Reported because a run that found nothing
    # because it was not allowed to look is not a quiet week.
    robots_blocked: int = 0
    # Listings read from markup alone. They look like a normal read and
    # carry content weeks older than the account has.
    listings_stale: int = 0

    def reset(self) -> None:
        """Zero every field in place, so stage references stay valid."""
        self.links_discovered = 0
        self.candidates_ranked = 0
        self.fetch_errors = 0
        self.analyses_by_class = {}
        self.items_found = 0
        self.not_content = {}
        self.robots_blocked = 0
        self.listings_stale = 0


@dataclasses.dataclass
class PageState:
    item: FrontierItem
    page: Page | None = None
    status_code: int = 0
    response_size: int = 0
    # The initial analysis was handled or skipped. Retries belong to AnalysisWorker.
    analysis_processed: bool = False
    discovery_recorded: bool = False
    pagination_processed: bool = False


@dataclasses.dataclass
class RunState(Checkpointable):
    """Run data shared by the engine, tracker and reporting; workers receive narrower inputs."""

    limits: Limits
    progress: Progress
    stats: Stats
    clock: RunClock = dataclasses.field(default_factory=RunClock)
    page_states: dict[str, PageState] = dataclasses.field(default_factory=dict)
    pages: PageBook = dataclasses.field(default_factory=PageBook)
    seeds: dict[str, SeedState] = dataclasses.field(default_factory=lambda: collections.defaultdict(SeedState))
    page_contexts: dict[str, dict[str, Any]] = dataclasses.field(default_factory=dict)
    relevant_pages: collections.deque[dict[str, Any]] = dataclasses.field(
        default_factory=lambda: collections.deque(maxlen=_SEEN_SO_FAR)
    )
    seeds_asked: int | None = None
    rejected_seeds: list[tuple[str, str]] = dataclasses.field(default_factory=list)
    proposed_seeds: dict[str, tuple[str, str]] = dataclasses.field(default_factory=dict)

    @notify
    def page_completed(self) -> None:
        self.progress.pages_fetched += 1

    @notify
    def work_started(self) -> None:
        self.progress.in_flight += 1

    @notify
    def work_finished(self) -> None:
        self.progress.in_flight -= 1

    @notify
    def analysis_completed(self, relevant: bool) -> None:
        if relevant:
            self.progress.relevant_found += 1

    @notify
    def listing_completed(self, *, empty: bool) -> None:
        self.progress.listings_seen += 1
        self.progress.listings_empty += empty

    @notify
    def record_refusal(self, reason: str, platform: str = "") -> None:
        if not self.progress.refused_by:
            self.progress.refused_by = reason
            self.progress.refused_platform = platform

    @notify
    def record_failure(self, error: BaseException) -> None:
        if not self.progress.fatal_error:
            self.progress.fatal_error = str(error) or type(error).__name__

    @notify
    def reset(self, *, goal: Goal) -> None:
        """Reset execution history while preserving prepared seeds and expansion metadata.

        Seed ingestion precedes run(), so source URLs and proposal details must
        survive startup. Recovery loads saved execution state after this initialization.
        """
        self.limits = Limits(
            max_pages=goal.max_pages,
            max_tokens=goal.max_tokens,
            max_relevant=goal.max_relevant,
            relevance_threshold=goal.relevance_threshold,
            recall=goal.recall,
            since=goal.since,
        )
        self.progress = Progress()
        self.stats.reset()
        self.page_states.clear()
        self.pages = PageBook()
        self.page_contexts.clear()
        self.relevant_pages.clear()
        self.seeds = collections.defaultdict(
            SeedState, {key: SeedState(url=seed.url) for key, seed in self.seeds.items() if seed.url}
        )

    def dump(self) -> dict[str, Any]:
        progress = dataclasses.asdict(self.progress)
        # The checkpoint key historically stores elapsed seconds.
        progress["started_at"] = self.clock.elapsed()
        progress["in_flight"] = 0
        page_states = []
        for state in self.page_states.values():
            entry = dataclasses.asdict(state)
            entry["item"] = state.item.model_dump(mode="json", exclude_none=True)
            if state.page is None:
                entry.pop("page")
            else:
                entry["page"] = state.page.model_dump(mode="json", exclude_none=True)
            page_states.append(entry)
        return {
            "page_states": page_states,
            "progress": progress,
            "stats": dataclasses.asdict(self.stats),
            "seeds": {k: {**dataclasses.asdict(v), "window": list(v.window)} for k, v in self.seeds.items()},
            "pages": self.pages.dump(),
            "contexts": self.page_contexts,
            "relevant": list(self.relevant_pages),
            "seeds_asked": self.seeds_asked,
            "rejected_seeds": self.rejected_seeds,
            "proposed_seeds": self.proposed_seeds,
        }

    @notify
    def restore(self, data: dict[str, Any]) -> None:
        page_states = []
        for raw in data["page_states"]:
            entry = dict(raw)
            entry["item"] = FrontierItem.model_validate(entry["item"])
            if "page" in entry:
                entry["page"] = Page.model_validate(entry["page"])
            page_states.append(PageState(**entry))
        self.page_states = {state.item.item_id: state for state in page_states}
        progress = dict(data["progress"])
        progress.pop("tokens_used", None)  # Older snapshots duplicated the budget total.
        self.clock.restore(progress.pop("started_at"))
        self.progress = Progress(**progress)
        self.progress.fatal_error = ""
        self.stats = Stats(**data["stats"])
        self.seeds.clear()
        for key, raw in data["seeds"].items():
            raw = dict(raw)
            raw["funnel"] = Funnel(**raw["funnel"])
            raw["window"] = collections.deque(raw["window"], maxlen=RELEVANCE_WINDOW)
            self.seeds[key] = SeedState(**raw)
        self.pages.restore(data["pages"])
        self.page_contexts = data["contexts"]
        self.relevant_pages.clear()
        self.relevant_pages.extend(data["relevant"])
        self.seeds_asked = data["seeds_asked"]
        self.rejected_seeds = data["rejected_seeds"]
        self.proposed_seeds = data["proposed_seeds"]
