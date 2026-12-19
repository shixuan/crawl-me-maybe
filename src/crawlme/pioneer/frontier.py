"""Own queued and unranked candidates, domain gates and checkpoints."""

from __future__ import annotations

import asyncio
import datetime
import logging
from collections.abc import Callable
from typing import Any

from pydantic import BaseModel, Field

from crawlme.checkpoint import Checkpointable
from crawlme.config import DEFAULTS
from crawlme.pioneer.buffer import Buffer, RoundRobinBuffer
from crawlme.pioneer.models import Candidate, FrontierItem, FrontierItemStatus
from crawlme.pioneer.prefilter import PreFilterContext
from crawlme.pioneer.queue import Gate, GateFn, PriorityQueue
from crawlme.util import notify
from crawlme.util.ids import _new_id

logger = logging.getLogger(__name__)


def _utcnow() -> datetime.datetime:
    return datetime.datetime.now(datetime.timezone.utc)


class FrontierSnapshot(BaseModel):
    snapshot_id: str = Field(default_factory=_new_id)
    task_id: str = ""
    # Opaque queue state serialized by the ordering implementation.
    ordering: dict[str, Any] = Field(default_factory=dict[str, Any])
    # Pending unranked candidates included in checkpoints.
    waiting: dict[str, Any] = Field(default_factory=dict[str, Any])
    # The shape checkpoints were written in before `ordering` existed.
    # Read on restore so an older checkpoint still resumes; no longer
    # written.
    heap: list[FrontierItem] = Field(default_factory=list)
    pending: list[FrontierItem] = Field(default_factory=list)
    visited: set[str] = Field(default_factory=set)
    retired: set[str] = Field(default_factory=set)
    ranking: list[Candidate] = Field(default_factory=list)
    reserved: dict[str, set[str]] = Field(default_factory=dict)
    budgets: dict[str, Any] = Field(default_factory=dict[str, Any])
    counters: dict[str, Any] = Field(default_factory=dict[str, Any])
    created_at: datetime.datetime = Field(default_factory=_utcnow)


