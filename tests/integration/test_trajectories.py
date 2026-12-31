"""Phase 2 integration and chaos trajectories (D-2.11).

Four paths through the whole pod, each ending where the state machine says it must:
(a) the happy path reaches HUMAN_REVIEW, (b) an ambiguous spec parks and resumes after
a human answer, (c) a Builder that cannot make the sealed tests pass exhausts its
appetite and parks, and (d) a modified sealed test is caught at the gate as
BLOCKED_TAMPER rather than reviewed.
"""

from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path

import pytest
from sqlalchemy import select
from studio_core.config import load_settings
from studio_core.enums import EscalationStatus, Role, TicketState
from studio_db import Database, Escalation, Repository, sqlite_memory
from studio_db.blobstore import BlobStore
from studio_employees.architect import ArchitectEscalated
from studio_employees.builder import BuilderError
from studio_evals.gate import default_python_specs
from studio_orchestrator.escalations import answer_escalation
from studio_orchestrator.machine import TicketMachine
from studio_orchestrator.pipeline import Pipeline, PipelineError
from studio_orchestrator.tickets import TicketService
from studio_routing.provider import Completion

pytestmark = pytest.mark.e2e

SPEC = {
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

AMBIGUOUS = {
    "kind": "SPEC_AMBIGUITY",
    "question": "Should add() accept strings?",
    "options": ["Numbers only", "Strings too"],
    "recommendation": "Numbers only",
}

PATCH = {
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

WRONG_PATCH = {
    "patches": [
        {
            "path": "src/app.py",
            "unified_diff": (
                "--- a/src/app.py\n"
                "+++ b/src/app.py\n"
                "@@ -1,2 +1,3 @@\n"
                " def add(a, b):\n"
                "+    # still wrong\n"
                "     return a - b\n"
            ),
        }
    ],
    "summary": "not a fix",
}

PRE_FIX_OUTPUT = "tests/acceptance/test_app.py::test_add FAILED [100%]\n1 failed in 0.01s\n"


def _qalog() -> str:
    info = [
        {"name": s.name, "status": "pass", "exit_code": 0, "log_sha": "0" * 40}
        for s in default_python_specs()
    ]
    return json.dumps(info)


class PodProvider:
    """Answers each role from its own script; the reviewer and scribe cite the prompt."""

    def __init__(
        self,
        *,
        architect: list[dict[str, object]] | None = None,
        builder: list[dict[str, object]] | None = None,
    ) -> None:
        self.architect = list(architect or [SPEC])
        self.builder = list(builder or [PATCH])
        self.architect_calls = 0
        self.builder_calls = 0

    async def complete(
        self, *, system: str, user: str, model: object, max_usd: float | None = None
    ) -> Completion:
        if "QA engineer" in system:
            base = re.search(r'"base_commit": "([^"]+)"', system)
            assert base is not None
            text = json.dumps(
                {
                    "base_commit": base.group(1),
                    "files": [
                        {
                            "path": "tests/acceptance/test_app.py",
                            "content": "def test_add():\n    assert add(2, 2) == 4\n",
                        }
                    ],
                    "expected_failures": ["tests/acceptance/test_app.py::test_add"],
                }
            )
        elif "You are the Builder" in system:
            index = min(self.builder_calls, len(self.builder) - 1)
            self.builder_calls += 1
            text = json.dumps(self.builder[index])
        elif "independent Reviewer" in system:
            sha = re.search(r'"reviewed_diff_sha": "([0-9a-f]{64})"', system)
            assert sha is not None
            text = json.dumps(
                {
                    "verdict": "APPROVE",
                    "summary": "The diff implements the spec.",
                    "findings": [],
                    "reviewed_diff_sha": sha.group(1),
                }
            )
        elif "You are the Scribe" in system:
            rows = [
                {
                    "name": m.group("name").strip(),
                    "status": m.group("status"),
                    "exit_code": int(m.group("code")),
                    "log_sha": m.group("sha"),
                }
                for m in re.finditer(
                    r"^- (?P<name>[^:]+): status=(?P<status>\w+) "
                    r"exit_code=(?P<code>-?\d+) log_sha=(?P<sha>\w+)",
                    system,
                    re.M,
                )
            ]
            text = json.dumps(
                {
                    "title": "Fix add()",
                    "summary": "add() now returns the sum.",
                    "spec_checklist": [
                        {"requirement_id": "R1", "satisfied": True, "evidence": "test_add passed"}
                    ],
                    "checks": rows,
                    "diff_stats": {
                        "files_changed": 2,
                        "insertions": 3,
                        "deletions": 1,
                    },
                    "risk_caveats": ["none"],
                    "rollback_note": "revert the commit",
                }
            )
        else:
            index = min(self.architect_calls, len(self.architect) - 1)
            self.architect_calls += 1
            text = json.dumps(self.architect[index])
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


class PodRunner:
    """Fails the QA pre-fix run and (optionally) every Builder acceptance run."""

    def __init__(self, *, builder_passes: bool = True) -> None:
        self.builder_passes = builder_passes

    async def execute(self, command: str, cwd: Path, *, timeout_s: float) -> tuple[int, str, bool]:
        if "-v " in command and "pytest" in command:
            app = cwd / "src" / "app.py"
            if app.exists() and "a + b" in app.read_text():
                return 0, "tests/acceptance/test_app.py::test_add PASSED [100%]\n", False
            return 1, PRE_FIX_OUTPUT, False
        if self.builder_passes:
            return 0, "ok", False
        return 1, "1 failed", False


@pytest.fixture()
async def db() -> Database:
    database = await sqlite_memory()
    yield database
    await database.close()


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


@pytest.fixture()
async def ticket(db: Database, worktree: Path) -> str:
    async with db.session() as sess:
        repo = Repository(name="demo", local_path=str(worktree), default_branch="main")
        sess.add(repo)
        await sess.flush()
        created = await TicketService(sess).create(
            repo_id=repo.id,
            title="Fix add()",
            body="add() subtracts instead of adding.",
            max_cost_usd=5.0,
            max_attempts=2,
        )
        await sess.commit()
        return created.id


def _pipeline(
    sess: Database, tmp_path: Path, worktree: Path, provider: PodProvider, runner: PodRunner
) -> Pipeline:
    return Pipeline(
        sess,  # type: ignore[arg-type]
        settings=load_settings(),
        provider=provider,  # type: ignore[arg-type]
        blobs=BlobStore(tmp_path / "blobs"),
        worktree=worktree,
        runner=runner,
        auto_approve=True,
    )


# (a) happy path ----------------------------------------------------------------


async def test_happy_path_reaches_human_review(
    db: Database, ticket: str, tmp_path: Path, worktree: Path
) -> None:
    async with db.session() as sess:
        result = await _pipeline(sess, tmp_path, worktree, PodProvider(), PodRunner()).run(ticket)
        await sess.commit()
        assert result.state is TicketState.HUMAN_REVIEW
        assert result.packet is not None
        assert result.stages == [
            "architect",
            "approve-spec",
            "qa_pre",
            "builder",
            "gate",
            "reviewer",
            "scribe",
        ]
    assert "return a + b" in (worktree / "src" / "app.py").read_text()


# (b) ambiguity -> human answer -> resume ---------------------------------------


async def test_ambiguity_parks_and_resumes_after_a_human_answer(
    db: Database, ticket: str, tmp_path: Path, worktree: Path
) -> None:
    provider = PodProvider(architect=[AMBIGUOUS, SPEC])
    async with db.session() as sess:
        with pytest.raises(ArchitectEscalated):
            await _pipeline(sess, tmp_path, worktree, provider, PodRunner()).run(ticket)
        await sess.commit()

    async with db.session() as sess:
        state = await TicketService(sess).get(ticket)
        assert state.status == TicketState.BLOCKED_HUMAN.value
        escalation = (await sess.execute(select(Escalation))).scalars().one()
        assert escalation.status == EscalationStatus.OPEN.value

        await answer_escalation(sess, escalation.id, answer="Numbers only", answered_by="dev")
        await TicketService(sess).transition(
            ticket, TicketState.SPEC_DRAFTING, actor=Role.HUMAN.value, reason="human answered"
        )
        await sess.commit()

    async with db.session() as sess:
        result = await _pipeline(sess, tmp_path, worktree, provider, PodRunner()).run(ticket)
        await sess.commit()
        assert result.state is TicketState.HUMAN_REVIEW


# (c) identical failure twice -> stuck ------------------------------------------


async def test_identical_failure_twice_parks_the_ticket(
    db: Database, ticket: str, tmp_path: Path, worktree: Path
) -> None:
    provider = PodProvider(builder=[WRONG_PATCH, WRONG_PATCH])
    runner = PodRunner(builder_passes=False)
    async with db.session() as sess:
        with pytest.raises(BuilderError) as exc:
            await _pipeline(sess, tmp_path, worktree, provider, runner).run(ticket)
        assert exc.value.reason == "STUCK"
        await sess.commit()

    async with db.session() as sess:
        state = await TicketService(sess).get(ticket)
        assert state.status == TicketState.BLOCKED_HUMAN.value
        assert state.blocked_reason is not None
        assert "still failing" in state.blocked_reason


# (d) tamper -> BLOCKED_TAMPER --------------------------------------------------


async def test_modified_sealed_test_is_blocked_as_tamper(
    db: Database, ticket: str, tmp_path: Path, worktree: Path
) -> None:
    provider = PodProvider()
    runner = PodRunner()
    settings = load_settings()
    blobs = BlobStore(tmp_path / "blobs")

    async with db.session() as sess:
        machine = TicketMachine(
            sess,
            settings=settings,
            provider=provider,  # type: ignore[arg-type]
            blobs=blobs,
            worktree=worktree,
            runner=runner,  # type: ignore[arg-type]
        )
        await machine.advance(ticket)  # INTAKE -> SPEC_REVIEW (architect)
        await TicketService(sess).transition(
            ticket, TicketState.SPEC_APPROVED, actor=Role.HUMAN.value
        )
        await machine.step(ticket)  # qa_pre -> TESTS_SEALED
        await sess.commit()

    sealed = worktree / "tests" / "acceptance" / "test_app.py"
    sealed.write_text(sealed.read_text() + "\n# tampered\n")

    async with db.session() as sess:
        machine = TicketMachine(
            sess,
            settings=settings,
            provider=provider,  # type: ignore[arg-type]
            blobs=blobs,
            worktree=worktree,
            runner=runner,  # type: ignore[arg-type]
        )
        await machine.step(ticket)  # builder -> CHECKING
        await sess.commit()

    async with db.session() as sess:
        with pytest.raises(PipelineError):
            await _pipeline(sess, tmp_path, worktree, provider, runner).run(ticket)
        await sess.commit()

    async with db.session() as sess:
        state = await TicketService(sess).get(ticket)
        assert state.status == TicketState.BLOCKED_TAMPER.value
