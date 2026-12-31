"""D-5.4: two repositories keep independent budgets and path locks."""

from __future__ import annotations

import pytest
from studio_core.errors import BudgetExceededError
from studio_db import CostLedger, Database, Repository, sqlite_memory
from studio_db.locks import acquire_path_locks
from studio_orchestrator.repo_budget import (
    repository_budget_state,
    require_repo_headroom,
)
from studio_orchestrator.tickets import TicketService

pytestmark = pytest.mark.unit


async def _ticket(database: Database, repo: Repository, title: str) -> str:
    async with database.session() as session:
        created = await TicketService(session).create(
            repo_id=repo.id, title=title, body="bounded work"
        )
        return created.id


async def test_two_repos_isolate_locks_and_budgets() -> None:
    database = await sqlite_memory()
    try:
        async with database.session() as session:
            alpha = Repository(name="alpha", local_path="/tmp/alpha", budget_ceiling_usd=1.0)
            beta = Repository(name="beta", local_path="/tmp/beta", budget_ceiling_usd=1.0)
            session.add_all([alpha, beta])
            await session.flush()
            alpha_id, beta_id = alpha.id, beta.id

        alpha_ticket = await _ticket(database, alpha, "Alpha work")
        beta_ticket = await _ticket(database, beta, "Beta work")

        async with database.session() as session:
            await acquire_path_locks(session, alpha_id, ["src/**"], alpha_ticket)
            # The same glob in another repo is not a conflict.
            acquired = await acquire_path_locks(session, beta_id, ["src/**"], beta_ticket)
            assert acquired == ["src/**"]
            session.add_all(
                [
                    CostLedger(ticket_id=alpha_ticket, role="builder", usd_cost=0.80),
                    CostLedger(ticket_id=beta_ticket, role="builder", usd_cost=0.20),
                ]
            )

        async with database.session() as session:
            alpha_row = await session.get(Repository, alpha_id)
            beta_row = await session.get(Repository, beta_id)
            assert alpha_row is not None and beta_row is not None
            alpha_state = await repository_budget_state(session, alpha_row)
            beta_state = await repository_budget_state(session, beta_row)
            assert alpha_state.spent_usd == pytest.approx(0.80)
            assert beta_state.spent_usd == pytest.approx(0.20)
            await require_repo_headroom(session, beta_row)

            alpha_row.budget_ceiling_usd = 0.50
            with pytest.raises(BudgetExceededError, match="budget ceiling"):
                await require_repo_headroom(session, alpha_row)
    finally:
        await database.close()
