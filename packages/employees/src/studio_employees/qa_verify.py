"""QA Verify: what the sealed tests actually did, after the gate (D-2.5).

This stage is deliberately evidence-first. It runs the sealed acceptance suite itself,
parses the per-test verdicts, and builds the ``QAReport`` from what the runner said --
never from what the specification hoped. A report that claimed "passed" while a single
node failed would be worse than no report at all, which is why the schema refuses that
shape and why nothing here is allowed to invent a test result.

Coverage and optional frontend screenshots are attached when the caller measured them:
the coverage pair becomes a ``CoverageDelta``, and screenshot bytes are content-addressed
through the blob store so a reviewer can open what the browser actually rendered.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from sqlalchemy.ext.asyncio import AsyncSession
from studio_core.config import Settings
from studio_core.enums import CheckStatus
from studio_core.errors import ProviderError
from studio_db.blobstore import BlobStore
from studio_db.models import Ticket
from studio_orchestrator.tickets import TicketService

from studio_employees.qa import QATestRunner, parse_pytest_outcomes
from studio_employees.schemas import CoverageDelta, QAReport, SpecContract, TestOutcome

#: pytest statuses mapped to the report's status vocabulary.
_STATUS: dict[str, CheckStatus] = {
    "PASSED": CheckStatus.PASS,
    "FAILED": CheckStatus.FAIL,
    "ERROR": CheckStatus.ERROR,
    "SKIPPED": CheckStatus.SKIPPED,
    "XFAIL": CheckStatus.SKIPPED,
    "XPASS": CheckStatus.PASS,
}


class QAVerifyError(ProviderError):
    """The QA verification could not produce a grounded report."""

    code = "studio.employee.qa_verify"

    def __init__(self, reason: str, *, detail: str = "") -> None:
        self.reason = reason
        self.detail = detail
        super().__init__(
            f"qa verify failed: {reason}" + (f" ({detail})" if detail else ""),
            role="qa_post",
        )


@dataclass(frozen=True, slots=True)
class QAVerifyResult:
    """The grounded report and the blob that holds its canonical JSON."""

    ticket_id: str
    report: QAReport
    report_blob: str
    exit_code: int
    output_blob: str


def _to_outcomes(output: str) -> list[TestOutcome]:
    outcomes: list[TestOutcome] = []
    for node_id, raw_status in parse_pytest_outcomes(output).items():
        status = _STATUS.get(raw_status)
        if status is None:
            continue
        outcomes.append(TestOutcome(node_id=node_id, status=status, detail=raw_status))
    return outcomes


class QAVerifier:
    """Runs the sealed tests and turns the result into a ``QAReport``."""

    def __init__(
        self,
        session: AsyncSession,
        *,
        settings: Settings,
        blobs: BlobStore,
        worktree: Path,
        runner: QATestRunner,
        timeout_s: float = 300.0,
    ) -> None:
        self.session = session
        self.settings = settings
        self.blobs = blobs
        self.worktree = worktree
        self.runner = runner
        self.timeout_s = timeout_s

    async def run(
        self,
        ticket_id: str,
        spec: SpecContract,
        *,
        coverage_before: float | None = None,
        coverage_after: float | None = None,
        screenshots: Sequence[bytes] = (),
        notes: Sequence[str] = (),
    ) -> QAVerifyResult:
        ticket = await TicketService(self.session).get(ticket_id)
        exit_code, output, timed_out = await self.runner.execute(
            "python -m pytest -v --no-header -p no:cacheprovider tests/acceptance",
            self.worktree,
            timeout_s=self.timeout_s,
        )
        if timed_out:
            raise QAVerifyError("TIMEOUT", detail=f"acceptance run exceeded {self.timeout_s}s")

        outcomes = _to_outcomes(output)
        if not outcomes:
            raise QAVerifyError("NO_TESTS", detail="no test verdicts appeared in pytest output")

        failing = [o for o in outcomes if o.status in (CheckStatus.FAIL, CheckStatus.ERROR)]
        passed = not failing and any(o.status is CheckStatus.PASS for o in outcomes)
        if not passed and not failing:
            raise QAVerifyError("INCONCLUSIVE", detail="no test ran to a pass or a failure")

        coverage: CoverageDelta | None = None
        if coverage_before is not None and coverage_after is not None:
            coverage = CoverageDelta(before=coverage_before, after=coverage_after)

        screenshot_refs = [
            await self.blobs.put_binary(self.session, data, media_type="image/png")
            for data in screenshots
        ]

        report_notes = [*notes]
        if coverage is not None:
            report_notes.append(f"coverage delta: {coverage.delta:+g}%")

        report = QAReport(
            ticket_id=self._ticket_id(ticket),
            passed=passed,
            coverage=coverage,
            test_results=outcomes,
            screenshot_refs=screenshot_refs,
            notes=report_notes,
        )
        output_blob = await self.blobs.put_text(self.session, output)
        report_blob = await self.blobs.put_text(self.session, report.model_dump_json())
        return QAVerifyResult(
            ticket_id=ticket.id,
            report=report,
            report_blob=report_blob,
            exit_code=exit_code,
            output_blob=output_blob,
        )

    @staticmethod
    def _ticket_id(ticket: Ticket) -> str:
        return ticket.id


__all__ = ["QAVerifier", "QAVerifyError", "QAVerifyResult"]
