"""The WIP cap and path-lock scheduler (D-2.9).

Two admissions rules protect the studio from itself, and both are enforced before a
ticket starts rather than discovered as a collision afterwards:

* **WIP review cap.** Human review is the bottleneck, so the scheduler refuses to
  start more tickets while the human's review queue is already at
  ``wip_review_cap`` (Brooks's law, made mechanical). Starting work faster than a
  human can read it just grows a queue of finished-but-unreviewed tables.
* **Path locks.** Two tickets whose ``allowed_paths`` overlap must not build at the
  same time: their diffs would race over the same files. Overlapping tickets wait
  for the running one to finish rather than being rejected.

``halt()`` is the emergency brake: it cancels active work and returns within the
``halt_budget_ms`` budget (DS-07's 250ms), never waiting on a slow task to notice.
"""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass, field

from studio_core.globs import overlaps


@dataclass(frozen=True, slots=True)
class QueuedTicket:
    """A ticket waiting to start, with the globs it may touch."""

    ticket_id: str
    path_globs: tuple[str, ...]
    depends_on: tuple[str, ...] = ()


@dataclass(slots=True)
class ScheduleReport:
    """What one scheduler run did: who started, who waited, and why."""

    started: list[str] = field(default_factory=list)
    completed: list[str] = field(default_factory=list)
    failed: list[str] = field(default_factory=list)
    deferred_wip_cap: list[str] = field(default_factory=list)
    deferred_path_lock: list[str] = field(default_factory=list)
    deferred_dependency: list[str] = field(default_factory=list)
    halted: bool = False


def _conflicts(a: Sequence[str], b: Sequence[str]) -> bool:
    return any(overlaps(ga, gb) for ga in a for gb in b)


class Scheduler:
    """Admits queued tickets under the WIP cap and the path locks."""

    def __init__(
        self,
        *,
        wip_cap: int,
        ready_for_human: Callable[[], Awaitable[int]],
        execute: Callable[[str], Awaitable[None]],
        max_parallel: int = 4,
        halt_budget_ms: int = 250,
        dependencies_ready: Callable[[str], Awaitable[bool]] | None = None,
    ) -> None:
        self.wip_cap = wip_cap
        self.ready_for_human = ready_for_human
        self.execute = execute
        self.max_parallel = max_parallel
        self.halt_budget_ms = halt_budget_ms
        self._dependencies_ready = dependencies_ready
        self._queue: list[QueuedTicket] = []
        self._active: dict[str, asyncio.Task[None]] = {}
        self._active_globs: dict[str, tuple[str, ...]] = {}
        self._completed_ids: set[str] = set()
        self._halted = False

    def enqueue(
        self,
        ticket_id: str,
        path_globs: Sequence[str],
        *,
        depends_on: Sequence[str] = (),
    ) -> None:
        self._queue.append(
            QueuedTicket(
                ticket_id=ticket_id,
                path_globs=tuple(path_globs),
                depends_on=tuple(depends_on),
            )
        )

    @property
    def active(self) -> tuple[str, ...]:
        return tuple(self._active)

    @property
    def pending(self) -> tuple[str, ...]:
        return tuple(t.ticket_id for t in self._queue)

    async def run(self) -> ScheduleReport:
        """Drain the queue until it is empty, blocked, or halted."""
        report = ScheduleReport()
        while True:
            if self._halted:
                report.halted = True
                break
            await self._pump(report)
            if not self._active:
                break
            done, _ = await asyncio.wait(
                set(self._active.values()), return_when=asyncio.FIRST_COMPLETED
            )
            for ticket_id, task in list(self._active.items()):
                if task in done:
                    self._active.pop(ticket_id)
                    self._active_globs.pop(ticket_id, None)
                    if task.cancelled():
                        report.halted = True
                    elif task.exception() is not None:
                        report.failed.append(ticket_id)
                    else:
                        report.completed.append(ticket_id)
                        self._completed_ids.add(ticket_id)
            if report.halted:
                break

        if self._halted:
            report.halted = True
            await self._cancel_active(report)
        elif self._queue:
            # Nothing is left to release the locks these tickets were waiting on.
            report.deferred_path_lock.extend(t.ticket_id for t in self._queue)
            del self._queue[:]
        return report

    async def _pump(self, report: ScheduleReport) -> None:
        while self._queue and not self._halted:
            if len(self._active) >= self.max_parallel:
                return
            if await self.ready_for_human() >= self.wip_cap:
                report.deferred_wip_cap.extend(t.ticket_id for t in self._queue)
                del self._queue[:]
                return
            admitted, blocked = await self._pick_admissible()
            if admitted is None:
                if not self._active:
                    blocked_ids = set(blocked)
                    report.deferred_dependency.extend(
                        t.ticket_id for t in self._queue if t.ticket_id in blocked_ids
                    )
                    report.deferred_path_lock.extend(
                        t.ticket_id for t in self._queue if t.ticket_id not in blocked_ids
                    )
                    del self._queue[:]
                # Otherwise a running ticket can still release a dependency or path
                # lock; wait for it rather than deferring permanently.
                return
            self._queue.remove(admitted)
            self._active_globs[admitted.ticket_id] = admitted.path_globs
            self._active[admitted.ticket_id] = asyncio.create_task(
                self._run_one(admitted.ticket_id)
            )
            report.started.append(admitted.ticket_id)

    async def _pick_admissible(self) -> tuple[QueuedTicket | None, list[str]]:
        blocked: list[str] = []
        for item in self._queue:
            if any(_conflicts(item.path_globs, globs) for globs in self._active_globs.values()):
                continue
            if not await self._dependencies_met(item.depends_on):
                blocked.append(item.ticket_id)
                continue
            return item, blocked
        return None, blocked

    async def _dependencies_met(self, dependencies: Sequence[str]) -> bool:
        for dependency in dependencies:
            if dependency in self._completed_ids:
                continue
            if dependency in self._active or any(
                queued.ticket_id == dependency for queued in self._queue
            ):
                return False
            if self._dependencies_ready is not None and not await self._dependencies_ready(
                dependency
            ):
                return False
        return True

    async def _run_one(self, ticket_id: str) -> None:
        await self.execute(ticket_id)

    async def halt(self) -> None:
        """Stop admitting and cancel active work within the halt budget."""
        self._halted = True
        await self._cancel_active(None)

    async def _cancel_active(self, report: ScheduleReport | None) -> None:
        tasks = list(self._active.values())
        for task in tasks:
            task.cancel()
        if tasks:
            await asyncio.wait(tasks, timeout=self.halt_budget_ms / 1000)
        for ticket_id in list(self._active):
            self._active.pop(ticket_id, None)
            self._active_globs.pop(ticket_id, None)
            if report is not None and ticket_id not in report.completed:
                report.failed.append(ticket_id)


__all__ = ["QueuedTicket", "ScheduleReport", "Scheduler"]
