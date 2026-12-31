"""Stacked-PR auto-splitter (D-4.5): ordered children and dependency locks."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator

import pytest
from sqlalchemy import select
from studio_db import Database, Repository, sqlite_memory
from studio_db.models import Ticket
from studio_employees.schemas import SpecContract
from studio_orchestrator.scheduler import Scheduler
from studio_orchestrator.splitter import plan_split, should_split, split_ticket
from studio_orchestrator.tickets import TicketService

pytestmark = pytest.mark.unit


def make_spec(*, estimated_loc: int = 900, split_required: bool = False) -> SpecContract:
    return SpecContract(
        goal="Add pagination across the pager and API",
        requirements=[
            {
                "id": f"R{i}",
                "text": f"Requirement {i}",
                "observable_check": f"test_r{i}",
            }
            for i in range(1, 5)
        ],
        allowed_paths=["src/**"],
        risk_lane="L1",
        risk_tier="medium",
        split_required=split_required,
        estimated_loc=estimated_loc,
        test_plan=["tests/acceptance/test_pager.py::test_paginate"],
    )


@pytest.fixture()
async def database() -> AsyncIterator[Database]:
    db = await sqlite_memory()
    yield db
    await db.close()


@pytest.fixture()
async def parent(database: Database) -> Ticket:
    async with database.session() as session:
        repo = Repository(name="demo", local_path="/tmp/demo", default_branch="main")
        session.add(repo)
        await session.flush()
        ticket = await TicketService(session).create(
            repo_id=repo.id,
            title="Add pagination",
            body="Support paging everywhere.",
            external_id="issue-42",
        )
        await session.commit()
        return ticket


async def test_large_ticket_splits_into_two_ordered_children(
    database: Database, parent: Ticket
) -> None:
    async with database.session() as session:
        row = await session.get(Ticket, parent.id)
        assert row is not None
        children = await split_ticket(session, row, make_spec(estimated_loc=900))
        await session.commit()

    assert [c.stack_index for c in children] == [1, 2]
    assert all(c.stack_total == 2 for c in children)
    assert all(c.parent_ticket_id == parent.id for c in children)
    assert children[0].title.endswith("(PR 1/2)")
    assert children[1].title.endswith("(PR 2/2)")
    assert "Stacked PR 1/2" in children[0].body
    assert "Stacked PR 2/2" in children[1].body
    assert children[0].depends_on_ticket_id is None
    assert children[1].depends_on_ticket_id == children[0].id
    assert children[0].id != children[1].id
    assert children[0].external_id == "issue-42:pr-1"
    assert children[1].external_id == "issue-42:pr-2"

    async with database.session() as session:
        rows = list(
            await session.scalars(
                select(Ticket)
                .where(Ticket.parent_ticket_id == parent.id)
                .order_by(Ticket.stack_index)
            )
        )
        assert [r.stack_index for r in rows] == [1, 2]


async def test_small_ticket_is_not_split(database: Database, parent: Ticket) -> None:
    small = make_spec(estimated_loc=120)
    assert should_split(small) is False
    async with database.session() as session:
        row = await session.get(Ticket, parent.id)
        assert row is not None
        assert plan_split(row, small) is None
        assert await split_ticket(session, row, small) == []


async def test_split_required_flag_still_splits(database: Database, parent: Ticket) -> None:
    spec = make_spec(estimated_loc=0, split_required=True)
    assert should_split(spec) is True
    async with database.session() as session:
        row = await session.get(Ticket, parent.id)
        assert row is not None
        children = await split_ticket(session, row, spec)
        await session.commit()
    assert len(children) == 2


async def test_splitting_twice_returns_the_same_stack(database: Database, parent: Ticket) -> None:
    async with database.session() as session:
        row = await session.get(Ticket, parent.id)
        assert row is not None
        first = await split_ticket(session, row, make_spec(estimated_loc=900))
        second = await split_ticket(session, row, make_spec(estimated_loc=900))
        await session.commit()
    assert [c.id for c in second] == [c.id for c in first]
    async with database.session() as session:
        assert (
            len(
                list(
                    await session.scalars(
                        select(Ticket).where(Ticket.parent_ticket_id == parent.id)
                    )
                )
            )
            == 2
        )


class Recorder:
    def __init__(self) -> None:
        self.events: list[str] = []
        self.ready = 0

    async def ready_for_human(self) -> int:
        return self.ready

    async def execute(self, ticket_id: str) -> None:
        self.events.append(f"start:{ticket_id}")
        await asyncio.sleep(0.002)
        self.events.append(f"end:{ticket_id}")
        self.ready += 1


async def test_scheduler_runs_stacked_children_sequentially() -> None:
    rec = Recorder()
    scheduler = Scheduler(
        wip_cap=10,
        ready_for_human=rec.ready_for_human,
        execute=rec.execute,
        max_parallel=4,
    )
    scheduler.enqueue("child-1", ("src/**",))
    scheduler.enqueue("child-2", ("src/**",), depends_on=("child-1",))
    report = await scheduler.run()

    assert report.started == ["child-1", "child-2"]
    assert rec.events == [
        "start:child-1",
        "end:child-1",
        "start:child-2",
        "end:child-2",
    ]


async def test_scheduler_defers_child_until_external_dependency_is_merged() -> None:
    merged: set[str] = set()

    async def dependency_ready(ticket_id: str) -> bool:
        return ticket_id in merged

    rec = Recorder()
    scheduler = Scheduler(
        wip_cap=10,
        ready_for_human=rec.ready_for_human,
        execute=rec.execute,
        dependencies_ready=dependency_ready,
    )
    scheduler.enqueue("child-2", ("src/**",), depends_on=("child-1",))
    report = await scheduler.run()
    assert report.started == []
    assert report.deferred_dependency == ["child-2"]

    merged.add("child-1")
    scheduler.enqueue("child-2", ("src/**",), depends_on=("child-1",))
    report = await scheduler.run()
    assert report.started == ["child-2"]


async def test_scheduler_still_respects_wip_cap_for_split_children() -> None:
    rec = Recorder()
    scheduler = Scheduler(
        wip_cap=1,
        ready_for_human=rec.ready_for_human,
        execute=rec.execute,
        max_parallel=4,
    )
    scheduler.enqueue("child-1", ("src/**",))
    scheduler.enqueue("child-2", ("src/**",), depends_on=("child-1",))
    report = await scheduler.run()

    assert report.started == ["child-1"]
    assert report.deferred_wip_cap == ["child-2"]
