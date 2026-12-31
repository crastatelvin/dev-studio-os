"""Escalation routes (D-3.6): the human's question queue."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Header, Query, Request
from sqlalchemy import select
from studio_db.models import Escalation
from studio_orchestrator.escalations import answer_escalation

from studio_api.deps import SessionDep, SettingsDep, require_human_token
from studio_api.schemas import EscalationAnswer, EscalationOut

router = APIRouter(prefix="/escalations", tags=["escalations"])


@router.get("", response_model=list[EscalationOut])
async def list_escalations(
    session: SessionDep,
    status_filter: str = Query("open", alias="status"),
    ticket_id: str | None = Query(default=None, description="Only escalations for this ticket"),
) -> list[Escalation]:
    """Open escalations, oldest first -- the human's inbox."""
    stmt = select(Escalation).where(Escalation.status == status_filter)
    if ticket_id is not None:
        stmt = stmt.where(Escalation.ticket_id == ticket_id)
    rows = await session.scalars(stmt.order_by(Escalation.created_at.asc()))
    return list(rows)


@router.post("/{escalation_id}/answer", response_model=EscalationOut)
async def answer(
    escalation_id: str,
    body: EscalationAnswer,
    request: Request,
    session: SessionDep,
    cfg: SettingsDep,
    authorization: Annotated[str | None, Header()] = None,
) -> Escalation:
    """Record a human's answer and close the escalation (human token required)."""
    require_human_token(cfg, authorization)
    row = await answer_escalation(
        session,
        escalation_id,
        answer=body.answer,
        answered_by=body.answered_by,
    )
    await request.app.state.hub.publish(
        {
            "type": "escalation.answered",
            "escalation_id": row.id,
            "ticket_id": row.ticket_id,
            "status": row.status,
        }
    )
    return row
