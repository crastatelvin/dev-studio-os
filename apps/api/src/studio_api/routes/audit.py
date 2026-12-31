"""Audit trail: the ticket's history and the ledger's integrity status."""

from __future__ import annotations

import datetime as dt
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, Response
from sqlalchemy import func, select
from studio_db.models import AuditLog
from studio_integrity.audit import Ledger, verify_chain_of_record

from studio_api.deps import SessionDep, SettingsDep
from studio_api.schemas import AuditExplorerRowOut, AuditRowOut

router = APIRouter(prefix="/audit", tags=["audit"])


@router.get("/verify")
async def verify_chain(session: SessionDep, cfg: SettingsDep) -> dict[str, object]:
    """Verify the ledger against its anchors and report the first bad row, if any.

    ``anchored`` is reported separately from ``ok`` on purpose: an internally
    consistent chain that has never been checkpointed cannot prove it was not
    truncated, and a caller that treats the two as the same thing is over-reading the
    result.
    """
    result = await verify_chain_of_record(
        session,
        secret=cfg.audit_chain_key_bytes(),
        anchor_dir=cfg.anchor_path(),
    )
    return {
        "ok": result.ok,
        "anchored": result.anchored,
        "detail": result.detail,
        "first_bad_seq": result.first_bad_seq,
    }


@router.get("", response_model=list[AuditExplorerRowOut])
async def explorer(
    session: SessionDep,
    response: Response,
    ticket_id: Annotated[str | None, Query(min_length=1, max_length=36)] = None,
    actor: Annotated[str | None, Query(min_length=1, max_length=200)] = None,
    event: Annotated[
        str | None, Query(min_length=1, max_length=64, pattern=r"^[a-z][a-z0-9_.-]*$")
    ] = None,
    since: Annotated[dt.datetime | None, Query()] = None,
    until: Annotated[dt.datetime | None, Query()] = None,
    limit: Annotated[int, Query(ge=1, le=500)] = 50,
    offset: Annotated[int, Query(ge=0, le=100000)] = 0,
) -> list[AuditExplorerRowOut]:
    """Paginated global audit search with explicit total metadata."""
    if since is not None and until is not None and since > until:
        raise HTTPException(status_code=422, detail="since must be earlier than until")
    conditions = []
    if ticket_id is not None:
        conditions.append(AuditLog.ticket_id == ticket_id)
    if actor is not None:
        conditions.append(AuditLog.actor == actor)
    if event is not None:
        conditions.append(AuditLog.event == event)
    if since is not None:
        conditions.append(AuditLog.ts >= since)
    if until is not None:
        conditions.append(AuditLog.ts <= until)

    total = int(
        await session.scalar(select(func.count()).select_from(AuditLog).where(*conditions)) or 0
    )
    rows = await session.scalars(
        select(AuditLog)
        .where(*conditions)
        .order_by(AuditLog.seq.desc())
        .offset(offset)
        .limit(limit)
    )
    response.headers["X-Total-Count"] = str(total)
    response.headers["X-Page-Limit"] = str(limit)
    response.headers["X-Page-Offset"] = str(offset)
    return [AuditExplorerRowOut.model_validate(row) for row in rows]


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
