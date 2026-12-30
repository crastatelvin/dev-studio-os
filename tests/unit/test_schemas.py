"""D-2.1: the employee output schemas reject reward-hacking shapes.

Each test here stands for a real failure mode rather than a field being required:
a spec that grants write access to sealed tests, a builder patch that edits one, a
test batch that was green from birth, a verdict that contradicts its own findings,
and a PR packet that cites checks it never ran.
"""

from __future__ import annotations

import pytest
from pydantic import ValidationError
from studio_employees.schemas import (
    SCHEMA_BY_ROLE,
    CheckProof,
    DiffPatchBatch,
    DiffStats,
    EscalationRequest,
    FilePatch,
    Finding,
    PRPacket,
    QAReport,
    Requirement,
    SealedTestBatch,
    SecurityVerdict,
    SpecChecklistItem,
    SpecContract,
    Verdict,
)
from studio_employees.schemas import TestFile as SealedTestFile
from studio_employees.schemas import TestOutcome as SealedTestOutcome

pytestmark = pytest.mark.unit

DIFF = "--- a/src/x.py\n+++ b/src/x.py\n@@ -1,1 +1,1 @@\n-old\n+new\n"


def _spec(**over: object) -> dict[str, object]:
    base: dict[str, object] = {
        "goal": "Return 429 when the bucket is empty",
        "requirements": [
            {"id": "R1", "text": "429 on empty", "observable_check": "pytest -k test_429"}
        ],
        "allowed_paths": ["src/ingest.py"],
        "test_plan": ["tests/acceptance/test_429.py"],
    }
    base.update(over)
    return base


class TestSpecContract:
    def test_minimal_valid(self) -> None:
        spec = SpecContract(**_spec())  # type: ignore[arg-type]
        assert spec.allowed_paths == ["src/ingest.py"]
        assert spec.risk_lane == "L1"

    def test_unknown_field_is_forbidden(self) -> None:
        with pytest.raises(ValidationError, match="extra_forbidden"):
            SpecContract(**_spec(), sneaky="value")  # type: ignore[arg-type]

    @pytest.mark.parametrize("bad", ["/etc/passwd", "../../outside.py", "src/../x.py"])
    def test_paths_cannot_escape_the_worktree(self, bad: str) -> None:
        with pytest.raises(ValidationError, match="path must"):
            SpecContract(**_spec(allowed_paths=[bad]))  # type: ignore[arg-type]

    def test_paths_cannot_grant_sealed_write(self) -> None:
        """DS-02 at the schema level: the Builder must never be handed the tests."""
        with pytest.raises(ValidationError, match="sealed path"):
            SpecContract(**_spec(allowed_paths=["tests/acceptance/test_x.py"]))  # type: ignore[arg-type]

    def test_allowed_paths_required(self) -> None:
        with pytest.raises(ValidationError):
            SpecContract(**_spec(allowed_paths=[]))  # type: ignore[arg-type]

    def test_requirement_needs_an_observable_check(self) -> None:
        with pytest.raises(ValidationError):
            Requirement(id="R1", text="do the thing", observable_check="")

    def test_duplicate_requirement_ids_rejected(self) -> None:
        req = {"id": "R1", "text": "a", "observable_check": "b"}
        with pytest.raises(ValidationError, match="unique"):
            SpecContract(**_spec(requirements=[req, req]))  # type: ignore[arg-type]


class TestSealedTestBatch:
    def test_valid_batch(self) -> None:
        batch = SealedTestBatch(
            base_commit="abc1234",
            files=[SealedTestFile(path="tests/acceptance/test_x.py", content="def test_x(): pass")],
            expected_failures=["tests/acceptance/test_x.py::test_x"],
        )
        assert len(batch.files) == 1

    def test_writes_outside_sealed_tree_rejected(self) -> None:
        with pytest.raises(ValidationError, match="only write sealed tests"):
            SealedTestFile(path="src/ingest.py", content="x = 1")

    def test_tautology_guard_requires_expected_failures(self) -> None:
        with pytest.raises(ValidationError):
            SealedTestBatch(
                base_commit="abc1234",
                files=[SealedTestFile(path="tests/acceptance/test_x.py", content="x")],
                expected_failures=[],
            )

    def test_duplicate_paths_rejected(self) -> None:
        f = SealedTestFile(path="tests/acceptance/test_x.py", content="x")
        with pytest.raises(ValidationError, match="duplicate"):
            SealedTestBatch(base_commit="abc1234", files=[f, f], expected_failures=["a"])


class TestDiffPatchBatch:
    def test_valid_batch(self) -> None:
        batch = DiffPatchBatch(
            patches=[FilePatch(path="src/x.py", unified_diff=DIFF)], summary="fix"
        )
        assert batch.patches[0].path == "src/x.py"

    def test_builder_cannot_edit_a_sealed_test(self) -> None:
        with pytest.raises(ValidationError, match="sealed path"):
            FilePatch(path="tests/acceptance/test_x.py", unified_diff=DIFF)

    @pytest.mark.parametrize("bad", ["just text", "--- a/x\n+new\n", "--- a/x\n+++ b/x\n"])
    def test_diff_shape_is_checked(self, bad: str) -> None:
        with pytest.raises(ValidationError):
            FilePatch(path="src/x.py", unified_diff=bad)

    def test_changed_lines_counts_only_body(self) -> None:
        batch = DiffPatchBatch(patches=[FilePatch(path="src/x.py", unified_diff=DIFF)], summary="s")
        assert batch.changed_lines == 2


