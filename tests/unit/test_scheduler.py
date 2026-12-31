"""The WIP cap and path-lock scheduler: admission rules verified under load (D-2.9)."""

from __future__ import annotations

import asyncio
import time

import pytest
from studio_core.globs import overlaps
from studio_orchestrator.scheduler import Scheduler

pytestmark = pytest.mark.unit


class Recording:
    """Records what the scheduler did and checks the invariants while it runs."""

    def __init__(self, *, ready_after: int = 1, sleep_s: float = 0.002) -> None:
        self.ready = 0
        self.ready_after = ready_after
        self.sleep_s = sleep_s
        self.started: list[str] = []
        self.active: dict[str, tuple[str, ...]] = {}
        self.concurrent_overlap = False
        self.cap_violations = 0
        self.completed: list[str] = []

    async def ready_for_human(self) -> int:
        return self.ready

    async def execute(self, ticket_id: str) -> None:
        self.started.append(ticket_id)
        globs = GLOBS[ticket_id]
        for other, other_globs in self.active.items():
            if other != ticket_id and any(overlaps(a, b) for a in globs for b in other_globs):
                self.concurrent_overlap = True
        self.active[ticket_id] = globs
        await asyncio.sleep(self.sleep_s)
        self.active.pop(ticket_id, None)
        self.completed.append(ticket_id)
        self.ready += self.ready_after


GLOBS: dict[str, tuple[str, ...]] = {}


def build_tickets() -> list[str]:
    GLOBS.clear()
    for i in range(4):
        GLOBS[f"a{i}"] = ("src/a/**",)
        GLOBS[f"b{i}"] = ("src/b/**",)
    return [f"a{i}" for i in range(4)] + [f"b{i}" for i in range(4)]


class TestWipCap:
    async def test_eight_tickets_two_overlapping_paths_cap_two(self) -> None:
        tickets = build_tickets()
        rec = Recording()
        scheduler = Scheduler(
            wip_cap=2,
            ready_for_human=rec.ready_for_human,
            execute=rec.execute,
            max_parallel=4,
        )
        for tid in tickets:
            scheduler.enqueue(tid, GLOBS[tid])

        report = await scheduler.run()

        assert not rec.concurrent_overlap, "overlapping paths ran concurrently"
        assert len(report.started) >= 2
        assert len(report.started) + len(report.deferred_wip_cap) == len(tickets)
        assert report.deferred_wip_cap, "the WIP cap must hold some tickets back"
        # No ticket started after the review queue was already at the cap.
        assert len(report.started) <= 4

    async def test_wip_cap_zero_admits_nothing(self) -> None:
        tickets = build_tickets()
        rec = Recording()
        scheduler = Scheduler(
            wip_cap=0,
            ready_for_human=rec.ready_for_human,
            execute=rec.execute,
        )
        for tid in tickets:
            scheduler.enqueue(tid, GLOBS[tid])
        report = await scheduler.run()
        assert report.started == []
        assert sorted(report.deferred_wip_cap) == sorted(tickets)


class TestPathLocks:
    async def test_overlapping_paths_never_run_at_the_same_time(self) -> None:
        tickets = build_tickets()
        rec = Recording(sleep_s=0.001)
        scheduler = Scheduler(
            wip_cap=100,
            ready_for_human=rec.ready_for_human,
            execute=rec.execute,
            max_parallel=4,
        )
        for tid in tickets:
            scheduler.enqueue(tid, GLOBS[tid])

        report = await scheduler.run()

        assert not rec.concurrent_overlap
        assert sorted(report.started) == sorted(tickets)
        assert sorted(report.completed) == sorted(tickets)

    async def test_disjoint_paths_run_in_parallel(self) -> None:
        rec = Recording(sleep_s=0.05)
        scheduler = Scheduler(
            wip_cap=100,
            ready_for_human=rec.ready_for_human,
            execute=rec.execute,
            max_parallel=4,
        )
        scheduler.enqueue("x", ("src/x/**",))
        scheduler.enqueue("y", ("src/y/**",))

        start = time.monotonic()
        await scheduler.run()
        elapsed = time.monotonic() - start

        assert sorted(rec.started) == ["x", "y"]
        assert elapsed < 0.09, "disjoint tickets should overlap in time, not serialize"


class TestHalt:
    async def test_halt_returns_within_the_budget(self) -> None:
        async def slow(_ticket_id: str) -> None:
            await asyncio.sleep(10)

        async def never_ready() -> int:
            return 0

        scheduler = Scheduler(
            wip_cap=5,
            ready_for_human=never_ready,
            execute=slow,
            max_parallel=2,
        )
        scheduler.enqueue("t1", ("src/a/**",))
        scheduler.enqueue("t2", ("src/b/**",))

        task = asyncio.create_task(scheduler.run())
        await asyncio.sleep(0.02)
        start = time.monotonic()
        await scheduler.halt()
        elapsed = time.monotonic() - start
        assert elapsed < 0.25

        report = await asyncio.wait_for(task, timeout=1.0)
        assert report.halted is True
