"""The offline pipeline: INTAKE to HUMAN_REVIEW with a scripted provider (D-2.10)."""

from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path

import pytest
from sqlalchemy import select
from studio_core.config import load_settings
from studio_core.enums import TicketState
from studio_core.hashing import blob_sha256
from studio_db import Database, Repository, StageRun, sqlite_memory
from studio_db.blobstore import BlobStore
from studio_evals.gate import default_python_specs
from studio_orchestrator.pipeline import Pipeline
from studio_orchestrator.tickets import TicketService
from studio_routing.provider import Completion

pytestmark = pytest.mark.unit

BASE = "a1b2c3d4e5f60718293a4b5c6d7e8f9012345678"
LOG_SHA = blob_sha256(b"ok")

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


def batch_json(base: str) -> str:
    return json.dumps(
        {
            "base_commit": base,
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


def reviewer_json(sha: str) -> str:
    return json.dumps(
        {
            "verdict": "APPROVE",
            "summary": "The diff implements the spec.",
            "findings": [],
            "reviewed_diff_sha": sha,
        }
    )


def scribe_json() -> str:
    checks = [
        {"name": s.name, "status": "pass", "exit_code": 0, "log_sha": LOG_SHA}
        for s in default_python_specs()
    ]
    checks.append(
        {
            "name": "tamper-scan",
            "status": "pass",
            "exit_code": 0,
            "log_sha": blob_sha256(b"tamper scan clean"),
        }
    )
    return json.dumps(
        {
            "title": "Fix add() to sum its arguments",
            "summary": "add() now returns the sum.",
            "spec_checklist": [
                {"requirement_id": "R1", "satisfied": True, "evidence": "test_add passed"}
            ],
            "checks": checks,
            "diff_stats": {"files_changed": 2, "insertions": 3, "deletions": 1},
            "risk_caveats": ["none"],
            "rollback_note": "revert the commit",
        }
    )


class StageProvider:
    """Answers every stage from the system prompt that names it."""

    async def complete(
        self, *, system: str, user: str, model: object, max_usd: float | None = None
    ) -> Completion:
        if "QA engineer" in system:
            base = re.search(r'"base_commit": "([^"]+)"', system)
            assert base is not None
            text = batch_json(base.group(1))
        elif "You are the Builder" in system:
            text = PATCH_JSON
        elif "independent Reviewer" in system:
            match = re.search(r'"reviewed_diff_sha": "([0-9a-f]{64})"', system)
            assert match is not None
            text = reviewer_json(match.group(1))
        elif "You are the Scribe" in system:
            text = scribe_json()
        else:
            text = SPEC_JSON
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
    """Fails the verbose QA pre-fix run; passes every other command."""

    async def execute(self, command: str, cwd: Path, *, timeout_s: float) -> tuple[int, str, bool]:
        if " -v " in command and "pytest" in command:
            app = cwd / "src" / "app.py"
            if app.exists() and "a + b" in app.read_text():
                return 0, "tests/acceptance/test_app.py::test_add PASSED [100%]\n", False
            return 1, "tests/acceptance/test_app.py::test_add FAILED [100%]\n", False
        return 0, "ok", False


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
        )
        await sess.commit()
        return created.id


class TestPipeline:
    async def test_offline_ticket_reaches_human_review(
        self, db: Database, ticket: str, tmp_path: Path, worktree: Path
    ) -> None:
        async with db.session() as sess:
            pipeline = Pipeline(
                sess,
                settings=load_settings(),
                provider=StageProvider(),
                blobs=BlobStore(tmp_path / "blobs"),
                worktree=worktree,
                runner=StageRunner(),
                auto_approve=True,
            )
            result = await pipeline.run(ticket)
            await sess.commit()
            assert result.state is TicketState.HUMAN_REVIEW
            assert result.packet is not None
            assert result.packet.title.startswith("Fix add")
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

        async with db.session() as sess:
            last = (await sess.execute(select(StageRun))).scalars().all()
            roles = [r.role for r in last]
            assert "architect" in roles
            assert "qa_pre" in roles
            assert "builder" in roles
            assert "reviewer" in roles
            assert "scribe" in roles

            state = await TicketService(sess).get(ticket)
            assert state.status == TicketState.HUMAN_REVIEW.value
