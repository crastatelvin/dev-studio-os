"""The status guard's job: a status change is never accepted without its audit row.

These tests deliberately reach around ``TicketService``, because that is the only
place the guard earns its keep. A test that drove every change through the service
would pass even if the hook did nothing.
"""

from __future__ import annotations

import pytest
from sqlalchemy import update
from studio_core.enums import TicketState
from studio_db import Database, Repository, sqlite_memory
from studio_db.guards import StatusGuardError, is_installed
from studio_db.models import AuditLog, Ticket
from studio_integrity.audit import Ledger
from studio_integrity.maintenance import maintenance_change
from studio_orchestrator.tickets import TicketService


@pytest.fixture
async def db() -> Database:
    database = await sqlite_memory()
    yield database
    await database.close()


@pytest.fixture
async def ticket(db: Database) -> Ticket:
    async with db.session() as session:
        repo = Repository(name="guard", local_path="/tmp/guard-repo")
        session.add(repo)
        await session.flush()
        return await TicketService(session).create(repo_id=repo.id, title="guarded")


def test_guard_is_installed(db: Database) -> None:
    assert is_installed()


async def test_direct_status_assignment_is_refused(db: Database, ticket: Ticket) -> None:
    """The whole point: a bypass write cannot commit."""
    with pytest.raises(StatusGuardError):
        async with db.session() as session:
            row = await session.get(Ticket, ticket.id)
            assert row is not None
            row.status = TicketState.MERGED.value


async def test_refused_write_leaves_the_ticket_untouched(db: Database, ticket: Ticket) -> None:
    with pytest.raises(StatusGuardError):
        async with db.session() as session:
            row = await session.get(Ticket, ticket.id)
            assert row is not None
            row.status = TicketState.MERGED.value

    async with db.session() as session:
        fresh = await session.get(Ticket, ticket.id)
        assert fresh is not None
        assert fresh.status == TicketState.INTAKE.value


async def test_mislabeled_audit_row_is_refused(db: Database, ticket: Ticket) -> None:
    """An audit row for the ticket is not enough; it has to name the change."""
    with pytest.raises(StatusGuardError, match="expected event"):
        async with db.session() as session:
            row = await session.get(Ticket, ticket.id)
            assert row is not None
            row.status = TicketState.SPEC_DRAFTING.value
            session.add(
                AuditLog(
                    ticket_id=ticket.id,
                    event="something.else",
                    actor="human",
                    payload={},
                    prev_hash="0" * 64,
                    row_hash="1" * 64,
                )
            )


async def test_correctly_labelled_row_is_accepted(db: Database, ticket: Ticket) -> None:
    """The guard is not a blanket refusal: the honest shape passes."""
    async with db.session() as session:
        row = await session.get(Ticket, ticket.id)
        assert row is not None
        row.status = TicketState.SPEC_DRAFTING.value
        session.add(
            AuditLog(
                ticket_id=ticket.id,
                event="INTAKE->SPEC_DRAFTING",
                actor="architect",
                payload={},
                prev_hash="0" * 64,
                row_hash="1" * 64,
            )
        )
        await session.commit()

    async with db.session() as session:
        fresh = await session.get(Ticket, ticket.id)
        assert fresh is not None
        assert fresh.status == TicketState.SPEC_DRAFTING.value


async def test_service_transition_still_passes(db: Database, ticket: Ticket) -> None:
    async with db.session() as session:
        result = await TicketService(session).transition(
            ticket.id, TicketState.SPEC_DRAFTING, actor="architect"
        )
        assert result.dst is TicketState.SPEC_DRAFTING

    async with db.session() as session:
        fresh = await session.get(Ticket, ticket.id)
        assert fresh is not None
        assert fresh.status == TicketState.SPEC_DRAFTING.value


async def test_chain_still_verifies_after_a_transition(db: Database, ticket: Ticket) -> None:
    """The guard must not have broken the ledger it depends on."""
    async with db.session() as session:
        await TicketService(session).transition(
            ticket.id, TicketState.SPEC_DRAFTING, actor="architect"
        )
    async with db.session() as session:
        ok, bad = await Ledger(session).verify()
        assert ok, f"chain broken at seq {bad}"


async def test_bulk_update_statement_is_outside_the_guard(db: Database, ticket: Ticket) -> None:
    """Documented limit: a raw UPDATE bypasses the ORM hook entirely.

    This is asserted, not wished away: the guard protects application paths, and the
    ledger's own verification is what catches out-of-band edits.
    """
    async with db.session() as session:
        await session.execute(update(Ticket).where(Ticket.id == ticket.id).values(status="MERGED"))
        await session.commit()

    async with db.session() as session:
        fresh = await session.get(Ticket, ticket.id)
        assert fresh is not None
        # Written, but unaudited -- exactly why the escape hatch has to be explicit.
        assert fresh.status == "MERGED"


async def test_maintenance_escape_hatch_is_audited(db: Database, ticket: Ticket) -> None:
    """The sanctioned way to make a bulk correction: it records what it did."""

    async with db.session() as session:
        row = await session.get(Ticket, ticket.id)
        assert row is not None
        async with maintenance_change(session, ticket.id, reason="repair"):
            row.status = TicketState.REJECTED.value
        await session.commit()

    async with db.session() as session:
        fresh = await session.get(Ticket, ticket.id)
        assert fresh is not None
        assert fresh.status == TicketState.REJECTED.value
        events = [r.event for r in await Ledger(session).rows_for_ticket(ticket.id)]
        assert any(e.startswith("maintenance:") for e in events)
