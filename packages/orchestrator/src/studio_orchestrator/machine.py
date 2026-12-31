"""The Orchestrator's ticket machine: one entry point that moves a ticket one stage (D-2.8).

The state machine in :mod:`studio_core.transitions` says which edges are legal; this
module says which employee acts on the current state. Each call to :meth:`TicketMachine.step`
looks at the ticket's *actual* state, dispatches the one employee that owns the next
move, and returns what it produced. A state a human owns (``SPEC_REVIEW``,
``HUMAN_REVIEW``) or the gate owns (``CHECKING``) has no machine step -- :meth:`step`
stops there rather than deciding for them.

Every move still goes through :class:`TicketService`, so the audit ledger is written
exactly as it is for any other transition; the machine has no back door to the status
column.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from studio_core.config import Settings
from studio_core.enums import Role, StageOutcome, TicketState
from studio_core.errors import StudioError
from studio_core.tracing import span
from studio_db.blobstore import BlobStore
from studio_db.models import StageRun
from studio_employees.architect import Architect
from studio_employees.builder import Builder
from studio_employees.qa import SealedTestAuthor
from studio_employees.schemas import SpecContract
from studio_employees.spec_guard import classify
from studio_routing.provider import Provider
from studio_routing.retry import RetryPolicy

from studio_orchestrator.tickets import TicketService

#: The states a machine employee acts on, and which employee that is. Every other
#: state belongs to a human (SPEC_REVIEW, HUMAN_REVIEW) or to a non-model step
#: (CHECKING's gate, MERGING's commit), so the machine stops there.
STAGE_FOR_STATE: dict[TicketState, str] = {
    TicketState.INTAKE: "architect",
    # A human answer to an escalation resumes drafting from SPEC_DRAFTING
    # (BLOCKED_HUMAN -> SPEC_DRAFTING), so the architect owns that state too.
    TicketState.SPEC_DRAFTING: "architect",
    TicketState.SPEC_APPROVED: "qa_pre",
    TicketState.TESTS_SEALED: "builder",
}

#: States the machine may stop in without treating that as a failure.
STOP_STATES: frozenset[TicketState] = frozenset(
    {
        TicketState.SPEC_REVIEW,
        TicketState.CHECKING,
        TicketState.HUMAN_REVIEW,
        TicketState.MERGED,
        TicketState.REJECTED,
        TicketState.REVERTED,
    }
)


class MachineError(StudioError):
    """The machine cannot take a step from this ticket's current state."""

    code = "studio.machine"


def stage_for(state: TicketState) -> str | None:
    """The employee that owns the next move from ``state``, or ``None`` if none does."""
    return STAGE_FOR_STATE.get(state)


@dataclass(frozen=True, slots=True)
class StepOutcome:
    """What one machine step did: which stage ran and where the ticket now sits."""

    ticket_id: str
    stage: str
    state_before: TicketState
    state_after: TicketState
    result: Any