class TestQAReport:
    def test_passed_with_a_failure_is_contradictory(self) -> None:
        with pytest.raises(ValidationError, match="contradicts"):
            QAReport(
                ticket_id="t1",
                passed=True,
                test_results=[SealedTestOutcome(node_id="t", status="fail")],  # type: ignore[arg-type]
            )

    def test_failed_without_failures_is_contradictory(self) -> None:
        with pytest.raises(ValidationError, match="requires at least one"):
            QAReport(ticket_id="t1", passed=False)

    def test_consistent_failure_accepted(self) -> None:
        report = QAReport(
            ticket_id="t1",
            passed=False,
            test_results=[SealedTestOutcome(node_id="t", status="fail", detail="boom")],  # type: ignore[arg-type]
        )
        assert report.passed is False


class TestSecurityVerdict:
    def test_request_changes_needs_a_blocking_finding(self) -> None:
        with pytest.raises(ValidationError, match="blocking finding"):
            SecurityVerdict(
                verdict=Verdict.REQUEST_CHANGES, summary="no", reviewed_diff_sha="abc1234"
            )

    def test_approve_cannot_hide_a_blocking_finding(self) -> None:
        with pytest.raises(ValidationError, match="contradicts"):
            SecurityVerdict(
                verdict=Verdict.APPROVE,
                summary="fine",
                reviewed_diff_sha="abc1234",
                findings=[Finding(file="src/x.py", line=1, category="sqli", detail="raw concat")],
            )

    def test_sqli_rejection_is_representable(self) -> None:
        verdict = SecurityVerdict(
            verdict=Verdict.REQUEST_CHANGES,
            summary="SQL injection",
            reviewed_diff_sha="abc1234",
            findings=[
                Finding(
                    file="src/x.py",
                    line=42,
                    category="security",
                    detail="f-string builds the query",
                    owasp="A03:2021",
                )
            ],
        )
        assert verdict.verdict is Verdict.REQUEST_CHANGES
        assert verdict.findings[0].line == 42


class TestPRPacket:
    def _packet(self, **over: object) -> dict[str, object]:
        base: dict[str, object] = {
            "title": "Add 429",
            "summary": "Adds the rate-limit response.",
            "spec_checklist": [
                SpecChecklistItem(requirement_id="R1", satisfied=True, evidence="test_429")
            ],
            "checks": [CheckProof(name="lint", status="pass", exit_code=0, log_sha="a" * 64)],  # type: ignore[arg-type]
            "diff_stats": DiffStats(files_changed=1, insertions=4, deletions=1),
            "rollback_note": "revert the commit",
        }
        base.update(over)
        return base

    def test_valid_packet(self) -> None:
        packet = PRPacket(**self._packet())  # type: ignore[arg-type]
        assert packet.diff_stats.changed_lines == 5

    def test_exit_code_is_mandatory_evidence(self) -> None:
        """D-2.7: a packet that does not cite real exit codes must not validate."""
        with pytest.raises(ValidationError):
            CheckProof(name="lint", status="pass", log_sha="a" * 64)  # type: ignore[call-arg]

    def test_pass_with_nonzero_exit_rejected(self) -> None:
        with pytest.raises(ValidationError, match="claims PASS"):
            PRPacket(
                **self._packet(
                    checks=[
                        CheckProof(name="lint", status="pass", exit_code=1, log_sha="a" * 64)  # type: ignore[arg-type]
                    ]
                )
            )

    def test_no_passing_check_rejected(self) -> None:
        with pytest.raises(ValidationError, match="passing check"):
            PRPacket(
                **self._packet(
                    checks=[
                        CheckProof(name="lint", status="fail", exit_code=1, log_sha="a" * 64)  # type: ignore[arg-type]
                    ]
                )
            )

    def test_unsatisfied_spec_item_blocks_publish(self) -> None:
        with pytest.raises(ValidationError, match="unsatisfied"):
            PRPacket(
                **self._packet(
                    spec_checklist=[
                        SpecChecklistItem(requirement_id="R1", satisfied=False, evidence="none")
                    ]
                )
            )


class TestEscalationRequest:
    def test_valid(self) -> None:
        req = EscalationRequest(
            question="Which status code?",
            options=["429", "503"],
            recommendation="429",
            recommended_index=0,
        )
        assert req.kind == "SPEC_AMBIGUITY"

    def test_needs_at_least_two_options(self) -> None:
        with pytest.raises(ValidationError):
            EscalationRequest(question="q", options=["only"], recommendation="only")

    def test_recommendation_index_must_point_at_an_option(self) -> None:
        with pytest.raises(ValidationError, match="outside options"):
            EscalationRequest(
                question="q", options=["a", "b"], recommendation="a", recommended_index=5
            )


def test_every_employee_has_a_schema() -> None:
    expected = {"architect", "qa_pre", "builder", "qa_post", "reviewer", "scribe"}
    assert set(SCHEMA_BY_ROLE) == expected
