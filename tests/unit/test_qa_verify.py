"""QA Verify: the report is built from what the runner actually said (D-2.5)."""

from __future__ import annotations

from pathlib import Path

import pytest
from studio_core.config import load_settings
from studio_core.enums import CheckStatus, Role, TicketState
from studio_db import Database, Repository, sqlite_memory
from studio_db.blobstore import BlobStore
from studio_employees.qa_verify import QAVerifier, QAVerifyError
from studio_employees.schemas import SpecContract
from studio_orchestrator.tickets import TicketService

pytestmark = pytest.mark.unit


SPEC = SpecContract(
    goal="Fix add() to sum its arguments",
    requirements=[
        {"id": "R1", "text": "add returns the sum", "observable_check": "assert add(2, 2) == 4"}
    ],
    allowed_paths=["src/**"],
    test_plan=["tests/acceptance/test_app.py::test_add"],
)

PASS_OUTPUT = (
    "tests/acceptance/test_app.py::test_add PASSED [ 50%]\n"
    "tests/acceptance/test_app.py::test_edge PASSED [100%]\n"
    "2 passed in 0.02s\n"
)

FAIL_OUTPUT = (
    "tests/acceptance/test_app.py::test_add PASSED [ 50%]\n"
    "tests/acceptance/test_app.py::test_edge FAILED [100%]\n"
    "1 passed, 1 failed in 0.02s\n"
)


class StubRunner:
    def __init__(self, *, exit_code: int = 0, output: str = PASS_OUTPUT, timed_out: bool = False):
        self.exit_code = exit_code
        self.output = output
        self.timed_out = timed_out
        self.calls = 0

    async def execute(self, command: str, cwd: Path, *, timeout_s: float) -> tuple[int, str, bool]:
        self.calls += 1
        return self.exit_code, self.output, self.timed_out


@pytest.fixture()
async def db() -> Database:
    database = await sqlite_memory()
    yield database
    await database.close()


@pytest.fixture()
async def ticket(db: Database) -> str:
    async with db.session() as sess:
        repo = Repository(name="demo", local_path="/tmp/demo", default_branch="main")
        sess.add(repo)
        await sess.flush()
        created = await TicketService(sess).create(
            repo_id=repo.id, title="Fix add()", body="add() subtracts instead of adding."
        )
        await TicketService(sess).transition(
            created.id, TicketState.SPEC_DRAFTING, actor=Role.ARCHITECT.value
        )
        await sess.commit()
        return created.id


def _verifier(sess: object, tmp_path: Path, runner: StubRunner, worktree: Path) -> QAVerifier:
    return QAVerifier(
        sess,
        settings=load_settings(),
        blobs=BlobStore(tmp_path),
        worktree=worktree,
        runner=runner,
    )


class TestReport:
    async def test_passing_run_reports_passed(
        self, db: Database, ticket: str, tmp_path: Path
    ) -> None:
        async with db.session() as sess:
            result = await _verifier(sess, tmp_path, StubRunner(), tmp_path).run(ticket, SPEC)
            await sess.commit()
            assert result.report.passed is True
            statuses = {t.node_id: t.status for t in result.report.test_results}
            assert statuses == {
                "tests/acceptance/test_app.py::test_add": CheckStatus.PASS,
                "tests/acceptance/test_app.py::test_edge": CheckStatus.PASS,
            }
            assert result.report.coverage is None
            assert result.report_blob

    async def test_a_failing_test_makes_the_report_fail(
        self, db: Database, ticket: str, tmp_path: Path
    ) -> None:
        runner = StubRunner(exit_code=1, output=FAIL_OUTPUT)
        async with db.session() as sess:
            result = await _verifier(sess, tmp_path, runner, tmp_path).run(ticket, SPEC)
            await sess.commit()
            assert result.report.passed is False
            failed = [t for t in result.report.test_results if t.status is CheckStatus.FAIL]
            assert [t.node_id for t in failed] == ["tests/acceptance/test_app.py::test_edge"]

    async def test_attaches_coverage_delta(self, db: Database, ticket: str, tmp_path: Path) -> None:
        async with db.session() as sess:
            result = await _verifier(sess, tmp_path, StubRunner(), tmp_path).run(
                ticket, SPEC, coverage_before=71.5, coverage_after=84.0
            )
            await sess.commit()
            assert result.report.coverage is not None
            assert result.report.coverage.before == 71.5
            assert result.report.coverage.after == 84.0
            assert result.report.coverage.delta == pytest.approx(12.5)

    async def test_attaches_content_addressed_screenshot_refs(
        self, db: Database, ticket: str, tmp_path: Path
    ) -> None:
        png = b"\x89PNG\r\n\x1a\nfake-image-bytes"
        async with db.session() as sess:
            result = await _verifier(sess, tmp_path, StubRunner(), tmp_path).run(
                ticket, SPEC, screenshots=[png]
            )
            await sess.commit()
            assert len(result.report.screenshot_refs) == 1
            ref = result.report.screenshot_refs[0]
            store = BlobStore(tmp_path)
            assert store.read_bytes(ref) == png


class TestFailures:
    async def test_empty_output_is_refused(self, db: Database, ticket: str, tmp_path: Path) -> None:
        runner = StubRunner(exit_code=5, output="no tests ran in 0.01s\n")
        async with db.session() as sess:
            with pytest.raises(QAVerifyError) as exc:
                await _verifier(sess, tmp_path, runner, tmp_path).run(ticket, SPEC)
            assert exc.value.reason == "NO_TESTS"

    async def test_timeout_is_refused(self, db: Database, ticket: str, tmp_path: Path) -> None:
        runner = StubRunner(timed_out=True)
        async with db.session() as sess:
            with pytest.raises(QAVerifyError) as exc:
                await _verifier(sess, tmp_path, runner, tmp_path).run(ticket, SPEC)
            assert exc.value.reason == "TIMEOUT"

    async def test_only_skipped_tests_is_inconclusive(
        self, db: Database, ticket: str, tmp_path: Path
    ) -> None:
        runner = StubRunner(output="tests/acceptance/test_app.py::test_add SKIPPED [100%]\n")
        async with db.session() as sess:
            with pytest.raises(QAVerifyError) as exc:
                await _verifier(sess, tmp_path, runner, tmp_path).run(ticket, SPEC)
            assert exc.value.reason == "INCONCLUSIVE"
