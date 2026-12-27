"""Audit trail: the ticket's history and the ledger's integrity status."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Query
from studio_db.models import AuditLog
from studio_integrity.audit import Ledger

from studio_api.deps import SessionDep
from studio_api.schemas import AuditRowOut

router = APIRouter(prefix="/audit", tags=["audit"])


@router.get("/verify")
async def verify_chain(session: SessionDep) -> dict[str, object]:
    """Recompute the whole chain and report the first bad row, if any."""
    ok, first_bad_seq = await Ledger(session).verify()
    return {"ok": ok, "first_bad_seq": first_bad_seq}


@router.get("/{ticket_id}", response_model=list[AuditRowOut])
async def ticket_history(
    ticket_id: str,
    session: SessionDep,
    limit: Annotated[int, Query(ge=1, le=1000)] = 200,
) -> list[AuditLog]:
    """The audited history of one ticket, in ledger order.

    This is the record a human reads before approving a merge, so it comes from the
    append-only chain rather than from any derived table that could have drifted.
    """
    rows = await Ledger(session).rows_for_ticket(ticket_id)
    return list(rows)[:limit]
