"""Ticket state transitions -- the only sanctioned way a ticket changes status.

Design note (why this lives here and not in ``studio_db``):

A status column that anything can write is a status column that lies. Every write
to ``tickets.status`` goes through :class:`TicketService`, which does three things in
one transaction:

1. Rejects the write if the state machine has no edge for it (D-01/D-02).
2. Rejects the write if the acting role is not permitted on that edge -- so a
   Builder cannot approve its own spec, and a Reviewer cannot merge.
3. Appends the corresponding audit row in the same transaction, so state and
   history can never disagree.

If the audit append fails, the transition rolls back. An unaudited state change is
exactly the thing the ledger exists to make impossible.
"""

from __future__ import annotations

import datetime as dt
import hashlib
from dataclasses import dataclass
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from studio_core.enums import AuditEvent, Role, TicketState
from studio_core.errors import StudioError
from studio_core.transitions import IllegalTransitionError, allow_allowed_roles, edge, is_terminal
from studio_db.models import Ticket
from studio_integrity.audit import Ledger


class TicketError(StudioError):
    """A ticket operation was refused."""

    code = "studio.ticket"


class TicketNotFound(TicketError):
    """No ticket with that id."""

    code = "studio.ticket.not_found"


class TerminalState(TicketError):
    """The ticket is finished; nothing may move it further."""

    code = "studio.ticket.terminal"


@dataclass(frozen=True, slots=True)
class TransitionResult:
    """What a successful transition produced."""

    ticket: Ticket
    src: TicketState
    dst: TicketState
    event: str
    seq: int


# Fields a transition is allowed to set as a side effect of arriving in a state.
_STATE_ENTRY_FIELDS: dict[str, tuple[str, ...]] = {
    TicketState.SPEC_DRAFTING.value: ("started_at",),
    # Entering review means a spec now exists and a human must know who wrote it.
    # Provenance only: token counts and cost belong to the stage run, so recording
    # them here too would create a second, weaker copy of the same fact (D-10).
    TicketState.SPEC_REVIEW.value: ("model_id", "model_family", "provider"),
    # Sealing is where the acceptance tests become evidence: the digest and the
    # per-file manifest travel with the transition so the gate can verify the tree
    # it later runs is the one QA authored (DS-02).
    TicketState.TESTS_SEALED.value: ("seal_sha", "sealed_manifest", "sealed_at", "base_commit"),
    # A gate/Builder send-back records the failure that caused it so a second identical
    # failure can be recognised as STUCK without another model call.
    TicketState.BUILDING.value: ("last_error_hash", "last_error_text"),
    TicketState.MERGING.value: ("review_started_at",),
    TicketState.MERGED.value: ("merged_commit", "finished_at", "review_finished_at"),
    TicketState.REJECTED.value: ("finished_at",),
    # Parking a ticket is precisely the moment its last error becomes load-bearing, so
    # the diagnostic travels with the transition instead of being written around it.
    TicketState.BLOCKED_HUMAN.value: ("blocked_reason", "last_error_hash", "last_error_text"),
}


def _now() -> dt.datetime:
    return dt.datetime.now(dt.UTC)


