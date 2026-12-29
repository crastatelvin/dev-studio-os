"""Atomic cost accounting for the DB layer.

Cost is recorded twice by design: append-only in ``cost_ledger`` (the truth) and a
cached sum on ``tickets.cost_spent_usd`` (fast reads). The cache must move in the
same transaction as the ledger row, so a crash can never leave the two disagreeing.

The cache bump is a guarded ``UPDATE ... WHERE cost_spent_usd = :old`` so a
concurrent writer cannot lose an increment (lost update); the caller retries.
"""

from __future__ import annotations

import dataclasses
from collections.abc import Mapping
from typing import Any

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from studio_db.models import CostLedger, Ticket


class CostRecordingConflict(Exception):
    """Could not apply the cost increment without losing a concurrent update."""

    def __init__(self, detail: str) -> None:
        super().__init__(detail)
        self.detail = detail


@dataclasses.dataclass(frozen=True, slots=True)
class CostRecord:
    """A committed ledger entry and the resulting ticket total."""

    ledger_id: str
    ticket_cost_usd: float


def _affected_rows(result: Any) -> int:
    """``rowcount`` on the result of an ``UPDATE`` (1 when one row changed)."""
    return int(result.rowcount)


async def record_cost(
    session: AsyncSession,
    ticket_id: str,
    usd_cost: float,
    *,
    stage_run_id: str | None = None,
    role: str | None = None,
    provider: str | None = None,
    model_id: str | None = None,
    input_tokens: int = 0,
    output_tokens: int = 0,
    provider_usage: Mapping[str, object] | None = None,
) -> CostRecord:
    """Append a ``cost_ledger`` row and atomically bump ``tickets.cost_spent_usd``.

    Runs inside the caller's transaction. The ledger row and the cache bump commit
    together, so a concurrent writer cannot leave a ledger row without its cache
    increment: the whole unit is one transaction, and on a conflict the caller rolls
    back and retries.

    Raises :class:`CostRecordingConflict` only if the ticket's cached total changed
    underneath us *after* our read; the retry must re-read, so the caller should
    roll back before retrying.
    """
    ticket = await session.scalar(select(Ticket).where(Ticket.id == ticket_id))
    if ticket is None:
        raise CostRecordingConflict(f"ticket {ticket_id!r} not found")

    old = float(ticket.cost_spent_usd or 0.0)
    if old < 0:  # defensive: schema CHECK forbids it, but never trust a read
        raise CostRecordingConflict(f"ticket {ticket_id!r} has negative cached cost {old}")

    new_total = old + usd_cost
    # Guard the cache bump FIRST and only insert the ledger row after it has won:
    # if another writer moved the cache, we raise before touching cost_ledger, so a
    # failed attempt can never leave an orphan ledger row behind.
    result = await session.execute(
        update(Ticket)
        .where(Ticket.id == ticket_id, Ticket.cost_spent_usd == old)
        .values(cost_spent_usd=new_total)
    )
    if _affected_rows(result) != 1:
        # The caller owns the transaction: roll back and retry the whole unit of work.
        # Nothing was written to cost_ledger, so the retry starts from a clean state.
        raise CostRecordingConflict(
            f"ticket {ticket_id!r} cost cache changed concurrently "
            f"(expected old={old}, new={new_total}); roll back and retry"
        )

    row = CostLedger(
        ticket_id=ticket_id,
        stage_run_id=stage_run_id,
        role=role,
        provider=provider,
        model_id=model_id,
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        usd_cost=usd_cost,
        provider_usage_json=dict(provider_usage or {}),
    )
    session.add(row)
    await session.flush()

    # Keep the in-memory object consistent with the UPDATE so callers that read it
    # without re-querying see the same total the database now holds.
    ticket.cost_spent_usd = new_total
    return CostRecord(ledger_id=row.id, ticket_cost_usd=new_total)


async def ticket_cost(session: AsyncSession, ticket_id: str) -> float:
    """Rebuild the ticket cost from the append-only ledger (ignores the cache)."""
    total = await session.scalar(
        select(func.coalesce(func.sum(CostLedger.usd_cost), 0.0)).where(
            CostLedger.ticket_id == ticket_id
        )
    )
    return float(total or 0.0)


__all__ = ["CostRecordingConflict", "CostRecord", "record_cost", "ticket_cost"]