class Frontier(Checkpointable):
    """Own both candidate queues, deduplication, domain gates and snapshots."""

    def __init__(
        self,
        domain_budget: int = DEFAULTS.domain_budget,
        aging_window: float = 600.0,
        age_factor: float = 1.0,
        source: PriorityQueue | None = None,
        buffer: Buffer | None = None,
        allowed_domains: set[str] | None = None,
    ) -> None:
        # Zero disables the per-domain page ceiling.
        self._domain_budget = domain_budget
        self._allowed_domains = allowed_domains
        # Use the buffer contract independently of its scheduling strategy.
        self._waiting: Buffer = buffer if buffer is not None else RoundRobinBuffer()
        # Candidates out being scored: in neither half, still work.
        self._ranking: dict[str, Candidate] = {}
        # Count domain refusals separately from natural frontier exhaustion.
        self._blocked_by_domain_budget = 0
        self._lock = asyncio.Lock()
        self._source: PriorityQueue = source or PriorityQueue(
            aging_window=aging_window,
            age_factor=age_factor,
        )
        # Retired seeds cannot add further work.
        self._retired: set[str] = set()
        self._visited: set[str] = set()
        self._domain_counters: dict[str, int] = {}
        self._reserved: dict[str, set[str]] = {}
        self._global_counter: int = 0

    @property
    def blocked_by_domain_budget(self) -> int:
        return self._blocked_by_domain_budget

    @notify
    def retire(self, seed_url_key: str) -> None:
        """Drop a seed's queued work and refuse new work; in-flight tasks continue."""
        self._retired.add(seed_url_key)
        self._waiting.retire(seed_url_key)
        self._source.discard_seed(seed_url_key)

    def is_retired(self, seed_url_key: str) -> bool:
        return seed_url_key in self._retired

    # the unscored half ------------------------------------------------

    @notify
    async def push_candidates(self, candidates: list[Candidate]) -> None:
        """Buffer candidates that have not been visited, queued or retired."""
        fresh = [c for c in candidates if not self.has_seen(c.url.url_key)]
        await self._waiting.add(fresh)

    @notify
    async def take_for_ranking(self, n: int) -> list[Candidate]:
        """Take a batch from the buffer and account for ranking in progress."""
        batch = list(await self._waiting.drain(n))
        self._ranking.update((c.candidate_id, c) for c in batch)
        return batch

    @notify
    def finish_ranking(self, batch: list[Candidate]) -> None:
        """Release the completed batch's ownership and parent contexts."""
        for c in batch:
            self._ranking.pop(c.candidate_id, None)

    @notify
    async def return_for_ranking(self, batch: list[Candidate]) -> None:
        fresh = [c for c in batch if not self.contains(c.url.url_key)]
        await self._waiting.return_batch(fresh)

    def context_keys(self) -> set[str]:
        return self._waiting.context_keys() | {c.source_url_key for c in self._ranking.values() if c.source_url_key}

    @property
    def scoring(self) -> int:
        return len(self._ranking)

    @property
    def cooling(self) -> int:
        """Scored items waiting out a cooldown rather than a decision."""
        return self._source.cooling

    async def wait_for_ranking(self, interrupted: Callable[[], bool]) -> None:
        """Wait for a ready batch or a change in the scheduler's lifecycle."""
        await self._waiting.wait_until(lambda: self._waiting.ready(self.size == 0) or interrupted())

    async def wake_ranker(self) -> None:
        """Recheck readiness after a scheduling or lifecycle change."""
        await self._waiting.wake()

    @property
    def waiting_size(self) -> int:
        return int(self._waiting.size)

    # the scored half ---------------------------------------------------

    @notify
    async def push_batch(self, items: list[FrontierItem]) -> None:
        async with self._lock:
            # Candidates leave the buffer before ranking; dedup against visited and queued items here.
            fresh = [i for i in items if i.seed_url_key not in self._retired and not self.contains(i.url_key)]
            await self._source.add(fresh)

    def has_seen(self, url_key: str) -> bool:
        """Include visited or queued URLs and the buffer's persistent deduplication history."""
        return self.contains(url_key) or self._waiting.has_seen(url_key)

    @notify
    async def pop_next(
        self,
        now: datetime.datetime | None = None,
        next_allowed: Callable[[str], datetime.datetime] | None = None,
        global_budget: int | None = None,
    ) -> FrontierItem | None:
        """Return the highest-priority item that may be fetched right now."""
        now = now or _utcnow()
        async with self._lock:
            item = await self._source.take(now, self._gate(next_allowed, global_budget))
            if item is not None:
                self.reserve(item)
            return item

    def reserve(self, item: FrontierItem) -> None:
        """Count a dispatched or resumed URL once until its outcome is known."""
        if self._domain_budget > 0 and item.url_key not in self._visited:
            self._reserved.setdefault(item.reg_domain, set()).add(item.url_key)

    def _gate(
        self,
        next_allowed: Callable[[str], datetime.datetime] | None,
        global_budget: int | None,
    ) -> GateFn:
        """Decide one item's fate, knowing nothing about the ordering.

        The source calls this while scanning, because only it knows what
        comes next, and only the shell knows about delays and budgets.
        """

        def gate(item: FrontierItem, now: datetime.datetime) -> Gate:
            if item.seed_url_key and item.seed_url_key in self._retired:
                return Gate.DROP
            if item.next_available_at > now:
                return Gate.DEFER
            if next_allowed is not None:
                allowed_at = next_allowed(item.reg_domain)
                if allowed_at > now:
                    item.next_available_at = allowed_at
                    return Gate.DEFER
            if self.domain_exhausted(item.reg_domain):
                logger.warning(
                    "frontier.domain_budget domain=%s used=%d/%d",
                    item.reg_domain,
                    self._domain_counters.get(item.reg_domain, 0),
                    self._domain_budget,
                )
                self._blocked_by_domain_budget += 1
                return Gate.DROP
            if global_budget is not None and global_budget > 0 and self._global_counter >= global_budget:
                return Gate.STOP
            if self._domain_budget > 0:
                used = self._domain_counters.get(item.reg_domain, 0)
                if used + len(self._reserved.get(item.reg_domain, ())) >= self._domain_budget:
                    return Gate.DEFER
            return Gate.TAKE

        return gate

    @notify
    async def record_outcome(self, item: FrontierItem, status: FrontierItemStatus) -> None:
        async with self._lock:
            reserved = self._reserved.get(item.reg_domain)
            if reserved is not None:
                reserved.discard(item.url_key)
                if not reserved:
                    del self._reserved[item.reg_domain]
            if item.url_key in self._visited:
                return
            item.status = status
            self._visited.add(item.url_key)
            self._source.discard(item.url_key)
            if status == "COMPLETED":
                self._domain_counters[item.reg_domain] = self._domain_counters.get(item.reg_domain, 0) + 1
                self._global_counter += 1

    async def mark_visited(self, url_key: str) -> None:
        async with self._lock:
            self._visited.add(url_key)

    def contains(self, url_key: str) -> bool:
        """Include visited, queued, cooling and fetching URLs, but not unranked history."""
        return url_key in self._visited or self._source.contains(url_key)

    def domain_exhausted(self, domain: str) -> bool:
        """Only completed pages spend the domain budget; zero disables the limit."""
        return self._domain_budget > 0 and self._domain_counters.get(domain, 0) >= self._domain_budget

    def get_prefilter_context(
        self,
        *,
        allow_fetch: Callable[[str], bool] | None = None,
    ) -> PreFilterContext:
        """Snapshot deduplication state and expose the current domain budget policy."""
        return PreFilterContext(
            visited=self._visited.copy(),
            frontier_keys=self._source.keys(),
            domain_exhausted=self.domain_exhausted,
            allow_fetch=allow_fetch,
            allowed_domains=self._allowed_domains,
        )

    @property
    def size(self) -> int:
        return self._source.size

    def dump(self) -> dict[str, Any]:
        """Serialize queues and frontier state through their dump methods."""
        return FrontierSnapshot(
            ordering=self._source.dump(),
            waiting=self._waiting.dump(),
            visited=self._visited.copy(),
            reserved=self._reserved,
            budgets={"domain": dict(self._domain_counters), "global": self._global_counter},
            retired=self._retired.copy(),
            ranking=list(self._ranking.values()),
        ).model_dump(mode="json")

    @notify
    def restore(self, state: dict[str, Any]) -> None:
        snap = FrontierSnapshot.model_validate(state)
        self._visited = snap.visited.copy()
        self._reserved = snap.reserved
        self._domain_counters = dict(snap.budgets.get("domain", {}))
        self._global_counter = snap.budgets.get("global", 0)
        self._retired = snap.retired.copy()
        self._ranking.clear()
        ordering = snap.ordering or {
            # Checkpoints predating the ordering-owned snapshot.
            "heap": [i.model_dump(mode="json") for i in snap.heap],
            "pending": [i.model_dump(mode="json") for i in snap.pending],
            "seq": snap.counters.get("seq", 0),
        }
        self._source.restore(ordering)
        for key in self._visited:
            self._source.discard(key)
        for seed in self._retired:
            self._source.discard_seed(seed)
        waiting = dict(snap.waiting)
        candidates = snap.ranking + [Candidate.model_validate(c) for c in waiting.get("candidates", [])]
        keys = self._visited | self._source.keys()
        restored = []
        for candidate in candidates:
            key = candidate.url.url_key
            if key not in keys and candidate.seed_url_key not in self._retired:
                restored.append(candidate.model_dump(mode="json"))
                keys.add(key)
        waiting.update(candidates=restored, retired=sorted(self._retired))
        self._waiting.restore(waiting)