class TicketService:
    """State changes for tickets, with the state machine as the gate."""

    def __init__(self, session: AsyncSession, ledger: Ledger | None = None) -> None:
        self.session = session
        self.ledger = ledger if ledger is not None else Ledger(session)

    async def get(self, ticket_id: str) -> Ticket:
        """Fetch a ticket or raise :class:`TicketNotFound`."""
        ticket = await self.session.get(Ticket, ticket_id)
        if ticket is None:
            raise TicketNotFound(f"no such ticket: {ticket_id}")
        return ticket

    async def create(
        self,
        *,
        repo_id: str,
        title: str,
        body: str = "",
        lane: str = "L1",
        priority: int = 100,
        risk_tier: str = "medium",
        max_cost_usd: float = 2.50,
        max_attempts: int = 3,
        max_diff_lines: int = 500,
        max_wall_minutes: int = 60,
        external_id: str | None = None,
    ) -> Ticket:
        """Insert a ticket in ``intake`` and record its creation."""
        ticket = Ticket(
            repo_id=repo_id,
            title=title,
            body=body,
            status=TicketState.INTAKE.value,
            lane=lane,
            priority=priority,
            risk_tier=risk_tier,
            max_cost_usd=max_cost_usd,
            max_attempts=max_attempts,
            max_diff_lines=max_diff_lines,
            max_wall_minutes=max_wall_minutes,
            external_id=external_id,
        )
        self.session.add(ticket)
        await self.session.flush()
        await self.ledger.append(
            AuditEvent.TICKET_CREATED.value,
            actor=Role.HUMAN.value,
            payload={"lane": lane, "priority": priority, "title_sha": _sha(title)},
            ticket_id=ticket.id,
        )
        return ticket

    async def transition(
        self,
        ticket_id: str,
        dst: TicketState,
        *,
        actor: str,
        reason: str | None = None,
        payload: dict[str, Any] | None = None,
        **fields: Any,
    ) -> TransitionResult:
        """Move a ticket to ``dst``, refusing anything the state machine forbids.

        ``actor`` is a :class:`Role` value. ``fields`` may only set columns that are
        meaningful for the destination state; arbitrary column writes are rejected so
        a transition cannot be used as a backdoor to rewrite ticket data.
        """
        ticket = await self.get(ticket_id)
        src = TicketState(ticket.status)

        if is_terminal(src):
            raise TerminalState(f"ticket {ticket_id} is already {src.value}")

        # Raises IllegalTransitionError when the edge does not exist at all.
        try:
            tr = edge(src, dst)
        except IllegalTransitionError as exc:
            raise TicketError(
                f"illegal transition {src.value} -> {dst.value} for ticket {ticket_id}"
            ) from exc

        # Raises IllegalTransitionError when the edge exists but the role may not take it.
        try:
            allow_allowed_roles(src, dst, actor)
        except IllegalTransitionError as exc:
            raise TicketError(
                f"role {actor!r} may not drive {src.value} -> {dst.value} on ticket {ticket_id}"
            ) from exc

        allowed = set(_STATE_ENTRY_FIELDS.get(dst.value, ()))
        unknown = set(fields) - allowed
        if unknown:
            raise TicketError(
                f"transition {src.value} -> {dst.value} may not set {sorted(unknown)}"
            )

        now = _now()
        ticket.status = dst.value
        for name, value in fields.items():
            setattr(ticket, name, value)

        # Wall-clock appetite (D-05) is measured from started_at. Leaving it NULL when
        # the ticket enters its first working state would make the deadline
        # unenforceable, so fill it here rather than trusting every caller to.
        if ticket.started_at is None and dst is not TicketState.INTAKE:
            ticket.started_at = now
        if dst is TicketState.MERGED and "finished_at" not in fields:
            ticket.finished_at = now

        # The audit row is appended *before* flushing the status change, and the
        # ledger's own flush carries both. Flushing the ticket first would mean a
        # committed status change with no audit row, which the database guard
        # refuses -- correctly -- so the two must enter the same flush.
        row = await self.ledger.append(
            tr.event,
            actor=actor,
            payload={
                "from": src.value,
                "to": dst.value,
                "reason_hash": _sha(reason) if reason else None,
                "reason": reason[:2000] if reason else None,
                **(payload or {}),
            },
            ticket_id=ticket.id,
        )
        return TransitionResult(ticket=ticket, src=src, dst=dst, event=tr.event, seq=row.seq)

    async def list_by_status(self, status: TicketState, *, limit: int = 50) -> list[Ticket]:
        """Tickets currently in ``status``, oldest-and-highest-priority first."""
        result = await self.session.execute(
            select(Ticket)
            .where(Ticket.status == status.value)
            .order_by(Ticket.priority.asc(), Ticket.created_at.asc())
            .limit(limit)
        )
        return list(result.scalars().all())

    async def legal_moves(self, ticket_id: str, *, role: str) -> list[str]:
        """Destination states this role may drive the ticket to, right now."""
        ticket = await self.get(ticket_id)
        src = TicketState(ticket.status)
        out: list[str] = []
        for candidate in TicketState:
            if candidate is src:
                continue
            try:
                allow_allowed_roles(src, candidate, role)
            except IllegalTransitionError:
                continue
            out.append(candidate.value)
        return out


def _sha(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()
