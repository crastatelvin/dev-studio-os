"""Durable queue worker (D-5.3).

The worker claims one leased queue job, drives the ticket from its persisted state,
and only acknowledges after the pipeline settles. If the process is killed mid-BUILDING
the lease expires and another worker re-claims the same job; the ticket worktree and
stage runs are already on disk, so the resumed pipeline picks up where it stopped.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from studio_core.config import Settings
from studio_core.enums import TicketState
from studio_db import Database, Repository
from studio_db.blobstore import BlobStore
from studio_db.models import QueueJob, Ticket
from studio_db.studio_state import read_studio_state
from studio_workspace.worktree import WorktreeManager

from studio_orchestrator.notifications import NotificationConfig, notify_state
from studio_orchestrator.pipeline import Pipeline
from studio_orchestrator.queue import ClaimedJob, DurableQueue
from studio_orchestrator.tickets import TicketService

ExecuteTicket = Callable[[ClaimedJob], Awaitable[None]]


@dataclass(frozen=True, slots=True)
class ProcessResult:
    job_id: str
    ticket_id: str
    worker_id: str
    attempts: int
    final_state: str
    error: str | None = None


class QueueWorker:
    """Claims durable jobs and resumes the ticket pipeline from persisted state."""

    def __init__(
        self,
        database: Database,
        settings: Settings,
        *,
        provider: Any = None,
        runner: Any = None,
        blobs: BlobStore | None = None,
        worktree_root: Path | None = None,
        max_attempts: int = 3,
        lease_seconds: int = 60,
        retry_delay_s: float = 0.0,
        execute: ExecuteTicket | None = None,
    ) -> None:
        self.database = database
        self.settings = settings
        self.provider = provider
        self.runner = runner
        self.blobs = blobs
        self.worktree_root = worktree_root or Path(settings.worktree_root)
        self.max_attempts = max_attempts
        self.lease_seconds = lease_seconds
        self.retry_delay_s = retry_delay_s
        self.execute = execute

    async def recover_expired(self) -> int:
        async with self.database.session() as session:
            return await DurableQueue(session, max_attempts=self.max_attempts).recover_expired()

    async def process_one(self, worker_id: str = "studio-worker") -> ProcessResult | None:
        """Claim and process at most one ready job."""
        async with self.database.session() as session:
            if (await read_studio_state(session)).halted:
                return None
            queue = DurableQueue(session, max_attempts=self.max_attempts)
            job = await queue.claim_next(worker_id, lease_seconds=self.lease_seconds)
        if job is None:
            return None

        try:
            await self._execute_job(job)
        except Exception as exc:  # noqa: BLE001 - record failure for a later retry
            async with self.database.session() as session:
                await DurableQueue(session, max_attempts=self.max_attempts).fail(
                    job.id, f"{type(exc).__name__}: {exc}", retry_delay_s=self.retry_delay_s
                )
            final_state = await self._ticket_state(job.ticket_id)
            await self._notify(job.ticket_id, final_state)
            return ProcessResult(
                job_id=job.id,
                ticket_id=job.ticket_id,
                worker_id=worker_id,
                attempts=job.attempts,
                final_state=final_state,
                error=f"{type(exc).__name__}: {exc}",
            )

        async with self.database.session() as session:
            await DurableQueue(session, max_attempts=self.max_attempts).ack(job.id)
        final_state = await self._ticket_state(job.ticket_id)
        await self._notify(job.ticket_id, final_state)
        return ProcessResult(
            job_id=job.id,
            ticket_id=job.ticket_id,
            worker_id=worker_id,
            attempts=job.attempts,
            final_state=final_state,
        )

    async def _execute_job(self, job: ClaimedJob) -> None:
        if self.execute is not None:
            await self.execute(job)
            return
        if self.provider is None or self.runner is None:
            raise RuntimeError("QueueWorker needs a provider and runner for the default pipeline")
        async with self.database.session() as session:
            ticket = await TicketService(session).get(job.ticket_id)
            repo = await session.get(Repository, ticket.repo_id)
            if repo is None:
                raise RuntimeError(f"ticket {job.ticket_id} has no repository")
            manager = WorktreeManager(Path(repo.local_path), self.worktree_root)
            worktree = manager.create(ticket.id, base_commit=ticket.base_commit)
            pipeline = Pipeline(
                session,
                settings=self.settings,
                provider=self.provider,
                blobs=self.blobs or BlobStore(self.settings.blob_dir),
                worktree=worktree.path,
                runner=self.runner,
                auto_approve=False,
            )
            await pipeline.run(ticket.id)

    async def _ticket_state(self, ticket_id: str) -> str:
        async with self.database.session() as session:
            ticket = await session.get(Ticket, ticket_id)
            if ticket is None:
                return "MISSING"
            return TicketState(ticket.status).value if ticket.status else "UNKNOWN"

    async def _notify(self, ticket_id: str, final_state: str) -> None:
        config = NotificationConfig.from_env()
        if not (config.slack_webhook_url or config.linear_webhook_url):
            return
        async with self.database.session() as session:
            ticket = await session.get(Ticket, ticket_id)
            title = ticket.title if ticket is not None else ticket_id
        try:
            await notify_state(ticket_id=ticket_id, title=title, state=final_state, config=config)
        except Exception:  # noqa: BLE001 - notifications must never fail a job
            return

    async def enqueue(self, ticket_id: str) -> QueueJob:
        async with self.database.session() as session:
            return await DurableQueue(session, max_attempts=self.max_attempts).enqueue(ticket_id)


__all__ = ["ProcessResult", "QueueWorker"]
