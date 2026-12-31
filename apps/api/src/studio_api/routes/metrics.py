"""Metrics route (D-3.8): real counts and spend from the ledger."""

from __future__ import annotations

from fastapi import APIRouter
from sqlalchemy import func, select
from studio_db.models import CostLedger, Ticket

from studio_api.deps import SessionDep
from studio_api.schemas import MetricsOut

router = APIRouter(tags=["metrics"])


@router.get("/metrics", response_model=MetricsOut)
async def metrics(session: SessionDep) -> MetricsOut:
    """Ticket counts by status and the ledger's total spend."""
    rows = await session.execute(select(Ticket.status, func.count()).group_by(Ticket.status))
    by_status = {str(status): int(count) for status, count in rows.all()}
    total = await session.scalar(select(func.coalesce(func.sum(CostLedger.usd_cost), 0)))
    return MetricsOut(
        tickets_total=sum(by_status.values()),
        tickets_by_status=by_status,
        total_cost_usd=float(total or 0.0),
    )
