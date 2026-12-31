"""Raising escalations, and answering them.

An escalation is the studio's only sanctioned way to stop and ask. It is a row rather
than a log line because it has a lifecycle: something opens it with a question and a set
of options, a human answers it, and the answer becomes precedent the next ticket can
read (D-18). A log line cannot be answered, so a question stored as a log line is
indistinguishable from a ticket nobody picked up.

Two invariants are enforced here rather than trusted to callers:

* **At most one open escalation per ticket and kind.** Retrying an ambiguous stage
  would otherwise open a second identical question and leave a human choosing between
  two rows that say the same thing. :func:`raise_escalation` returns the existing open
  row instead, so a retry is idempotent from the human's point of view.
* **An escalation is closed only by a human, with an answer.** There is no machine path
  that marks one ``answered`` -- the column is not a status the orchestrator can move,
  which is what makes its value evidence that somebody read the question.
"""

from __future__ import annotations

import datetime as dt

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from studio_core.enums import EscalationStatus
from studio_core.errors import StudioError
from studio_db.models import Escalation
from studio_employees.schemas import EscalationRequest

__all__ = ["EscalationError", "answer_escalation", "open_escalations", "raise_escalation"]


class EscalationError(StudioError):
    """An escalation could not be raised or answered as asked."""

    code = "studio.escalation"


async def raise_escalation(
    session: AsyncSession,
    *,
    ticket_id: str,
    request: EscalationRequest,
    context: dict[str, object] | None = None,
) -> Escalation:
    """Persist ``request`` as an open escalation, or return the one already open.

    ``request.options`` is stored as ``[{"index": i, "text": opt}]`` rather than the
    bare list, because ``recommended_index`` is an index into the options *as shown*,
    and a consumer that re-sorted a bare list would silently change which option the
    recommendation pointed at.
    """
    existing = await session.scalar(
        select(Escalation)
        .where(
            Escalation.ticket_id == ticket_id,
            Escalation.kind == request.kind.value,
            Escalation.status == EscalationStatus.OPEN.value,
        )
        .order_by(Escalation.created_at.desc())
        .limit(1)
    )
    if existing is not None:
        return existing

    row = Escalation(
        ticket_id=ticket_id,
        kind=request.kind.value,
        question=request.question,
        context={
            "recommendation": request.recommendation,
            "recommended_index": request.recommended_index,
            **(context or {}),
        },
        options=[{"index": i, "text": option} for i, option in enumerate(request.options)],
        status=EscalationStatus.OPEN.value,
    )
    session.add(row)
    await session.flush()
    return row


async def answer_escalation(
    session: AsyncSession,
    escalation_id: str,
    *,
    answer: str,
    answered_by: str,
    precedent_doc_path: str | None = None,
) -> Escalation:
    """Record a human's answer and close the escalation.

    ``answered_by`` is required and non-empty: an answer with no author is not
    precedent, and D-18 promotes exactly these rows into the Architect's context.
    """
    if not answered_by.strip():
        raise EscalationError("an escalation answer must name who gave it")

    row = await session.get(Escalation, escalation_id)
    if row is None:
        raise EscalationError(f"no escalation {escalation_id}")
    if row.status != EscalationStatus.OPEN.value:
        raise EscalationError(
            f"escalation {escalation_id} is already {row.status}; reopen is not supported"
        )

    row.status = EscalationStatus.ANSWERED.value
    row.human_answer = answer
    row.answered_by = answered_by
    row.answered_at = dt.datetime.now(dt.UTC)
    row.precedent_doc_path = precedent_doc_path
    await session.flush()
    return row


async def open_escalations(session: AsyncSession) -> list[Escalation]:
    """Every open escalation, oldest first -- the human's queue."""
    rows = await session.scalars(
        select(Escalation)
        .where(Escalation.status == EscalationStatus.OPEN.value)
        .order_by(Escalation.created_at.asc())
    )
    return list(rows)
