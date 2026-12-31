"""D-5.3: durable queue claims, lease recovery and mid-BUILDING resume."""

from __future__ import annotations

import datetime as dt

import pytest
from sqlalchemy import func, select, text
from studio_core.config import load_settings
from studio_db import Database, QueueJob, Repository, sqlite_memory
from studio_db.base import utcnow
from studio_orchestrator.queue import DurableQueue
from studio_orchestrator.tickets import TicketService
from studio_orchestrator.worker import ClaimedJob, QueueWorker

pytestmark = pytest.mark.unit


async def _ready_ticket(database: Database) -> str:
    async with database.session() as session:
        repo = Repository(name="queue-demo", local_path="/tmp/queue-demo")
        session.add(repo)
        await session.flush()
        ticket = await TicketService(session).create(
            repo_id=repo.id, title="Queue ticket", body="Resume safely."
        )
        return ticket.id


async def test_enqueue_is_idempotent_and_claims_are_leased() -> None:
    database = await sqlite_memory()
    try:
        ticket_id = await _ready_ticket(database)
        now = utcnow()
        async with database.session() as session:
            queue = DurableQueue(session)
            first = await queue.enqueue(ticket_id, available_at=now)
            second = await queue.enqueue(ticket_id, available_at=now)
            assert first.id == second.id

        async with database.session() as session:
            queue = DurableQueue(session)
            claimed = await queue.claim_next("worker-a", lease_seconds=60, now=now)
            assert claimed is not None
            assert claimed.ticket_id == ticket_id
            assert claimed.attempts == 1

        async with database.session() as session:
            queue = DurableQueue(session)
            assert await queue.claim_next("worker-b", now=now + dt.timedelta(seconds=30)) is None
            reclaimed = await queue.claim_next("worker-b", now=now + dt.timedelta(seconds=120))
            assert reclaimed is not None
            assert reclaimed.attempts == 2
            await queue.ack(reclaimed.id)
    finally:
        await database.close()


async def test_failed_job_retries_then_exhausts_attempts() -> None:
    database = await sqlite_memory()
    try:
        ticket_id = await _ready_ticket(database)
        now = utcnow()
        async with database.session() as session:
            queue = DurableQueue(session, max_attempts=2)
            await queue.enqueue(ticket_id, available_at=now)
            claimed = await queue.claim_next("worker-a", now=now)
            assert claimed is not None
            await queue.fail(claimed.id, "transient failure", now=now)

        async with database.session() as session:
            queue = DurableQueue(session, max_attempts=2)
            retried = await queue.claim_next("worker-a", now=now + dt.timedelta(seconds=1))
            assert retried is not None and retried.attempts == 2
            final = await queue.fail(retried.id, "still broken", now=now + dt.timedelta(seconds=2))
            assert final.status == "failed"
    finally:
        await database.close()


async def test_kill_mid_building_reclaims_without_duplicates() -> None:
    database = await sqlite_memory()
    try:
        ticket_id = await _ready_ticket(database)
        async with database.session() as session:
            await session.execute(
                text("UPDATE tickets SET status = 'BUILDING' WHERE id = :id"),
                {"id": ticket_id},
            )

        old = utcnow() - dt.timedelta(minutes=5)
        async with database.session() as session:
            queue = DurableQueue(session)
            await queue.enqueue(ticket_id, available_at=old)
            dead = await queue.claim_next("dead-worker", lease_seconds=1, now=old)
            assert dead is not None

        observed: list[str] = []

        async def resume(job: ClaimedJob) -> None:
            async with database.session() as session:
                status = await session.scalar(
                    text("SELECT status FROM tickets WHERE id = :id"), {"id": job.ticket_id}
                )
                assert status == "BUILDING"
                observed.append(str(status))

        worker = QueueWorker(database, load_settings(), execute=resume, max_attempts=3)
        result = await worker.process_one("recovery-worker")
        assert result is not None
        assert result.error is None
        assert result.attempts == 2
        assert observed == ["BUILDING"]
        assert result.final_state == "BUILDING"

        async with database.session() as session:
            jobs = list(await session.scalars(select(QueueJob)))
            assert len(jobs) == 1
            assert jobs[0].status == "done"
            assert await session.scalar(select(func.count()).select_from(QueueJob)) == 1
            assert await worker.process_one("recovery-worker") is None
    finally:
        await database.close()
