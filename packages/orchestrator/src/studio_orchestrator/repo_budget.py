"""Per-repository budget accounting (D-5.4)."""

from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from studio_core.errors import BudgetExceededError
from studio_db.models import CostLedger, Repository, Ticket


@dataclass(frozen=True, slots=True)
class RepoBudgetState:
    repo_id: str
    spent_usd: float
    ceiling_usd: float | None

    @property
    def remaining_usd(self) -> float | None:
        if self.ceiling_usd is None:
            return None
        return max(0.0, self.ceiling_usd - self.spent_usd)

    @property
    def exceeded(self) -> bool:
        return self.ceiling_usd is not None and self.spent_usd >= self.ceiling_usd


async def repository_budget_state(session: AsyncSession, repo: Repository) -> RepoBudgetState:
    """Sum only this repository's tickets; another repo's spend is never visible."""
    total = await session.scalar(
        select(func.coalesce(func.sum(CostLedger.usd_cost), 0))
        .select_from(CostLedger)
        .join(Ticket, CostLedger.ticket_id == Ticket.id)
        .where(Ticket.repo_id == repo.id)
    )
    ceiling = float(repo.budget_ceiling_usd) if repo.budget_ceiling_usd is not None else None
    return RepoBudgetState(repo_id=repo.id, spent_usd=float(total or 0), ceiling_usd=ceiling)


async def require_repo_headroom(
    session: AsyncSession, repo: Repository, *, estimated_usd: float = 0.0
) -> RepoBudgetState:
    state = await repository_budget_state(session, repo)
    projected = state.spent_usd + max(0.0, estimated_usd)
    if state.ceiling_usd is not None and projected >= state.ceiling_usd:
        raise BudgetExceededError(
            f"repository {repo.id} reached its ${state.ceiling_usd:.2f} budget ceiling "
            f"(spent ${state.spent_usd:.4f}, requested ${estimated_usd:.4f})"
        )
    return state


__all__ = ["RepoBudgetState", "repository_budget_state", "require_repo_headroom"]
