"""Ticket routes: create, read, transition, and inspect legal moves."""

from __future__ import annotations

from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, Header, Query, status
from sqlalchemy import select
from studio_core.enums import Role, StageOutcome, TicketState
from studio_core.errors import NotFoundError
from studio_db.blobstore import BlobStore
from studio_db.models import Repository, StageRun, Ticket
from studio_employees.schemas import SpecContract
from studio_employees.spec_guard import classify
from studio_orchestrator.tickets import TicketService
from studio_workspace.worktree import WorktreeManager

from studio_api.deps import HumanDep, SessionDep, SettingsDep
from studio_api.schemas import (
    LegalMovesOut,
    TicketCreate,
    TicketOut,
    TransitionOut,
    TransitionRequest,
)

router = APIRouter(prefix="/tickets", tags=["tickets"])


def _service(session: SessionDep) -> TicketService:
    return TicketService(session)


@router.post("", response_model=TicketOut, status_code=status.HTTP_201_CREATED)
async def create_ticket(
    body: TicketCreate,
    session: SessionDep,
    cfg: SettingsDep,
    _human: HumanDep,
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
) -> Ticket:
    """Open a ticket.

    The lane is derived from the ticket's own declared lane unless the caller set
    one explicitly; appetite defaults come from config so no ticket can be created
    without bounded cost, attempts, diff size, and wall-clock time (DS-07).
    """
    appetite = cfg.appetite_defaults
    external_id = body.external_id
    if idempotency_key:
        marker = f"idem:{idempotency_key}"
        existing = await session.scalar(
            select(Ticket).where(Ticket.repo_id == body.repo_id, Ticket.external_id == marker)
        )
        if existing is not None:
            return existing
        external_id = external_id or marker
    service = TicketService(session)
    return await service.create(
        repo_id=body.repo_id,
        title=body.title,
        body=body.body,
        lane=body.lane,
        priority=body.priority,
        risk_tier=body.risk_tier,
        max_cost_usd=body.max_cost_usd or appetite.max_cost_usd,
        max_attempts=body.max_attempts or appetite.max_attempts,
        max_diff_lines=body.max_diff_lines or appetite.max_diff_lines,
        max_wall_minutes=body.max_wall_minutes or appetite.max_wall_minutes,
        external_id=external_id,
    )


@router.get("", response_model=list[TicketOut])
async def list_tickets(
    session: SessionDep,
    state: Annotated[TicketState | None, Query(description="Filter by ticket status")] = None,
    lane: Annotated[str | None, Query(description="Filter by lane L0..L3")] = None,
    repo_id: Annotated[str | None, Query(description="Filter by repository")] = None,
    limit: Annotated[int, Query(ge=1, le=500)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> list[Ticket]:
    """Queue view. Filters are applied in SQL, never by fetching everything first."""
    from sqlalchemy import select

    stmt = select(Ticket)
    if state is not None:
        # Reject an unknown status rather than silently returning an empty list:
        # a typo'd filter that returns [] reads as "no work", which is a lie.
        stmt = stmt.where(Ticket.status == state.value)
    if lane is not None:
        stmt = stmt.where(Ticket.lane == lane)
    if repo_id is not None:
        stmt = stmt.where(Ticket.repo_id == repo_id)
    stmt = stmt.order_by(Ticket.priority.asc(), Ticket.created_at.asc()).limit(limit).offset(offset)
    rows = await session.execute(stmt)
    return list(rows.scalars().all())


@router.get("/{ticket_id}", response_model=TicketOut)
async def get_ticket(ticket_id: str, session: SessionDep) -> Ticket:
    return await TicketService(session).get(ticket_id)


@router.get("/{ticket_id}/spec")
async def get_ticket_spec(
    ticket_id: str, session: SessionDep, cfg: SettingsDep
) -> dict[str, object]:
    """Return the latest approved Architect spec for the cockpit."""
    await TicketService(session).get(ticket_id)
    run = await session.scalar(
        select(StageRun)
        .where(
            StageRun.ticket_id == ticket_id,
            StageRun.role == Role.ARCHITECT.value,
            StageRun.outcome == StageOutcome.OK.value,
        )
        .order_by(StageRun.created_at.desc(), StageRun.id.desc())
        .limit(1)
    )
    if run is None or run.response_blob is None:
        raise NotFoundError(f"ticket {ticket_id} has no recorded spec")
    text = await BlobStore(cfg.blob_dir).get_text(session, run.response_blob)
    contract = classify(text)
    if not isinstance(contract, SpecContract):
        raise NotFoundError(f"ticket {ticket_id} has no recorded spec")
    return contract.model_dump(mode="json")


@router.get("/{ticket_id}/diff")
async def get_ticket_diff(ticket_id: str, session: SessionDep, cfg: SettingsDep) -> dict[str, str]:
    """Return the ticket worktree diff as inert text for the cockpit."""
    ticket = await TicketService(session).get(ticket_id)
    repo = await session.get(Repository, ticket.repo_id)
    if repo is None:
        return {"diff": ""}
    try:
        worktree = WorktreeManager(Path(repo.local_path), Path(cfg.worktree_root)).get(ticket_id)
        return {"diff": worktree.diff() if worktree is not None else ""}
    except Exception:  # noqa: BLE001 - a missing worktree is an empty diff for the UI
        return {"diff": ""}


@router.post("/{ticket_id}/transition", response_model=TransitionOut)
async def transition_ticket(
    ticket_id: str,
    body: TransitionRequest,
    session: SessionDep,
    cfg: SettingsDep,
    _human: HumanDep,
) -> TransitionOut:
    """Move a ticket to another state.

    This is the only endpoint that changes ``status``, and it cannot bypass the
    state machine: an illegal edge or an unauthorised role is a 409, and the
    transition's audit row is written in the same transaction.

    A transition claiming the human actor must present the operator token. The
    ``actor`` field is what the caller says it is, so without this check the human-only
    edges -- most importantly the merge approval -- would be open to any client that
    typed the right word.
    """
    dst = TicketState(body.to)
    result = await TicketService(session).transition(
        ticket_id,
        dst,
        actor=body.actor,
        reason=body.reason,
    )
    if dst in {TicketState.SPEC_APPROVED, TicketState.SPEC_DRAFTING, TicketState.BUILDING}:
        from studio_orchestrator.queue import DurableQueue

        await DurableQueue(session).enqueue(ticket_id)
    return TransitionOut(
        id=result.ticket.id,
        status=result.ticket.status,
        from_state=result.src.value,
        to_state=result.dst.value,
        event=result.event,
        audit_seq=result.seq,
    )


@router.get("/{ticket_id}/moves", response_model=LegalMovesOut)
async def legal_moves(
    ticket_id: str,
    session: SessionDep,
    actor: Annotated[str, Query(description="Role asking what it may do")] = "human",
) -> LegalMovesOut:
    """What this actor may do next. Lets the UI offer only legal actions."""
    service = TicketService(session)
    ticket = await service.get(ticket_id)
    return LegalMovesOut(
        ticket_id=ticket.id,
        status=ticket.status,
        actor=actor,
        moves=await service.legal_moves(ticket_id, role=actor),
    )
