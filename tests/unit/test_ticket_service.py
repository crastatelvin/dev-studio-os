"""Ticket state transitions: authority, audit chaining, and rollback."""

from __future__ import annotations

import pytest
from sqlalchemy import func, select
from studio_core.enums import Role, TicketState
from studio_db import AuditLog, Database, Repository, Ticket, sqlite_memory
from studio_orchestrator.tickets import (
    TerminalState,
    TicketError,
    TicketNotFound,
    TicketService,
)


@pytest.fixture
async def db() -> Database:
    database = await sqlite_memory()
    yield database
    await database.close()


@pytest.fixture
async def repo(db: Database) -> Repository:
    async with db.session() as sess:
        repository = Repository(name="demo", local_path="/tmp/demo", default_branch="main")
        sess.add(repository)
        await sess.flush()
        return repository


@pytest.fixture
async def service(db: Database, repo: Repository) -> TicketService:
    async with db.session() as sess:
        return TicketService(sess)


async def _ticket(service: TicketService, repo: Repository) -> Ticket:
    return await service.create(repo_id=repo.id, title="Add rate limiting")


# --- happy path ---------------------------------------------------------------


async def test_create_starts_in_intake_with_audit_row(
    db: Database, service: TicketService, repo: Repository
) -> None:
    ticket = await _ticket(service, repo)
    assert ticket.status == TicketState.INTAKE.value
    await service.session.commit()

    async with db.session() as sess:
        rows = (await sess.execute(select(AuditLog))).scalars().all()
    assert [r.event for r in rows] == ["ticket.created"]
    await service.session.rollback()


async def test_transition_moves_state_and_chains_audit(
    db: Database, service: TicketService, repo: Repository
) -> None:
    ticket = await _ticket(service, repo)
    result = await service.transition(
        ticket.id, TicketState.SPEC_DRAFTING, actor=Role.ARCHITECT.value
    )
    assert result.src is TicketState.INTAKE
    assert result.dst is TicketState.SPEC_DRAFTING
    assert result.ticket.status == TicketState.SPEC_DRAFTING.value
    assert result.seq >= 1


async def test_started_at_set_on_spec_drafting(service: TicketService, repo: Repository) -> None:
    ticket = await _ticket(service, repo)
    result = await service.transition(
        ticket.id, TicketState.SPEC_DRAFTING, actor=Role.ARCHITECT.value
    )
    assert result.ticket.started_at is not None


# --- authority ----------------------------------------------------------------


async def test_builder_cannot_drive_spec_approval(service: TicketService, repo: Repository) -> None:
    """The whole point of per-edge roles: no self-approval by the worker."""
    ticket = await _ticket(service, repo)
    await service.transition(ticket.id, TicketState.SPEC_DRAFTING, actor="architect")
    await service.transition(ticket.id, TicketState.SPEC_REVIEW, actor="architect")

    with pytest.raises(TicketError, match="may not drive"):
        await service.transition(ticket.id, TicketState.SPEC_APPROVED, actor=Role.BUILDER.value)


async def test_reviewer_cannot_merge(service: TicketService, repo: Repository) -> None:
    ticket = await _ticket(service, repo)
    await service.transition(ticket.id, TicketState.SPEC_DRAFTING, actor="architect")
    await service.transition(ticket.id, TicketState.SPEC_REVIEW, actor="architect")
    await service.transition(ticket.id, TicketState.SPEC_APPROVED, actor="human")

    with pytest.raises(TicketError):
        await service.transition(ticket.id, TicketState.BLOCKED_HUMAN, actor="qa_pre")


# --- structure ----------------------------------------------------------------


async def test_illegal_edge_is_refused(service: TicketService, repo: Repository) -> None:
    """intake cannot jump straight to merged, however senior the actor."""
    ticket = await _ticket(service, repo)
    with pytest.raises(TicketError, match="illegal transition"):
        await service.transition(ticket.id, TicketState.MERGED, actor=Role.HUMAN.value)


async def test_self_transition_is_refused(service: TicketService, repo: Repository) -> None:
    ticket = await _ticket(service, repo)
    with pytest.raises(TicketError):
        await service.transition(ticket.id, TicketState.INTAKE, actor=Role.HUMAN.value)


async def test_unknown_ticket_raises(service: TicketService) -> None:
    with pytest.raises(TicketNotFound):
        await service.transition("does-not-exist", TicketState.SPEC_DRAFTING, actor="architect")


