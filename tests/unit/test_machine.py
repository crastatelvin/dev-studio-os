"""The ticket machine: which employee owns each state, and where the machine stops (D-2.8)."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest
from sqlalchemy import select
from studio_core.config import load_settings
from studio_core.enums import Role, TicketState
from studio_db import AuditLog, Database, Repository, sqlite_memory
from studio_db.blobstore import BlobStore
from studio_employees.schemas import SpecContract
from studio_orchestrator.machine import STAGE_FOR_STATE, MachineError, TicketMachine, stage_for
from studio_orchestrator.tickets import TicketService
from studio_routing.provider import Completion

pytestmark = pytest.mark.unit

BASE = "a1b2c3d4e5f60718293a4b5c6d7e8f9012345678"

SPEC_JSON = json.dumps(
    {
        "goal": "Fix add() to sum its arguments",
        "requirements": [
            {"id": "R1", "text": "add returns the sum", "observable_check": "assert add(2, 2) == 4"}
        ],
        "allowed_paths": ["src/**"],
        "risk_lane": "L1",
        "risk_tier": "medium",
        "split_required": False,
        "test_plan": ["tests/acceptance/test_app.py::test_add"],
    }
)

BATCH_JSON = json.dumps(
    {
        "base_commit": BASE,
        "files": [
            {
                "path": "tests/acceptance/test_app.py",
                "content": "def test_add():\n    assert add(2, 2) == 4\n",
            }
        ],
        "expected_failures": ["tests/acceptance/test_app.py::test_add"],
    }
)

PATCH_JSON = json.dumps(
    {
        "patches": [
            {
                "path": "src/app.py",
                "unified_diff": (
                    "--- a/src/app.py\n"
                    "+++ b/src/app.py\n"
                    "@@ -1,2 +1,2 @@\n"
                    " def add(a, b):\n"
                    "-    return a - b\n"
                    "+    return a + b\n"
                ),
            }
        ],
        "summary": "fix the sign in add()",
    }
)

PRE_FIX_OUTPUT = "tests/acceptance/test_app.py::test_add FAILED [100%]\n1 failed in 0.01s\n"


class StageProvider:
    """Returns the next canned answer per call: architect, QA, builder."""

    def __init__(self, answers: list[str]) -> None:
        self.answers = list(answers)
        self.calls = 0

    async def complete(
        self, *, system: str, user: str, model: object, max_usd: float | None = None
    ) -> Completion:
        text = self.answers[min(self.calls, len(self.answers) - 1)]
        self.calls += 1
        return Completion(
            text=text,
            model_id="stub-model",
            provider="stub",
            input_tokens=500,
            output_tokens=100,
            usd_cost=0.01,
            latency_ms=10,
            raw={},
        )


class StageRunner:
    """Fails verbose runs (QA pre-fix), passes the quiet acceptance run (Builder)."""

    def __init__(self) -> None:
        self.calls: list[str] = []

    async def execute(self, command: str, cwd: Path, *, timeout_s: float) -> tuple[int, str, bool]:
        self.calls.append(command)
        if "-v" in command:
            return 1, PRE_FIX_OUTPUT, False
        return 0, "1 passed in 0.01s\n", False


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
            repo_id=repo.id,
            title="Fix add()",
            body="add() subtracts instead of adding.",
            max_cost_usd=5.0,
        )
        await sess.commit()
        return created.id


@pytest.fixture()
def worktree(tmp_path: Path) -> Path:
    root = tmp_path / "wt"
    (root / "src").mkdir(parents=True)
    (root / "src" / "app.py").write_text("def add(a, b):\n    return a - b\n")
    subprocess.run(["git", "init", "-q"], cwd=root, check=True)
    subprocess.run(["git", "config", "user.email", "studio@example.invalid"], cwd=root, check=True)
    subprocess.run(["git", "config", "user.name", "Studio Test"], cwd=root, check=True)
    subprocess.run(["git", "add", "."], cwd=root, check=True)
    subprocess.run(["git", "commit", "-q", "-m", "initial"], cwd=root, check=True)
    return root


def _machine(
    sess: object, tmp_path: Path, provider: object, runner: object, wt: Path
) -> TicketMachine:
    return TicketMachine(
        sess,  # type: ignore[arg-type]
        settings=load_settings(),
        provider=provider,  # type: ignore[arg-type]
        blobs=BlobStore(tmp_path),
        worktree=wt,
        runner=runner,
    )


class TestDispatch:
    def test_stage_for_state_is_exhaustive(self) -> None:
        expected = {
            TicketState.INTAKE: "architect",
            TicketState.SPEC_DRAFTING: "architect",
            TicketState.SPEC_REVIEW: None,
            TicketState.SPEC_APPROVED: "qa_pre",
            TicketState.TEST_AUTHORING: None,
            TicketState.TESTS_SEALED: "builder",
            TicketState.BUILDING: None,
            TicketState.CHECKING: None,
            TicketState.REVIEWING: None,
            TicketState.HUMAN_REVIEW: None,
            TicketState.MERGING: None,
            TicketState.MERGED: None,
            TicketState.BLOCKED_HUMAN: None,
            TicketState.BLOCKED_TAMPER: None,
            TicketState.REJECTED: None,
            TicketState.REVERTED: None,
        }
        assert set(expected) == set(TicketState)
        assert {state: stage_for(state) for state in TicketState} == expected
        assert STAGE_FOR_STATE == {
            TicketState.INTAKE: "architect",
            TicketState.SPEC_DRAFTING: "architect",
            TicketState.SPEC_APPROVED: "qa_pre",
            TicketState.TESTS_SEALED: "builder",
        }

    async def test_no_step_from_a_human_owned_state(
        self, db: Database, ticket: str, tmp_path: Path, worktree: Path
    ) -> None:
        async with db.session() as sess:
            service = TicketService(sess)
            await service.transition(ticket, TicketState.SPEC_DRAFTING, actor=Role.ARCHITECT.value)
            await service.transition(ticket, TicketState.SPEC_REVIEW, actor=Role.ARCHITECT.value)
            await sess.commit()

        async with db.session() as sess:
            machine = _machine(sess, tmp_path, StageProvider([SPEC_JSON]), StageRunner(), worktree)
            with pytest.raises(MachineError):
                await machine.step(ticket)
            assert await machine.advance(ticket) is None


class TestAdvance:
    async def test_advance_runs_architect_and_stops_at_spec_review(
        self, db: Database, ticket: str, tmp_path: Path, worktree: Path
    ) -> None:
        provider = StageProvider([SPEC_JSON, BATCH_JSON, PATCH_JSON])
        async with db.session() as sess:
            machine = _machine(sess, tmp_path, provider, StageRunner(), worktree)
            outcome = await machine.advance(ticket)
            await sess.commit()
            assert outcome is not None
            assert outcome.stage == "architect"
            assert outcome.state_before is TicketState.INTAKE
            assert outcome.state_after is TicketState.SPEC_REVIEW
            assert await machine.state(ticket) is TicketState.SPEC_REVIEW

            spec = await machine.latest_spec(ticket)
            assert isinstance(spec, SpecContract)
            assert spec.goal.startswith("Fix add()")

    async def test_approve_then_advance_runs_qa_and_builder_to_checking(
        self, db: Database, ticket: str, tmp_path: Path, worktree: Path
    ) -> None:
        provider = StageProvider([SPEC_JSON, BATCH_JSON, PATCH_JSON])
        runner = StageRunner()
        async with db.session() as sess:
            machine = _machine(sess, tmp_path, provider, runner, worktree)
            await machine.advance(ticket)
            await TicketService(sess).transition(
                ticket, TicketState.SPEC_APPROVED, actor=Role.HUMAN.value
            )
            await sess.commit()

        async with db.session() as sess:
            machine = _machine(sess, tmp_path, provider, runner, worktree)
            first = await machine.step(ticket)
            assert first.stage == "qa_pre"
            assert first.state_after is TicketState.TESTS_SEALED
            await sess.commit()

        async with db.session() as sess:
            machine = _machine(sess, tmp_path, provider, runner, worktree)
            second = await machine.advance(ticket)
            assert second is not None
            assert second.stage == "builder"
            assert second.state_after is TicketState.CHECKING
            await sess.commit()

            assert "return a + b" in (worktree / "src" / "app.py").read_text()

    async def test_every_move_is_audited(
        self, db: Database, ticket: str, tmp_path: Path, worktree: Path
    ) -> None:
        provider = StageProvider([SPEC_JSON])
        async with db.session() as sess:
            machine = _machine(sess, tmp_path, provider, StageRunner(), worktree)
            await machine.advance(ticket)
            await sess.commit()
        async with db.session() as sess:
            events = [row.event for row in (await sess.execute(select(AuditLog))).scalars().all()]
            assert "INTAKE->SPEC_DRAFTING" in events
            assert "SPEC_DRAFTING->SPEC_REVIEW" in events