class TicketMachine:
    """Drives a ticket through the machine-owned stages of the pipeline."""

    def __init__(
        self,
        session: AsyncSession,
        *,
        settings: Settings,
        provider: Provider,
        blobs: BlobStore,
        worktree: Path,
        runner: Any = None,
        retry: RetryPolicy | None = None,
    ) -> None:
        self.session = session
        self.settings = settings
        self.provider = provider
        self.blobs = blobs
        self.worktree = Path(worktree)
        self.runner = runner
        self.retry = retry
        self.tickets = TicketService(session)

    async def state(self, ticket_id: str) -> TicketState:
        ticket = await self.tickets.get(ticket_id)
        return TicketState(ticket.status)

    async def latest_spec(self, ticket_id: str) -> SpecContract:
        """Recover the approved spec from the Architect's last successful run.

        The spec is not stored as a column: the stage run's response blob is the
        record of what was approved, and re-parsing it here keeps one source of truth
        instead of a second copy that could drift.
        """
        run = await self.session.scalar(
            select(StageRun)
            .where(
                StageRun.ticket_id == ticket_id,
                StageRun.role == Role.ARCHITECT.value,
                StageRun.outcome == StageOutcome.OK.value,
            )
            .order_by(StageRun.created_at.desc())
            .limit(1)
        )
        if run is None or run.response_blob is None:
            raise MachineError(f"ticket {ticket_id} has no recorded Architect spec")
        text = await self.blobs.get_text(self.session, run.response_blob)
        contract = classify(text)
        if not isinstance(contract, SpecContract):
            raise MachineError(f"the recorded Architect answer for {ticket_id} is not a spec")
        return contract

    async def step(self, ticket_id: str) -> StepOutcome:
        """Run the one employee that owns the next move, or stop at a human-owned state."""
        before = await self.state(ticket_id)
        stage = stage_for(before)
        if stage is None:
            raise MachineError(
                f"no machine step from {before.value}; this state is not the machine's"
            )
        with span(
            "stage_run",
            {
                "studio.ticket_id": ticket_id,
                "studio.stage": stage,
                "studio.state_before": before.value,
            },
        ):
            if stage == "architect":
                return await self._architect(ticket_id, before)
            if stage == "qa_pre":
                return await self._qa_pre(ticket_id, before)
            return await self._builder(ticket_id, before)

    async def advance(self, ticket_id: str, *, max_steps: int = 8) -> StepOutcome | None:
        """Step until the ticket reaches a state the machine does not own.

        Returns the last step taken, or ``None`` when the ticket was already parked at
        a human-owned state. A bounded loop rather than ``while True``: a dispatch bug
        that never leaves ``BUILDING`` would otherwise spin until the wall clock hits
        the ticket's deadline.
        """
        last: StepOutcome | None = None
        for _ in range(max_steps):
            state = await self.state(ticket_id)
            if stage_for(state) is None:
                return last
            last = await self.step(ticket_id)
        raise MachineError(f"ticket {ticket_id} did not settle within {max_steps} steps")

    async def _architect(self, ticket_id: str, before: TicketState) -> StepOutcome:
        architect = Architect(
            self.session,
            settings=self.settings,
            provider=self.provider,
            blobs=self.blobs,
            retry=self.retry,
        )
        result = await architect.run(ticket_id)
        after = await self.state(ticket_id)
        return StepOutcome(
            ticket_id=ticket_id,
            stage="architect",
            state_before=before,
            state_after=after,
            result=result,
        )

    async def _qa_pre(self, ticket_id: str, before: TicketState) -> StepOutcome:
        if self.runner is None:
            raise MachineError("the QA stage needs a test runner to prove the tests fail")
        spec = await self.latest_spec(ticket_id)
        author = SealedTestAuthor(
            self.session,
            settings=self.settings,
            provider=self.provider,
            blobs=self.blobs,
            worktree=self.worktree,
            runner=self.runner,
            retry=self.retry,
        )
        result = await author.run(ticket_id, spec)
        after = await self.state(ticket_id)
        return StepOutcome(
            ticket_id=ticket_id,
            stage="qa_pre",
            state_before=before,
            state_after=after,
            result=result,
        )

    async def _builder(self, ticket_id: str, before: TicketState) -> StepOutcome:
        if self.runner is None:
            raise MachineError("the Builder stage needs a test runner to verify the sealed tests")
        spec = await self.latest_spec(ticket_id)
        builder = Builder(
            self.session,
            settings=self.settings,
            provider=self.provider,
            blobs=self.blobs,
            worktree=self.worktree,
            runner=self.runner,
            retry=self.retry,
        )
        result = await builder.run(ticket_id, spec)
        after = await self.state(ticket_id)
        return StepOutcome(
            ticket_id=ticket_id,
            stage="builder",
            state_before=before,
            state_after=after,
            result=result,
        )


__all__ = [
    "STAGE_FOR_STATE",
    "STOP_STATES",
    "MachineError",
    "StepOutcome",
    "TicketMachine",
    "stage_for",
]
