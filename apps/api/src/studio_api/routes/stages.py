"""Stage runs, machine-gate checks, and the stage-execution boundary.

The execution endpoint does not decide what a stage does. It delegates to a
:class:`StageRunner` installed on the application, so the HTTP layer stays a thin
surface and pipeline decisions keep living in the orchestrator. Until a runner is
installed, the endpoint reports 503 rather than pretending to run anything -- an
endpoint that looks functional but silently does nothing is worse than one that
says it is not ready.
"""

from __future__ import annotations

from typing import Annotated, Protocol, runtime_checkable

from fastapi import APIRouter, HTTPException, Query, Request, status
from sqlalchemy import select
from studio_db.models import CheckResult, StageRun

from studio_api.deps import HumanDep, SessionDep
from studio_api.schemas import CheckResultOut, StageRunOut

router = APIRouter(tags=["stages"])


@runtime_checkable
class StageRunner(Protocol):
    """What the orchestrator supplies once the pipeline exists."""

    async def run_stage(self, ticket_id: str, role: str) -> dict[str, object]: ...


@router.get("/tickets/{ticket_id}/stages", response_model=list[StageRunOut])
async def list_stage_runs(
    ticket_id: str,
    session: SessionDep,
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
) -> list[StageRun]:
    """Every employee attempt on this ticket, oldest first: the replay log."""
    rows = await session.execute(
        select(StageRun)
        .where(StageRun.ticket_id == ticket_id)
        .order_by(StageRun.started_at.asc(), StageRun.id.asc())
        .limit(limit)
    )
    return list(rows.scalars().all())


@router.get(
    "/tickets/{ticket_id}/stages/{stage_run_id}/checks", response_model=list[CheckResultOut]
)
async def list_checks(ticket_id: str, stage_run_id: str, session: SessionDep) -> list[CheckResult]:
    """Gate results for one attempt, in the order the gate ran them."""
    rows = await session.execute(
        select(CheckResult)
        .where(CheckResult.ticket_id == ticket_id, CheckResult.stage_run_id == stage_run_id)
        .order_by(CheckResult.created_at.asc(), CheckResult.id.asc())
    )
    return list(rows.scalars().all())


@router.get("/tickets/{ticket_id}/checks", response_model=list[CheckResultOut])
async def list_ticket_checks(ticket_id: str, session: SessionDep) -> list[CheckResult]:
    """All persisted gate checks for this ticket, newest stage run last."""
    rows = await session.execute(
        select(CheckResult)
        .where(CheckResult.ticket_id == ticket_id)
        .order_by(CheckResult.created_at.asc(), CheckResult.id.asc())
    )
    return list(rows.scalars().all())


@router.post("/tickets/{ticket_id}/run", status_code=status.HTTP_202_ACCEPTED)
async def run_stage(
    ticket_id: str,
    role: str,
    request: Request,
    session: SessionDep,
    _human: HumanDep,
) -> dict[str, object]:
    """Ask the orchestrator to execute one stage for this ticket."""
    runner = getattr(request.app.state, "runner", None)
    if runner is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="no stage runner installed; the orchestrator pipeline is not available",
        )
    # The ticket must exist before the orchestrator is asked to act on it, otherwise
    # a typo'd id would surface as an opaque orchestrator failure much later.
    from studio_orchestrator.tickets import TicketService

    await TicketService(session).get(ticket_id)
    runner = runner  # narrow for the type checker
    assert isinstance(runner, StageRunner)
    return await runner.run_stage(ticket_id, role)
