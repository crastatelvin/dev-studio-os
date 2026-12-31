"""Spending a ticket's budget, and proving afterwards what was spent.

The ledger is the truth and ``tickets.cost_spent_usd`` is a cache rebuilt from it
(D-10). That ordering matters: a cache can be wrong and be repaired, whereas a ledger
that was never written cannot say what a run cost.

Refusal happens *before* the call. A post-hoc check would already have spent the money
by the time it objected, so it can report an overspend but never prevent one. The
check reads the ledger rather than the cache, because the cache can lag a concurrent
employee and would let two calls each pass a check neither should have.
"""

from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from studio_core.errors import BudgetExceededError
from studio_db.models import CostLedger, Repository, Ticket


@dataclass(frozen=True, slots=True)
class BudgetState:
    """What a ticket has spent and what remains, in dollars."""

    spent_usd: float
    limit_usd: float

    @property
    def remaining_usd(self) -> float:
        return max(0.0, self.limit_usd - self.spent_usd)

    @property
    def exhausted(self) -> bool:
        return self.spent_usd >= self.limit_usd


async def ledger_total(session: AsyncSession, ticket_id: str) -> float:
    """Sum the ledger for a ticket.

    ``coalesce`` because SUM over no rows is NULL, and a ticket that has not spent
    anything must read as zero rather than crash the first pre-flight check.
    """
    total = await session.scalar(
        select(func.coalesce(func.sum(CostLedger.usd_cost), 0)).where(
            CostLedger.ticket_id == ticket_id
        )
    )
    return float(total or 0.0)


async def budget_state(session: AsyncSession, ticket: Ticket) -> BudgetState:
    """Current spend measured from the ledger, not from the ticket's cache."""
    return BudgetState(
        spent_usd=await ledger_total(session, ticket.id), limit_usd=float(ticket.max_cost_usd)
    )


async def require_headroom(
    session: AsyncSession,
    ticket: Ticket,
    *,
    estimated_usd: float = 0.0,
) -> BudgetState:
    """Refuse the work if the ticket cannot afford it.

    ``estimated_usd`` is the caller's guess at what the next call costs. It is added to
    the spent total so a call that would push a ticket past its limit is refused even
    when there is still a sliver of headroom left, which is the difference between
    stopping at the limit and stopping near it.
    """
    state = await budget_state(session, ticket)
    projected = state.spent_usd + max(0.0, estimated_usd)
    if projected >= state.limit_usd:
        raise BudgetExceededError(
            f"ticket {ticket.id[:8]} has spent ${state.spent_usd:.4f} of "
            f"${state.limit_usd:.2f}; a further ${estimated_usd:.4f} is not affordable",
            ticket_id=ticket.id,
            spent_usd=state.spent_usd,
            limit_usd=state.limit_usd,
            estimated_usd=estimated_usd,
        )
    repo = await session.get(Repository, ticket.repo_id)
    if repo is not None:
        from studio_orchestrator.repo_budget import require_repo_headroom

        await require_repo_headroom(session, repo, estimated_usd=estimated_usd)
    return state


async def record_call(
    session: AsyncSession,
    *,
    ticket: Ticket | None,
    stage_run_id: str | None,
    role: str | None,
    provider: str,
    model_id: str,
    input_tokens: int,
    output_tokens: int,
    usd_cost: float,
    usage: dict[str, object] | None = None,
) -> CostLedger:
    """Append one ledger row and refresh the ticket's derived total.

    The total is recomputed from the ledger rather than incremented, so a retried or
    double-recorded call cannot inflate it and a missed one is repaired on the next
    write.
    """
    row = CostLedger(
        ticket_id=ticket.id if ticket is not None else None,
        stage_run_id=stage_run_id,
        role=role,
        provider=provider,
        model_id=model_id,
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        usd_cost=usd_cost,
        provider_usage_json=usage or {},
    )
    session.add(row)
    await session.flush()

    if ticket is not None:
        ticket.cost_spent_usd = await ledger_total(session, ticket.id)
    return row


__all__ = [
    "BudgetState",
    "budget_state",
    "ledger_total",
    "record_call",
    "require_headroom",
]
