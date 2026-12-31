"""Persisted studio pause state derived from the immutable audit chain.

The audit ledger is the source of truth. A halt or resume is an event row with no
ticket, so every process (API, worker) sees the same pause state without a second
mutable table that could drift from the ledger.
"""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from studio_db.models import AuditLog

HALT_EVENT = "studio.halted"
RESUME_EVENT = "studio.resumed"
_CONTROL_EVENTS = (HALT_EVENT, RESUME_EVENT)


@dataclass(frozen=True, slots=True)
class StudioRuntimeState:
    halted: bool
    reason: str | None = None
    changed_by: str | None = None
    changed_at: dt.datetime | None = None
    seq: int | None = None


async def read_studio_state(session: AsyncSession) -> StudioRuntimeState:
    """Return the latest human control event, or a running state if none exists."""
    row = await session.scalar(
        select(AuditLog)
        .where(AuditLog.event.in_(_CONTROL_EVENTS))
        .order_by(AuditLog.seq.desc())
        .limit(1)
    )
    if row is None:
        return StudioRuntimeState(halted=False)
    payload = row.payload if isinstance(row.payload, dict) else {}
    reason = payload.get("reason")
    return StudioRuntimeState(
        halted=row.event == HALT_EVENT,
        reason=str(reason) if reason is not None else None,
        changed_by=row.actor,
        changed_at=row.ts,
        seq=row.seq,
    )


__all__ = ["HALT_EVENT", "RESUME_EVENT", "StudioRuntimeState", "read_studio_state"]
