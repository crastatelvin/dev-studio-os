"""Stacked-PR auto-splitter (D-4.5).

When the Architect estimates more than 500 changed lines, one ticket would breach the
appetite before it could land. Instead of refusing the work, the parent is split into
an ordered stack of PR-sized sub-tickets:

* every child points at the parent (``parent_ticket_id``);
* every child after the first names its predecessor in ``depends_on_ticket_id`` so the
  scheduler cannot start PR 2/3 before PR 1/3 has merged;
* the titles carry the ``PR i/n`` order and the body carries that slice's requirements.

Splitting is idempotent: asking twice for the same parent returns the existing stack.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from studio_db.models import Ticket
from studio_employees.schemas import Requirement, SpecContract

from studio_orchestrator.tickets import TicketService

LOC_SPLIT_THRESHOLD = 500
MAX_STACKED_PARTS = 5


@dataclass(frozen=True, slots=True)
class SplitSlice:
    index: int
    total: int
    title: str
    body: str
    requirement_ids: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class SplitPlan:
    parent_ticket_id: str
    slices: tuple[SplitSlice, ...]

    @property
    def needed(self) -> bool:
        return len(self.slices) > 1


def should_split(spec: SpecContract, *, threshold: int = LOC_SPLIT_THRESHOLD) -> bool:
    """True when the Architect's estimate or explicit flag demands a stack."""
    return spec.split_required or spec.estimated_loc > threshold


def _requirement_lines(requirements: list[Requirement]) -> str:
    if not requirements:
        return "- Complete the remaining scope of the parent goal."
    return "\n".join(f"- {r.id}: {r.text} (check: {r.observable_check})" for r in requirements)


def plan_split(
    parent: Ticket,
    spec: SpecContract,
    *,
    threshold: int = LOC_SPLIT_THRESHOLD,
    max_parts: int = MAX_STACKED_PARTS,
) -> SplitPlan | None:
    """Split a large spec into ordered slices, or return None if it fits one PR."""
    if not should_split(spec, threshold=threshold):
        return None
    desired = math.ceil(spec.estimated_loc / threshold) if spec.estimated_loc > threshold else 2
    total = max(2, min(max_parts, desired))
    groups: list[list[Requirement]] = [spec.requirements[i::total] for i in range(total)]
    slices: list[SplitSlice] = []
    for i, requirements in enumerate(groups, start=1):
        ids = ", ".join(r.id for r in requirements) or "remainder"
        dependency = "the previous slice in this stack" if i > 1 else "nothing (first slice)"
        body = (
            f"Stacked PR {i}/{total} of parent ticket {parent.id}.\n\n"
            f"Goal: {spec.goal}\n\n"
            f"Requirements for this slice:\n{_requirement_lines(requirements)}\n\n"
            f"Slice: PR {i}/{total} covering {ids}.\n"
            f"Allowed paths: {', '.join(spec.allowed_paths)}\n"
            f"Depends on: {dependency}\n"
        )
        slices.append(
            SplitSlice(
                index=i,
                total=total,
                title=f"{parent.title} (PR {i}/{total})",
                body=body,
                requirement_ids=tuple(r.id for r in requirements),
            )
        )
    return SplitPlan(parent_ticket_id=parent.id, slices=tuple(slices))


async def split_ticket(
    session: AsyncSession,
    parent: Ticket,
    spec: SpecContract,
    *,
    threshold: int = LOC_SPLIT_THRESHOLD,
    max_parts: int = MAX_STACKED_PARTS,
) -> list[Ticket]:
    """Create (or return) the ordered child tickets for a large parent.

    Returns an empty list when the spec fits one PR. Each child's dependency points at
    the previous child, so only PR 1/n is initially admissible.
    """
    plan = plan_split(parent, spec, threshold=threshold, max_parts=max_parts)
    if plan is None:
        return []
    existing = list(
        await session.scalars(
            select(Ticket)
            .where(Ticket.parent_ticket_id == parent.id)
            .order_by(Ticket.stack_index.asc())
        )
    )
    if existing:
        return existing

    service = TicketService(session)
    created: list[Ticket] = []
    previous: Ticket | None = None
    for slice_ in plan.slices:
        child = await service.create(
            repo_id=parent.repo_id,
            title=slice_.title,
            body=slice_.body,
            lane=parent.lane,
            priority=parent.priority,
            risk_tier=parent.risk_tier,
            max_cost_usd=float(parent.max_cost_usd),
            max_attempts=parent.max_attempts,
            max_diff_lines=parent.max_diff_lines,
            max_wall_minutes=parent.max_wall_minutes,
            external_id=f"{parent.external_id or parent.id}:pr-{slice_.index}",
        )
        child.parent_ticket_id = parent.id
        child.depends_on_ticket_id = previous.id if previous is not None else None
        child.stack_index = slice_.index
        child.stack_total = slice_.total
        await session.flush()
        created.append(child)
        previous = child
    return created


__all__ = [
    "LOC_SPLIT_THRESHOLD",
    "MAX_STACKED_PARTS",
    "SplitPlan",
    "SplitSlice",
    "plan_split",
    "should_split",
    "split_ticket",
]
