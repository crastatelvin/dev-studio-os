"""Database-level guard: ticket status may not change without an audit row.

The convention is that every status change goes through ``TicketService.transition``,
which writes the ticket and its audit row in one transaction. Conventions are not
enforcement. Code that assigns ``ticket.status`` directly -- a maintenance script, a
future endpoint, a fix applied by hand -- would desynchronise the ticket from the
ledger while the chain still verified, because the chain only covers rows that were
actually written.

This module installs a ``before_flush`` hook that runs inside the same transaction as
the write it inspects, so the audit row and the status change are accepted or refused
together. It is a session-level guard, not a database trigger: the check needs the
old value and the event label, and a trigger would bind the schema to one dialect.

Refusal raises :class:`StatusGuardError`. A legitimate bulk fix goes through
:func:`studio_integrity.maintenance.maintenance_change`, which still records an audit
row labelled ``maintenance:<reason>``, so the escape hatch leaves evidence.
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import event, inspect
from sqlalchemy.orm import Session
from studio_core.errors import ConflictError

from studio_db.models import AuditLog, Ticket

# Events that satisfy the guard even though they do not name the transition. A
# maintenance row still commits to the chain, so a bypass leaves evidence.
MAINTENANCE_PREFIX = "maintenance:"


class StatusGuardError(ConflictError):
    """A ticket's status changed without a matching audit row."""

    code = "studio.ticket.unaudited"


def _status_changes(session: Session) -> dict[str, tuple[str, str]]:
    """Map ticket id -> (old status, new status) for every dirty ticket."""
    changed: dict[str, tuple[str, str]] = {}
    for obj in session.dirty:
        if not isinstance(obj, Ticket):
            continue
        if not session.is_modified(obj, include_collections=False):
            continue
        attr = inspect(obj).attrs["status"]
        if not attr.history.has_changes():
            continue
        added = attr.history.added
        if not added:
            continue
        deleted = attr.history.deleted
        changed[obj.id] = (str(deleted[0]) if deleted else "", str(added[0]))
    return changed


def _pending_audit_events(session: Session) -> dict[str, set[str]]:
    """Ticket id -> event names among pending AuditLog rows in this session."""
    events: dict[str, set[str]] = {}
    for obj in session.new:
        if isinstance(obj, AuditLog):
            events.setdefault(obj.ticket_id or "", set()).add(obj.event)
    return events


def _satisfies(expected: str, seen: set[str]) -> bool:
    return expected in seen or any(e.startswith(MAINTENANCE_PREFIX) for e in seen)


def _guard(session: Session, _flush_context: Any, _instances: Any) -> None:
    changes = _status_changes(session)
    if not changes:
        return
    audited = _pending_audit_events(session)
    for ticket_id, (old, new) in changes.items():
        seen = audited.get(ticket_id, set())
        expected = f"{old}->{new}"
        if _satisfies(expected, seen):
            continue
        if not seen:
            raise StatusGuardError(
                f"ticket {ticket_id} status {old!r} -> {new!r} has no audit row; "
                "all status changes must go through TicketService.transition()"
            )
        raise StatusGuardError(
            f"ticket {ticket_id} status {old!r} -> {new!r} is audited as "
            f"{sorted(seen)}; expected event {expected!r}"
        )


def install_status_guard() -> None:
    """Attach the guard to every session. Idempotent."""
    if event.contains(Session, "before_flush", _guard):
        return
    event.listen(Session, "before_flush", _guard)


def remove_status_guard() -> None:
    """Detach the guard. Only for tests that deliberately bypass it."""
    if event.contains(Session, "before_flush", _guard):
        event.remove(Session, "before_flush", _guard)


def is_installed() -> bool:
    return bool(event.contains(Session, "before_flush", _guard))


__all__ = [
    "MAINTENANCE_PREFIX",
    "StatusGuardError",
    "install_status_guard",
    "is_installed",
    "remove_status_guard",
]
