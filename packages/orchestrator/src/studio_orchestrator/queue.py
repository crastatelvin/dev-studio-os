"""Durable ticket queue with expiring leases (D-5.3).

A process that dies mid-BUILDING must not strand its ticket or hand the same work to
two workers. Queue rows are the source of truth: claiming is a lease, and an expired
lease is returned to the pending set without creating a second row. The unique ticket
id makes enqueue idempotent, so a restarted worker cannot duplicate work.
"""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from studio_db.base import utcnow
from studio_db.models import QueueJob


class QueueError(Exception):
    """A queue operation could not be completed."""


@dataclass(frozen=True, slots=True)
class ClaimedJob:
    id: str
    ticket_id: str
    attempts: int
    lease_owner: str
    lease_expires_at: dt.datetime


class DurableQueue:
    """Database-backed work queue with lease-based recovery."""

    def __init__(self, session: AsyncSession, *, max_attempts: int = 3) -> None:
        self.session = session
        self.max_attempts = max_attempts

    async def enqueue(self, ticket_id: str, *, available_at: dt.datetime | None = None) -> QueueJob:
        """Create the single job for ``ticket_id``, or return the existing one."""
        existing = await self.session.scalar(
            select(QueueJob).where(QueueJob.ticket_id == ticket_id)
        )
        if existing is not None:
            if existing.status in {"done", "failed"}:
                existing.status = "pending"
                existing.attempts = 0
                existing.last_error = None
                existing.completed_at = None
                existing.lease_owner = None
                existing.lease_expires_at = None
                existing.available_at = available_at or utcnow()
                await self.session.flush()
            return existing
        job = QueueJob(
            ticket_id=ticket_id,
            status="pending",
            attempts=0,
            max_attempts=self.max_attempts,
            available_at=available_at or utcnow(),
        )
        self.session.add(job)
        await self.session.flush()
        return job

    async def recover_expired(self, *, now: dt.datetime | None = None) -> int:
        """Return running jobs whose lease has expired to pending."""
        moment = now or utcnow()
        result = await self.session.execute(
            update(QueueJob)
            .where(QueueJob.status == "running", QueueJob.lease_expires_at < moment)
            .values(status="pending", lease_owner=None, lease_expires_at=None)
        )
        return int(getattr(result, "rowcount", 0) or 0)

    async def claim_next(
        self, worker_id: str, *, lease_seconds: int = 60, now: dt.datetime | None = None
    ) -> ClaimedJob | None:
        """Lease the oldest ready job, releasing expired leases first."""
        moment = now or utcnow()
        await self.recover_expired(now=moment)
        statement = (
            select(QueueJob)
            .where(QueueJob.status == "pending", QueueJob.available_at <= moment)
            .order_by(QueueJob.created_at, QueueJob.id)
            .limit(1)
        )
        if self.session.get_bind().dialect.name == "postgresql":
            statement = statement.with_for_update(skip_locked=True)
        job = await self.session.scalar(statement)
        if job is None:
            return None
        expires = moment + dt.timedelta(seconds=lease_seconds)
        job.status = "running"
        job.attempts += 1
        job.lease_owner = worker_id
        job.lease_expires_at = expires
        job.completed_at = None
        await self.session.flush()
        return ClaimedJob(
            id=job.id,
            ticket_id=job.ticket_id,
            attempts=job.attempts,
            lease_owner=worker_id,
            lease_expires_at=expires,
        )

    async def ack(self, job_id: str, *, now: dt.datetime | None = None) -> None:
        job = await self.session.get(QueueJob, job_id)
        if job is None:
            raise QueueError(f"queue job not found: {job_id}")
        job.status = "done"
        job.lease_owner = None
        job.lease_expires_at = None
        job.last_error = None
        job.completed_at = now or utcnow()
        await self.session.flush()

    async def fail(
        self,
        job_id: str,
        error: str,
        *,
        retry_delay_s: float = 0.0,
        now: dt.datetime | None = None,
    ) -> QueueJob:
        """Record a failure; return to pending while attempts remain."""
        job = await self.session.get(QueueJob, job_id)
        if job is None:
            raise QueueError(f"queue job not found: {job_id}")
        moment = now or utcnow()
        job.last_error = error[:4000]
        job.lease_owner = None
        job.lease_expires_at = None
        if job.attempts >= job.max_attempts:
            job.status = "failed"
        else:
            job.status = "pending"
            job.available_at = moment + dt.timedelta(seconds=retry_delay_s)
        await self.session.flush()
        return job

    async def pending_count(self) -> int:
        count = await self.session.scalar(
            select(func.count()).select_from(QueueJob).where(QueueJob.status == "pending")
        )
        return int(count or 0)


__all__ = ["ClaimedJob", "DurableQueue", "QueueError"]
