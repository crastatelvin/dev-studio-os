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

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from studio_core.config import Settings
from studio_core.enums import CheckKind, CheckStatus, Role, TicketState
from studio_core.errors import StudioError, TamperDetectedError
from studio_core.hashing import blob_sha256, error_hash
from studio_core.tracing import span
from studio_db import acquire_path_locks, release_path_locks
from studio_db.blobstore import BlobStore
from studio_db.models import CheckResult, Review, StageRun
from studio_employees.qa_verify import QAVerifier, QAVerifyError
from studio_employees.reviewer import Reviewer
from studio_employees.schemas import CheckProof, DiffStats, PRPacket, SpecContract, Verdict
from studio_employees.scribe import Scribe
from studio_evals.checks import checkset_for
from studio_evals.gate import CheckResult as EvalCheckResult
from studio_evals.gate import Gate
from studio_integrity.seal import verify_seal
from studio_integrity.tamper_detector import TamperScanResult, scan_diff
from studio_routing.mcp_registry import McpRegistry
from studio_routing.provider import Provider
from studio_workspace.git import changed_files, diff_text, numstat, run_git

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
        self.mcp = McpRegistry()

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
            if state in {
                TicketState.TESTS_SEALED,
                TicketState.BUILDING,
                TicketState.CHECKING,
                TicketState.REVIEWING,
            }:
                await self._ensure_path_locks(ticket_id)
            elif state in {
                TicketState.MERGED,
                TicketState.REJECTED,
                TicketState.REVERTED,
                TicketState.BLOCKED_HUMAN,
                TicketState.BLOCKED_TAMPER,
                TicketState.HUMAN_REVIEW,
            }:
                await release_path_locks(self.session, ticket_id)
            stage = stage_for(state)
            if stage is not None:
                role = "qa_pre" if stage == "qa_pre" else stage
                tool = {
                    "architect": "spec.read",
                    "qa_pre": "tests.write_sealed_test",
                    "builder": "code.write",
                }[stage]
                self.mcp.invoke(role, tool, ticket_id=ticket_id)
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
                review = await self._review(ticket_id, defer_approval=True)
                stages.append("reviewer")
                if review.verdict.verdict is Verdict.APPROVE:
                    packet = await self._scribe(ticket_id)
                    await self.tickets.transition(
                        ticket_id,
                        TicketState.HUMAN_REVIEW,
                        actor=Role.REVIEWER.value,
                        reason=review.verdict.summary[:500],
                    )
                    return PipelineResult(
                        ticket_id=ticket_id,
                        state=TicketState.HUMAN_REVIEW,
                        stages=[*stages, "scribe"],
                        packet=packet,
                        review_summary=review.verdict.summary,
                    )
                continue
            if state is TicketState.HUMAN_REVIEW:
                packet = await self._scribe(ticket_id)
                return PipelineResult(
                    ticket_id=ticket_id,
                    state=state,
                    stages=[*stages, "scribe"],
                    packet=packet,
                    review_summary=await self._review_summary(ticket_id),
                )
            return PipelineResult(ticket_id=ticket_id, state=state, stages=stages)
        raise PipelineError(f"ticket {ticket_id} did not settle within {max_steps} steps")

    async def _ensure_path_locks(self, ticket_id: str) -> None:
        ticket = await self.tickets.get(ticket_id)
        spec = await self._spec(ticket_id)
        await acquire_path_locks(
            self.session,
            ticket.repo_id,
            spec.allowed_paths,
            ticket_id,
        )

    async def _spec(self, ticket_id: str) -> SpecContract:
        return await TicketMachine(
            self.session,
            settings=self.settings,
            provider=self.provider,
            blobs=self.blobs,
            worktree=self.worktree,
        ).latest_spec(ticket_id)

    async def _latest_stage_run_id(self, ticket_id: str) -> str | None:
        row = await self.session.scalar(
            select(StageRun.id)
            .where(StageRun.ticket_id == ticket_id)
            .order_by(StageRun.created_at.desc(), StageRun.id.desc())
            .limit(1)
        )
        return str(row) if row else None

    async def _persist_gate_rows(
        self, ticket_id: str, results: list[EvalCheckResult], *, stage_run_id: str | None
    ) -> list[CheckProof]:
        proofs: list[CheckProof] = []
        for result in results:
            output_blob = await self.blobs.put_text(self.session, result.output)
            failure_hash = (
                None
                if result.passed
                else error_hash(result.output or f"{result.name}: exit {result.exit_code}")
            )
            row = CheckResult(
                ticket_id=ticket_id,
                stage_run_id=stage_run_id,
                kind=result.kind.value,
                name=result.name,
                status=result.status.value,
                exit_code=result.exit_code,
                duration_ms=int(result.duration_s * 1000),
                output_tail=result.truncated_output(4000),
                output_blob=output_blob,
                command=result.command,
                error_hash=failure_hash,
            )
            self.session.add(row)
            proofs.append(
                CheckProof(
                    name=result.name,
                    status=result.status,
                    exit_code=result.exit_code,
                    log_sha=output_blob,
                )
            )
        await self.session.flush()
        return proofs

    async def _persist_tamper_row(
        self,
        ticket_id: str,
        *,
        stage_run_id: str | None,
        passed: bool,
        output: str,
    ) -> CheckProof:
        output_blob = await self.blobs.put_text(self.session, output)
        row = CheckResult(
            ticket_id=ticket_id,
            stage_run_id=stage_run_id,
            kind=CheckKind.SAST.value,
            name="tamper-scan",
            status=CheckStatus.PASS.value if passed else CheckStatus.FAIL.value,
            exit_code=0 if passed else 1,
            duration_ms=0,
            output_tail=output[:4000],
            output_blob=output_blob,
            command="tamper_detector.scan_diff",
            error_hash=None if passed else error_hash(output),
        )
        self.session.add(row)
        await self.session.flush()
        return CheckProof(
            name="tamper-scan",
            status=CheckStatus.PASS if passed else CheckStatus.FAIL,
            exit_code=0 if passed else 1,
            log_sha=output_blob,
        )

    def _scan_tamper(self, ticket: Any) -> TamperScanResult:
        base = ticket.base_commit or "HEAD"
        inputs: dict[str, tuple[str | None, str]] = {}
        for rel in changed_files(self.worktree, base):
            path = Path(rel)
            if any(part in {"__pycache__", ".pytest_cache"} for part in path.parts):
                continue
            if path.suffix not in {".py", ".js", ".ts", ".tsx", ".jsx"}:
                continue
            before_result = run_git(self.worktree, "show", f"{base}:{rel}", check=False)
            before = before_result.stdout if before_result.ok else None
            target = self.worktree / rel
            try:
                after = target.read_text(encoding="utf-8") if target.is_file() else ""
            except OSError:
                after = ""
            inputs[rel] = (before, after)
        return scan_diff(inputs)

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

        tamper = self._scan_tamper(ticket)
        stage_run_id = await self._latest_stage_run_id(ticket_id)
        if not tamper.clean:
            text = "tamper scan failed: " + "; ".join(
                f"{f.file}:{f.line} {f.category} {f.detail}" for f in tamper.errors
            )
            await self._persist_tamper_row(
                ticket_id, stage_run_id=stage_run_id, passed=False, output=text
            )
            await self.tickets.transition(
                ticket_id,
                TicketState.BLOCKED_TAMPER,
                actor=Role.INTEGRITY.value,
                reason=text[:500],
            )
            raise PipelineError(f"tamper detected on ticket {ticket_id}: {text}")

        warning_text = "; ".join(
            f"{f.file}:{f.line} {f.category} {f.detail}" for f in tamper.warnings
        )
        tamper_output = "tamper scan clean" + (
            f"; warnings: {warning_text}" if warning_text else ""
        )
        tamper_proof = await self._persist_tamper_row(
            ticket_id, stage_run_id=stage_run_id, passed=True, output=tamper_output
        )
        gate = Gate(
            runner=self.runner, worktree=self.worktree, specs=checkset_for(self.worktree).specs
        )
        results = await gate.run()
        await self._persist_gate_rows(ticket_id, results, stage_run_id=stage_run_id)
        passed = Gate.verdict(results) and tamper_proof.status is CheckStatus.PASS
        gate_summary = "\n".join(
            [
                f"- {tamper_proof.name}: {tamper_proof.status.value} "
                f"exit_code={tamper_proof.exit_code}",
                *[f"- {r.name}: {r.status.value} exit_code={r.exit_code}" for r in results],
            ]
        )
        if passed:
            spec = await self._spec(ticket_id)
            verifier = QAVerifier(
                self.session,
                settings=self.settings,
                blobs=self.blobs,
                worktree=self.worktree,
                runner=self.runner,
            )
            try:
                verification = await verifier.run(ticket_id, spec)
            except QAVerifyError as exc:
                await self._record_gate_failure(ticket, str(exc), reason="QA verification failed")
                return False
            if not verification.report.passed:
                await self._record_gate_failure(
                    ticket,
                    "QA verification reported failing sealed tests",
                    reason="QA verification failed",
                )
                return False
            await self.tickets.transition(
                ticket_id,
                TicketState.REVIEWING,
                actor=Role.SYSTEM.value,
                reason="gate green",
            )
            return True

        failure_text = "\n".join(
            f"{r.name}: {r.status.value} exit={r.exit_code}\n{r.output[-2000:]}"
            for r in results
            if not r.passed
        )
        await self._record_gate_failure(ticket, failure_text or gate_summary, reason="gate failed")
        return False

    async def _record_gate_failure(
        self,
        ticket: Any,
        failure_text: str,
        *,
        reason: str,
    ) -> None:
        failure_hash = error_hash(failure_text)
        if ticket.last_error_hash == failure_hash:
            await self.tickets.transition(
                ticket.id,
                TicketState.BLOCKED_HUMAN,
                actor=Role.SYSTEM.value,
                reason="identical gate failure twice (STUCK)",
                blocked_reason="STUCK",
                last_error_hash=failure_hash,
                last_error_text=failure_text,
            )
            return
        if int(ticket.attempt_count) >= int(ticket.max_attempts):
            await self.tickets.transition(
                ticket.id,
                TicketState.BLOCKED_HUMAN,
                actor=Role.SYSTEM.value,
                reason="attempt budget exhausted after gate failure",
                blocked_reason="STUCK",
                last_error_hash=failure_hash,
                last_error_text=failure_text,
            )
            return
        await self.tickets.transition(
            ticket.id,
            TicketState.BUILDING,
            actor=Role.SYSTEM.value,
            reason=reason,
            last_error_hash=failure_hash,
            last_error_text=failure_text,
        )

    async def _review(self, ticket_id: str, *, defer_approval: bool = False) -> Any:
        ticket = await self.tickets.get(ticket_id)
        spec = await self._spec(ticket_id)
        base = ticket.base_commit or "HEAD"
        diff = diff_text(self.worktree, base)
        checks = await self._gate_checks(ticket_id)
        gate_summary = self._render_gate_summary(checks)
        reviewer = Reviewer(
            self.session,
            settings=self.settings,
            provider=self.provider,
            blobs=self.blobs,
        )
        return await reviewer.run(
            ticket_id,
            spec,
            diff=diff,
            gate_summary=gate_summary,
            tamper_summary=await self._tamper_summary(ticket_id),
            defer_approval=defer_approval,
        )

    async def _gate_checks(self, ticket_id: str) -> list[CheckProof]:
        latest = await self.session.scalar(
            select(CheckResult)
            .where(CheckResult.ticket_id == ticket_id)
            .order_by(CheckResult.created_at.desc(), CheckResult.id.desc())
            .limit(1)
        )
        if latest is None:
            return []
        stmt = select(CheckResult).where(CheckResult.ticket_id == ticket_id)
        if latest.stage_run_id is not None:
            stmt = stmt.where(CheckResult.stage_run_id == latest.stage_run_id)
        else:
            stmt = stmt.where(CheckResult.stage_run_id.is_(None))
        rows = (
            (
                await self.session.execute(
                    stmt.order_by(CheckResult.created_at.asc(), CheckResult.id.asc())
                )
            )
            .scalars()
            .all()
        )
        checks: list[CheckProof] = []
        for row in rows:
            status = CheckStatus(row.status)
            log_sha = row.output_blob or blob_sha256((row.output_tail or "").encode("utf-8"))
            checks.append(
                CheckProof(
                    name=row.name,
                    status=status,
                    exit_code=row.exit_code if row.exit_code is not None else 0,
                    log_sha=log_sha,
                )
            )
        return checks

    async def _tamper_summary(self, ticket_id: str) -> str:
        row = await self.session.scalar(
            select(CheckResult)
            .where(
                CheckResult.ticket_id == ticket_id,
                CheckResult.name == "tamper-scan",
            )
            .order_by(CheckResult.created_at.desc(), CheckResult.id.desc())
            .limit(1)
        )
        if row is None:
            return "tamper scan clean"
        if row.output_blob:
            try:
                return await self.blobs.get_text(self.session, row.output_blob)
            except (KeyError, OSError):
                pass
        return row.output_tail or "tamper scan clean"

    @staticmethod
    def _render_gate_summary(checks: list[CheckProof]) -> str:
        return "\n".join(f"- {c.name}: {c.status.value} exit_code={c.exit_code}" for c in checks)

    async def _review_summary(self, ticket_id: str) -> str:
        review = await self.session.scalar(
            select(Review)
            .where(Review.ticket_id == ticket_id)
            .order_by(Review.created_at.desc())
            .limit(1)
        )
        return review.summary or "" if review is not None else ""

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
        checks = await self._gate_checks(ticket_id)
        if not checks:
            raise PipelineError(f"ticket {ticket_id} has no persisted gate evidence for scribe")
        scribe = Scribe(
            self.session,
            settings=self.settings,
            provider=self.provider,
            blobs=self.blobs,
        )
        result = await scribe.run(
            ticket_id,
            spec,
            gate_checks=checks,
            diff_stats=diff_stats,
            review_summary=await self._review_summary(ticket_id),
        )
        return result.packet


__all__ = ["Pipeline", "PipelineError", "PipelineResult"]