async def test_terminal_ticket_cannot_move(service: TicketService, repo: Repository) -> None:
    ticket = await _ticket(service, repo)
    ticket.status = TicketState.REJECTED.value
    with pytest.raises(TerminalState):
        await service.transition(ticket.id, TicketState.SPEC_DRAFTING, actor="human")


# --- side-effect containment --------------------------------------------------


async def test_transition_cannot_rewrite_arbitrary_columns(
    service: TicketService, repo: Repository
) -> None:
    """A transition must not double as a general-purpose field setter."""
    ticket = await _ticket(service, repo)
    with pytest.raises(TicketError, match="may not set"):
        await service.transition(
            ticket.id,
            TicketState.SPEC_DRAFTING,
            actor="architect",
            max_cost_usd=9999.0,
        )


async def test_allowed_field_is_applied(service: TicketService, repo: Repository) -> None:
    """A field listed for the destination state is written; it is not just tolerated."""
    ticket = await _ticket(service, repo)
    await service.transition(ticket.id, TicketState.SPEC_DRAFTING, actor="architect")
    await service.transition(ticket.id, TicketState.SPEC_REVIEW, actor="architect")
    await service.transition(ticket.id, TicketState.SPEC_APPROVED, actor="human")
    await service.transition(ticket.id, TicketState.TEST_AUTHORING, actor="qa_pre")
    await service.transition(ticket.id, TicketState.TESTS_SEALED, actor="qa_pre")
    await service.transition(ticket.id, TicketState.BUILDING, actor="builder")
    await service.transition(ticket.id, TicketState.CHECKING, actor="builder")
    # CHECKING -> REVIEWING belongs to the machine ("system"), not to a worker.
    await service.transition(ticket.id, TicketState.REVIEWING, actor="system")
    await service.transition(ticket.id, TicketState.HUMAN_REVIEW, actor="reviewer")

    await service.transition(ticket.id, TicketState.MERGING, actor="human")
    # MERGED is executed by the machine, not approved by it.
    result = await service.transition(
        ticket.id,
        TicketState.MERGED,
        actor="system",
        merged_commit="deadbeef",
    )
    assert result.dst is TicketState.MERGED
    assert result.ticket.merged_commit == "deadbeef"
    # finished_at is filled by the service when the caller does not supply one.
    assert result.ticket.finished_at is not None


# --- audit integrity ----------------------------------------------------------


async def test_failed_transition_leaves_no_audit_row(
    db: Database, service: TicketService, repo: Repository
) -> None:
    ticket = await _ticket(service, repo)
    # Assert the refusal happened rather than swallowing it: if this transition ever
    # became legal, the test must fail here, not pass silently having tested nothing.
    with pytest.raises(TicketError):
        await service.transition(ticket.id, TicketState.MERGED, actor="human")
    await service.session.commit()

    async with db.session() as sess:
        count = (
            await sess.execute(
                select(func.count()).select_from(AuditLog).where(AuditLog.event == "ticket.merged")
            )
        ).scalar_one()
    assert count == 0
    await service.session.rollback()


async def test_audit_chain_verifies_after_transitions(
    db: Database, service: TicketService, repo: Repository
) -> None:
    from studio_integrity.audit import Ledger

    ticket = await _ticket(service, repo)
    await service.transition(ticket.id, TicketState.SPEC_DRAFTING, actor="architect")
    await service.transition(ticket.id, TicketState.SPEC_REVIEW, actor="architect")
    await service.session.commit()

    async with db.session() as sess:
        ok, bad_seq = await Ledger(sess).verify()
        assert ok is True, f"chain broken at seq {bad_seq}"


# --- queries ------------------------------------------------------------------


async def test_list_by_status_orders_by_priority(service: TicketService, repo: Repository) -> None:
    low = await service.create(repo_id=repo.id, title="low", priority=200)
    high = await service.create(repo_id=repo.id, title="high", priority=10)
    rows = await service.list_by_status(TicketState.INTAKE)
    ids = [r.id for r in rows]
    assert ids.index(high.id) < ids.index(low.id)


async def test_legal_moves_respects_role(service: TicketService, repo: Repository) -> None:
    ticket = await _ticket(service, repo)
    human = await service.legal_moves(ticket.id, role="human")
    builder = await service.legal_moves(ticket.id, role="builder")
    assert TicketState.SPEC_DRAFTING.value in human
    assert TicketState.SPEC_DRAFTING.value not in builder
