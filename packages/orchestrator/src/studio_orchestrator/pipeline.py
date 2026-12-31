"""The offline end-to-end pipeline (D-2.10): INTAKE to HUMAN_REVIEW with no network.

The pipeline is the loop the CLI runs: it hands the ticket to the machine stage for the
current state, runs the gate where the gate owns the move, and stops at the human gate
with a PR packet ready to read. An offline demo may pass ``auto_approve=True`` so the
single human-only step (spec approval) is recorded as a human decision in the audit
ledger rather than silently skipped.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession
from studio_core.config import Settings
from studio_core.enums import Role, TicketState
from studio_core.errors import StudioError, TamperDetectedError
from studio_core.tracing import span
from studio_db.blobstore import BlobStore
from studio_employees.reviewer import Reviewer
from studio_employees.schemas import CheckProof, DiffStats, PRPacket, SpecContract
from studio_employees.scribe import Scribe
from studio_evals.gate import Gate, default_python_specs
from studio_integrity.seal import verify_seal
from studio_routing.provider import Provider
from studio_workspace.git import changed_files, diff_text, numstat

from studio_orchestrator.machine import TicketMachine, stage_for
from studio_orchestrator.tickets import TicketService


class PipelineError(StudioError):
    code = "studio.pipeline"


@dataclass
class PipelineResult:
    ticket_id: str
    state: TicketState
    stages: list[str] = field(default_factory=list)
    packet: PRPacket | None = None
    review_summary: str = ""


class Pipeline:
    """Drives a ticket through every machine-owned stage until a human gate."""

    def __init__(
        self,
        session: AsyncSession,
        *,
        settings: Settings,
        provider: Provider,
        blobs: BlobStore,
        worktree: Path,
        runner: Any,
        auto_approve: bool = False,
    ) -> None:
        self.session = session
        self.settings = settings
        self.provider = provider
        self.blobs = blobs
        self.worktree = Path(worktree)
        self.runner = runner
        self.auto_approve = auto_approve
        self.tickets = TicketService(session)
        self._gate_checks: list[CheckProof] = []
        self._gate_summary = ""
        self._review_summary = ""

    async def run(self, ticket_id: str, *, max_steps: int = 20) -> PipelineResult:
        with span("ticket", {"studio.ticket_id": ticket_id}):
            return await self._run_steps(ticket_id, max_steps=max_steps)

    async def _run_steps(self, ticket_id: str, *, max_steps: int) -> PipelineResult:
        machine = TicketMachine(
            self.session,
            settings=self.settings,
            provider=self.provider,
            blobs=self.blobs,
            worktree=self.worktree,
            runner=self.runner,
        )
        stages: list[str] = []
        for _ in range(max_steps):
            state = await machine.state(ticket_id)
            if stage_for(state) is not None:
                outcome = await machine.step(ticket_id)
                stages.append(outcome.stage)
                continue
            if state is TicketState.SPEC_REVIEW and self.auto_approve:
                await self.tickets.transition(
                    ticket_id,
                    TicketState.SPEC_APPROVED,
                    actor=Role.HUMAN.value,
                    reason="offline demo auto-approval",
                )
                stages.append("approve-spec")
                continue
            if state is TicketState.CHECKING:
                passed = await self._run_gate(ticket_id)
                stages.append("gate" if passed else "gate-red")
                continue
            if state is TicketState.REVIEWING:
                await self._review(ticket_id)
                stages.append("reviewer")
                continue
            if state is TicketState.HUMAN_REVIEW:
                packet = await self._scribe(ticket_id)
                return PipelineResult(
                    ticket_id=ticket_id,
                    state=state,
                    stages=[*stages, "scribe"],
                    packet=packet,
                    review_summary=self._review_summary,
                )
            return PipelineResult(ticket_id=ticket_id, state=state, stages=stages)
        raise PipelineError(f"ticket {ticket_id} did not settle within {max_steps} steps")

    async def _spec(self, ticket_id: str) -> SpecContract:
        return await TicketMachine(
            self.session,
            settings=self.settings,
            provider=self.provider,
            blobs=self.blobs,
            worktree=self.worktree,
        ).latest_spec(ticket_id)

    async def _run_gate(self, ticket_id: str) -> bool:
        ticket = await self.tickets.get(ticket_id)
        if ticket.seal_sha is not None:
            try:
                verify_seal(self.worktree, ticket.seal_sha)
            except TamperDetectedError as exc:
                await self.tickets.transition(
                    ticket_id,
                    TicketState.BLOCKED_TAMPER,
                    actor=Role.INTEGRITY.value,
                    reason=str(exc)[:500],
                )
                raise PipelineError(f"seal mismatch on ticket {ticket_id}: {exc}") from exc
        gate = Gate(runner=self.runner, worktree=self.worktree, specs=default_python_specs())
        results = await gate.run()
        passed = Gate.verdict(results)
        self._gate_summary = "\n".join(
            f"- {r.name}: {r.status.value} exit_code={r.exit_code}" for r in results
        )
        self._gate_checks = [
            CheckProof(
                name=r.name,
                status=r.status,
                exit_code=r.exit_code,
                log_sha=r.output_sha256 or "0" * 7,
            )
            for r in results
        ]
        if passed:
            await self.tickets.transition(
                ticket_id,
                TicketState.REVIEWING,
                actor=Role.SYSTEM.value,
                reason="gate green",
            )
        else:
            await self.tickets.transition(
                ticket_id,
                TicketState.BUILDING,
                actor=Role.SYSTEM.value,
                reason="gate failed",
            )
        return passed

    async def _review(self, ticket_id: str) -> None:
        ticket = await self.tickets.get(ticket_id)
        spec = await self._spec(ticket_id)
        base = ticket.base_commit or "HEAD"
        diff = diff_text(self.worktree, base)
        reviewer = Reviewer(
            self.session,
            settings=self.settings,
            provider=self.provider,
            blobs=self.blobs,
        )
        result = await reviewer.run(ticket_id, spec, diff=diff, gate_summary=self._gate_summary)
        self._review_summary = result.verdict.summary

    async def _scribe(self, ticket_id: str) -> PRPacket:
        ticket = await self.tickets.get(ticket_id)
        spec = await self._spec(ticket_id)
        base = ticket.base_commit or "HEAD"
        added, deleted = numstat(self.worktree, base)
        diff_stats = DiffStats(
            files_changed=len(changed_files(self.worktree, base)),
            insertions=max(0, added),
            deletions=max(0, deleted),
        )
        scribe = Scribe(
            self.session,
            settings=self.settings,
            provider=self.provider,
            blobs=self.blobs,
        )
        result = await scribe.run(
            ticket_id,
            spec,
            gate_checks=self._gate_checks,
            diff_stats=diff_stats,
            review_summary=self._review_summary,
        )
        return result.packet


__all__ = ["Pipeline", "PipelineError", "PipelineResult"]
