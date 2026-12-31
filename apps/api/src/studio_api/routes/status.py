"""Operational status: safe queue, worker, and provider health."""

from __future__ import annotations

import datetime as dt

from fastapi import APIRouter
from sqlalchemy import func, select
from studio_core.errors import ProviderError
from studio_db.models import QueueJob
from studio_integrity.audit import verify_chain_of_record
from studio_routing.provider import resolve_credential

from studio_api.deps import SessionDep, SettingsDep
from studio_api.schemas import (
    ProviderHealthOut,
    QueueHealthOut,
    SystemStatusOut,
    WorkerHealthOut,
)

router = APIRouter(prefix="/status", tags=["status"])


def _aware(value: dt.datetime) -> dt.datetime:
    return value if value.tzinfo is not None else value.replace(tzinfo=dt.UTC)


@router.get("", response_model=SystemStatusOut)
async def system_status(session: SessionDep, cfg: SettingsDep) -> SystemStatusOut:
    """Queue, lease, audit, and provider state with no credential values."""
    now = dt.datetime.now(dt.UTC)
    counts = {
        str(status): int(count)
        for status, count in (
            await session.execute(select(QueueJob.status, func.count()).group_by(QueueJob.status))
        ).all()
    }
    pending = list(
        (
            await session.scalars(
                select(QueueJob)
                .where(QueueJob.status == "pending")
                .order_by(QueueJob.available_at)
                .limit(50)
            )
        ).all()
    )
    running = list(
        (
            await session.scalars(
                select(QueueJob)
                .where(QueueJob.status == "running")
                .order_by(QueueJob.lease_expires_at)
                .limit(50)
            )
        ).all()
    )
    oldest_pending_age = None
    if pending and pending[0].available_at is not None:
        oldest_pending_age = max(0.0, (now - _aware(pending[0].available_at)).total_seconds())
    active_running = [
        job
        for job in running
        if job.lease_expires_at is not None and _aware(job.lease_expires_at) > now
    ]
    expired_running = [job for job in running if job not in active_running]
    lease_ages = [
        max(0.0, (now - _aware(job.lease_expires_at)).total_seconds())
        for job in expired_running
        if job.lease_expires_at is not None
    ]
    owners = sorted(
        {
            job.lease_owner
            for job in active_running
            if isinstance(job.lease_owner, str) and job.lease_owner
        }
    )
    last_expiry = max(
        (
            _aware(job.lease_expires_at)
            for job in active_running
            if job.lease_expires_at is not None
        ),
        default=None,
    )
    if expired_running or (oldest_pending_age is not None and oldest_pending_age > 300):
        worker_state = "stale"
    elif active_running:
        worker_state = "active"
    elif counts.get("pending", 0) > 0:
        worker_state = "idle"
    elif sum(counts.values()) == 0:
        worker_state = "unknown"
    else:
        worker_state = "idle"

    providers: list[ProviderHealthOut] = []
    for name, spec in cfg.providers.items():
        configured = True
        try:
            resolve_credential(spec)
        except ProviderError:
            configured = False
        providers.append(
            ProviderHealthOut(
                name=name,
                state="configured" if configured else "unknown",
                configured=configured,
            )
        )

    database_ok = await session.scalar(select(1)) is not None
    chain_ok = False
    anchored = False
    chain_detail = "database unavailable"
    first_bad_seq: int | None = None
    if database_ok:
        result = await verify_chain_of_record(
            session,
            secret=cfg.audit_chain_key_bytes(),
            anchor_dir=cfg.anchor_path(),
        )
        chain_ok = result.ok
        anchored = result.anchored
        chain_detail = result.detail
        first_bad_seq = result.first_bad_seq

    healthy = database_ok and chain_ok
    return SystemStatusOut(
        checked_at=now,
        status="ok" if healthy else "degraded",
        api="reachable",
        database=database_ok,
        audit_chain_ok=chain_ok,
        audit_anchored=anchored,
        audit_detail=chain_detail,
        audit_first_bad_seq=first_bad_seq,
        queue=QueueHealthOut(
            pending=counts.get("pending", 0),
            running=counts.get("running", 0),
            failed=counts.get("failed", 0),
            done=counts.get("done", 0),
            oldest_pending_age_seconds=round(oldest_pending_age, 1)
            if oldest_pending_age is not None
            else None,
            oldest_lease_age_seconds=round(max(lease_ages), 1) if lease_ages else None,
        ),
        worker=WorkerHealthOut(
            status=worker_state,
            active_leases=len(active_running),
            lease_owners=owners[:10],
            last_lease_expires_at=last_expiry,
        ),
        providers=providers,
    )
