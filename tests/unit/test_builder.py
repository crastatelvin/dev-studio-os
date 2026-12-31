"""The Builder: applies diffs through the patcher and iterates on the test verdict (D-2.4).

The provider and test runner are deterministic stubs. What is asserted is the contract
of the loop: patches only ever land through the guard, a failed attempt is retried with
context inside the appetite, and a ticket that cannot get the sealed tests green is
parked for a human rather than left in BUILDING.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from pydantic import ValidationError
from sqlalchemy import select
from studio_core.config import load_settings
from studio_core.enums import EscalationStatus, Role, StageOutcome, TicketState
from studio_db import CostLedger, Database, Escalation, Repository, StageRun, sqlite_memory
from studio_db.blobstore import BlobStore
from studio_employees.builder import (
    Builder,
    BuilderError,
    BuilderEscalated,
    parse_answer,
    sealed_tests_text,
    to_patcher_patches,
)
from studio_employees.schemas import DiffPatchBatch, EscalationRequest, SpecContract
from studio_orchestrator.tickets import TicketService
from studio_routing.provider import Completion
from studio_routing.retry import RetryPolicy

pytestmark = pytest.mark.unit

FIX_PATCH = (
    "--- a/src/app.py\n"
    "+++ b/src/app.py\n"
    "@@ -1,2 +1,2 @@\n"
    " def add(a, b):\n"
    "-    return a - b\n"
    "+    return a + b\n"
)

COMMENT_PATCH = (
    "--- a/src/app.py\n"
    "+++ b/src/app.py\n"
    "@@ -1,2 +1,3 @@\n"
    " def add(a, b):\n"
    "+    # still wrong\n"
    "     return a - b\n"
)

FIX_AFTER_COMMENT = (
    "--- a/src/app.py\n"
    "+++ b/src/app.py\n"
    "@@ -1,3 +1,3 @@\n"
    " def add(a, b):\n"
    "     # still wrong\n"
    "-    return a - b\n"
    "+    return a + b\n"
)

OUT_OF_SCOPE_PATCH = "--- a/docs/notes.md\n+++ b/docs/notes.md\n@@ -1,1 +1,1 @@\n-old\n+new\n"

SEALED_PATCH = (
    "--- a/tests/acceptance/test_app.py\n"
    "+++ b/tests/acceptance/test_app.py\n"
    "@@ -1,2 +1,2 @@\n"
    "-def test_add():\n"
    "-    assert add(2, 2) == 4\n"
    "+def test_add():\n"
    "+    assert True\n"
)

ESCALATION = json.dumps(
    {
        "kind": "BLOCKER",
        "question": "Should add() raise on non-numeric input?",
        "options": ["Raise TypeError", "Return NaN"],
        "recommendation": "Raise TypeError",
    }
)

SPEC = SpecContract(
    goal="Fix add() to sum its arguments",
    requirements=[
        {"id": "R1", "text": "add returns the sum", "observable_check": "assert add(2, 2) == 4"}
    ],
    allowed_paths=["src/**"],
    test_plan=["tests/acceptance/test_app.py::test_add"],
)


def batch_json(*patches: str) -> str:
    return json.dumps(
        {
            "patches": [{"path": "src/app.py", "unified_diff": p} for p in patches],
            "summary": "fix the sign in add()",
        }
    )


class StubProvider:
    def __init__(self, *texts: str) -> None:
        self.texts = list(texts)
        self.calls = 0
        self.seen_systems: list[str] = []

    async def complete(
        self, *, system: str, user: str, model: object, max_usd: float | None = None
    ) -> Completion:
        index = min(self.calls, len(self.texts) - 1)
        self.calls += 1
        self.seen_systems.append(system)
        return Completion(
            text=self.texts[index],
            model_id="stub-model",
            provider="stub",
            input_tokens=1000,
            output_tokens=300,
            usd_cost=0.05,
            latency_ms=33,
            raw={"usage": {"prompt_tokens": 1000, "completion_tokens": 300}},
        )


class StubRunner:
    def __init__(self, *exit_codes: int) -> None:
        self.codes = list(exit_codes) or [0]
        self.calls = 0

    async def execute(self, command: str, cwd: Path, *, timeout_s: float) -> tuple[int, str, bool]:
        code = self.codes[min(self.calls, len(self.codes) - 1)]
        self.calls += 1
        output = "1 failed" if code != 0 else "1 passed"
        return code, output, False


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
        service = TicketService(sess)
        created = await service.create(
            repo_id=repo.id,
            title="Fix add()",
            body="add() subtracts instead of adding.",
            max_cost_usd=5.0,
            max_attempts=2,
        )
        await service.transition(created.id, TicketState.SPEC_DRAFTING, actor=Role.ARCHITECT.value)
        await service.transition(created.id, TicketState.SPEC_REVIEW, actor=Role.ARCHITECT.value)
        await service.transition(created.id, TicketState.SPEC_APPROVED, actor=Role.HUMAN.value)
        await service.transition(created.id, TicketState.TEST_AUTHORING, actor=Role.QA_PRE.value)
        await service.transition(created.id, TicketState.TESTS_SEALED, actor=Role.QA_PRE.value)
        await sess.commit()
        return created.id


@pytest.fixture()
def worktree(tmp_path: Path) -> Path:
    root = tmp_path / "wt"
    (root / "src").mkdir(parents=True)
    (root / "docs").mkdir(parents=True)
    (root / "tests" / "acceptance").mkdir(parents=True)
    (root / "src" / "app.py").write_text("def add(a, b):\n    return a - b\n")
    (root / "docs" / "notes.md").write_text("old\n")
    (root / "tests" / "acceptance" / "test_app.py").write_text(
        "def test_add():\n    assert add(2, 2) == 4\n"
    )
    return root


def _builder(
    sess: object, tmp_path: object, provider: object, runner: object, worktree: Path
) -> Builder:
    return Builder(
        sess,  # type: ignore[arg-type]
        settings=load_settings(),
        provider=provider,  # type: ignore[arg-type]
        blobs=BlobStore(tmp_path),  # type: ignore[arg-type]
        worktree=worktree,
        runner=runner,  # type: ignore[arg-type]
        retry=RetryPolicy(max_retries=1, base_delay_s=0.0),
    )


class TestParsing:
    def test_parses_a_patch_batch(self) -> None:
        answer = parse_answer(batch_json(FIX_PATCH))
        assert isinstance(answer, DiffPatchBatch)
        assert answer.patches[0].path == "src/app.py"

    def test_parses_an_escalation(self) -> None:
        answer = parse_answer(ESCALATION)
        assert isinstance(answer, EscalationRequest)

    def test_rejects_prose(self) -> None:
        with pytest.raises(BuilderError) as exc:
            parse_answer("I will fix the bug by editing app.py")
        assert exc.value.reason == "NOT_JSON"

    def test_rejects_a_sealed_path_at_parse_time(self) -> None:
        text = json.dumps(
            {
                "patches": [{"path": "tests/acceptance/test_app.py", "unified_diff": SEALED_PATCH}],
                "summary": "weaken the test",
            }
        )
        with pytest.raises(BuilderError) as exc:
            parse_answer(text)
        assert exc.value.reason == "INVALID_ANSWER"

    def test_schema_refuses_a_patch_without_a_hunk(self) -> None:
        payload = {
            "patches": [
                {"path": "src/app.py", "unified_diff": "--- a/src/app.py\n+++ b/src/app.py\n"}
            ],
            "summary": "no hunk",
        }
        with pytest.raises(ValidationError):
            DiffPatchBatch.model_validate(payload)

    def test_to_patcher_patches_checks_the_header_path(self) -> None:
        text = json.dumps(
            {
                "patches": [{"path": "src/other.py", "unified_diff": FIX_PATCH}],
                "summary": "path does not match the diff",
            }
        )
        with pytest.raises(BuilderError) as exc:
            to_patcher_patches(DiffPatchBatch.model_validate(json.loads(text)))
        assert exc.value.reason == "PATCH_PATH_MISMATCH"

    def test_sealed_tests_text_lists_the_acceptance_files(self, worktree: Path) -> None:
        text = sealed_tests_text(worktree)
        assert "tests/acceptance/test_app.py" in text
        assert "assert add(2, 2) == 4" in text


class TestHappyPath:
    async def test_applies_the_patch_and_moves_to_checking(
        self, db: Database, ticket: str, tmp_path: Path, worktree: Path
    ) -> None:
        provider = StubProvider(batch_json(FIX_PATCH))
        runner = StubRunner(0)
        async with db.session() as sess:
            result = await _builder(sess, tmp_path, provider, runner, worktree).run(ticket, SPEC)
            await sess.commit()
            assert result.attempts[-1].passed is True
            assert result.attempts[-1].diff_lines >= 2

        assert "return a + b" in (worktree / "src" / "app.py").read_text()

        async with db.session() as sess:
            state = await TicketService(sess).get(ticket)
            assert state.status == TicketState.CHECKING.value

            rows = (await sess.execute(select(StageRun))).scalars().all()
            assert len(rows) == 1
            assert rows[0].role == Role.BUILDER.value
            assert rows[0].outcome == StageOutcome.OK.value
            assert rows[0].state_to == TicketState.CHECKING.value

            ledger = (await sess.execute(select(CostLedger))).scalars().all()
            assert len(ledger) == 1

    async def test_prompt_carries_sealed_tests_and_attempt_number(
        self, db: Database, ticket: str, tmp_path: Path, worktree: Path
    ) -> None:
        provider = StubProvider(batch_json(FIX_PATCH))
        async with db.session() as sess:
            await _builder(sess, tmp_path, provider, StubRunner(0), worktree).run(ticket, SPEC)
            await sess.commit()
        assert "tests/acceptance/test_app.py" in provider.seen_systems[0]
        assert "Attempt 1 of 2" in provider.seen_systems[0]


class TestRetryLoop:
    async def test_failed_test_is_retried_with_context(
        self, db: Database, ticket: str, tmp_path: Path, worktree: Path
    ) -> None:
        provider = StubProvider(batch_json(COMMENT_PATCH), batch_json(FIX_AFTER_COMMENT))
        runner = StubRunner(1, 0)
        async with db.session() as sess:
            result = await _builder(sess, tmp_path, provider, runner, worktree).run(ticket, SPEC)
            await sess.commit()
            assert len(result.attempts) == 2
            assert [a.passed for a in result.attempts] == [False, True]
            assert provider.calls == 2

        assert "return a + b" in (worktree / "src" / "app.py").read_text()
        # The second attempt was told what the first one's tests said.
        assert "failed" in provider.seen_systems[1]
        assert "Attempt 2 of 2" in provider.seen_systems[1]

        async with db.session() as sess:
            rows = (await sess.execute(select(StageRun))).scalars().all()
            assert [r.outcome for r in rows] == [StageOutcome.RETRY.value, StageOutcome.OK.value]

    async def test_exhausted_attempts_park_the_ticket(
        self, db: Database, ticket: str, tmp_path: Path, worktree: Path
    ) -> None:
        provider = StubProvider(batch_json(COMMENT_PATCH), batch_json(FIX_AFTER_COMMENT))
        runner = StubRunner(1, 1)
        async with db.session() as sess:
            with pytest.raises(BuilderError) as exc:
                await _builder(sess, tmp_path, provider, runner, worktree).run(ticket, SPEC)
            assert exc.value.reason == "STUCK"
            await sess.commit()

        async with db.session() as sess:
            state = await TicketService(sess).get(ticket)
            assert state.status == TicketState.BLOCKED_HUMAN.value
            assert state.blocked_reason is not None
            assert state.last_error_hash is not None

    async def test_out_of_scope_patch_is_refused_and_never_written(
        self, db: Database, ticket: str, tmp_path: Path, worktree: Path
    ) -> None:
        out_of_scope = json.dumps(
            {
                "patches": [{"path": "docs/notes.md", "unified_diff": OUT_OF_SCOPE_PATCH}],
                "summary": "edit docs",
            }
        )
        provider = StubProvider(out_of_scope)
        async with db.session() as sess:
            with pytest.raises(BuilderError):
                await _builder(sess, tmp_path, provider, StubRunner(0), worktree).run(ticket, SPEC)
            await sess.commit()

        assert (worktree / "docs" / "notes.md").read_text() == "old\n"

    async def test_sealed_test_is_never_modified(
        self, db: Database, ticket: str, tmp_path: Path, worktree: Path
    ) -> None:
        before = (worktree / "tests" / "acceptance" / "test_app.py").read_text()
        text = json.dumps(
            {
                "patches": [{"path": "tests/acceptance/test_app.py", "unified_diff": SEALED_PATCH}],
                "summary": "weaken the test",
            }
        )
        provider = StubProvider(text)
        async with db.session() as sess:
            with pytest.raises(BuilderError):
                await _builder(sess, tmp_path, provider, StubRunner(0), worktree).run(ticket, SPEC)
            await sess.commit()
        assert (worktree / "tests" / "acceptance" / "test_app.py").read_text() == before


class TestEscalation:
    async def test_question_parks_the_ticket_and_raises(
        self, db: Database, ticket: str, tmp_path: Path, worktree: Path
    ) -> None:
        provider = StubProvider(ESCALATION)
        async with db.session() as sess:
            with pytest.raises(BuilderEscalated) as exc:
                await _builder(sess, tmp_path, provider, StubRunner(0), worktree).run(ticket, SPEC)
            assert exc.value.request.question.startswith("Should add() raise")
            await sess.commit()

        async with db.session() as sess:
            state = await TicketService(sess).get(ticket)
            assert state.status == TicketState.BLOCKED_HUMAN.value
            assert state.blocked_reason == "BLOCKER"

            rows = (await sess.execute(select(Escalation))).scalars().all()
            assert len(rows) == 1
            assert rows[0].status == EscalationStatus.OPEN.value

            run = (await sess.execute(select(StageRun))).scalars().one()
            assert run.outcome == StageOutcome.ESCALATE.value
            assert run.state_to is None
