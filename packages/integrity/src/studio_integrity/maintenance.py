"""The sanctioned way to change a ticket's status outside the state machine.

The status guard in ``studio_db.guards`` refuses a status change that has no audit
row, which is what keeps the ticket table and the ledger from drifting apart. Real
operations occasionally need a change the state machine would not allow -- repairing
a ticket stuck by a bug, replaying a lost merge, correcting a wrong lane. Refusing
those outright would push operators to raw SQL, where nothing is recorded at all.

This module lives in ``studio_integrity`` rather than in the db package because it
needs the ledger, and the ledger depends on the db package. Keeping the arrow one-way
(integrity -> db) is why the guard itself only knows the event *prefix* to accept.

A maintenance change is still provable after the fact: the row hashes into the same
chain, so ``Ledger.verify`` covers it exactly like a transition. The difference is
that it did not have to be a legal edge.
"""

from __future__ import annotations

import contextlib
from collections.abc import AsyncIterator

from sqlalchemy import inspect, select
from sqlalchemy.ext.asyncio import AsyncSession
from studio_db.guards import MAINTENANCE_PREFIX
from studio_db.models import Ticket

from studio_integrity.audit import Ledger


async def _status_of(session: AsyncSession, ticket_id: str) -> str | None:
    """Current status of a ticket as this transaction sees it.

    A loaded ORM object wins, because its pending change is not in the database yet and
    is what this transaction will write. Otherwise the row is read: the identity map only
    holds objects that went through the ORM, so a status written with a bulk ``UPDATE``
    -- the very kind of correction this helper exists to sanction -- used to be invisible
    here. The block then looked like it changed nothing, recorded nothing, and the caller
    was left believing an unaudited change had been audited.
    """
    for obj in session.identity_map.values():
        if isinstance(obj, Ticket) and obj.id == ticket_id:
            return str(inspect(obj).attrs["status"].value)
    row = (await session.execute(select(Ticket.status).where(Ticket.id == ticket_id))).first()
    return None if row is None else str(row[0])


@contextlib.asynccontextmanager
async def maintenance_change(
    session: AsyncSession, ticket_id: str, *, reason: str
) -> AsyncIterator[None]:
    """Allow one status change outside the state machine, and record it.

    Usage::

        async with maintenance_change(session, ticket_id, reason="repair"):
            ticket.status = "REJECTED"
        await session.commit()

    The audit row is appended on exit, so the guard sees it in the same flush as the
    change. If the block makes no status change, nothing is recorded -- an empty
    maintenance block is a no-op, not a free pass.

    ``reason`` is required and non-empty: an unexplained bypass is exactly what this
    exists to prevent, so there is no default.
    """
    if not reason or not reason.strip():
        raise ValueError("maintenance_change requires a non-empty reason")

    before = await _status_of(session, ticket_id)
    yield
    after = await _status_of(session, ticket_id)

    if before is None or after is None or before == after:
        return

    await Ledger(session).append(
        f"{MAINTENANCE_PREFIX}{reason.strip()}",
        actor="human",
        payload={"from": before, "to": after, "reason": reason.strip()},
        ticket_id=ticket_id,
    )


__all__ = ["maintenance_change"]
