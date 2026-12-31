"""``studio run`` drives a ticket from INTAKE to HUMAN_REVIEW offline, end to end (D-2.10)."""

from __future__ import annotations

import asyncio
import json
import subprocess
import time
from pathlib import Path

import pytest
from sqlalchemy import func, select
from studio_api.cli import app
from studio_core.enums import CheckKind
from studio_db import Database, Repository
from studio_db.blobstore import BlobStore
from studio_db.models import CheckResult, Review, StageRun
from studio_employees.scribe import parse_packet
from studio_evals.checks import CheckSet
from studio_evals.gate import CheckSpec
from studio_orchestrator.tickets import TicketService
from typer.testing import CliRunner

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

ACCEPTANCE_TEST = (
    "import sys\n"
    "from pathlib import Path\n"
    "sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'src'))\n"
    "from app import add\n"
    "\n"
    "def test_add():\n"
    "    assert add(2, 2) == 4\n"
)

BATCH = {
    "base_commit": "{{base_commit}}",
    "files": [{"path": "tests/acceptance/test_app.py", "content": ACCEPTANCE_TEST}],
    "expected_failures": ["tests/acceptance/test_app.py::test_add"],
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

VERDICT = {
    "verdict": "APPROVE",
    "summary": "The diff implements the spec.",
    "findings": [],
    "reviewed_diff_sha": "{{diff_sha}}",
}

PACKET = {
    "title": "Fix add() to sum its arguments",
    "summary": "add() now returns the sum.",
    "spec_checklist": [{"requirement_id": "R1", "satisfied": True, "evidence": "test_add passed"}],
    "checks": "{{gate_checks}}",
    "diff_stats": "{{diff_stats}}",
    "risk_caveats": ["none"],
    "rollback_note": "revert the commit",
}


@pytest.fixture()
def repo(tmp_path: Path) -> Path:
    root = tmp_path / "wt"
    (root / "src").mkdir(parents=True)
    (root / "src" / "app.py").write_text("def add(a, b):\n    return a - b\n")
    subprocess.run(["git", "init", "-q"], cwd=root, check=True)
    subprocess.run(["git", "config", "user.email", "studio@example.invalid"], cwd=root, check=True)
    subprocess.run(["git", "config", "user.name", "Studio Test"], cwd=root, check=True)
    subprocess.run(["git", "add", "."], cwd=root, check=True)
    subprocess.run(["git", "commit", "-q", "-m", "initial"], cwd=root, check=True)
    return root


def _seed(db_url: str, repo_path: Path) -> str:
    async def _go() -> str:
        database = Database(db_url)
        await database.create_all()
        try:
            async with database.session() as sess:
                repository = Repository(
                    name="demo", local_path=str(repo_path), default_branch="main"
                )
                sess.add(repository)
                await sess.flush()
                created = await TicketService(sess).create(
                    repo_id=repository.id,
                    title="Fix add()",
                    body="add() subtracts instead of adding.",
                    max_cost_usd=5.0,
                )
                await sess.commit()
                return created.id
        finally:
            await database.close()

    return asyncio.run(_go())


def test_studio_run_reaches_human_review_offline(
    repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    db_url = f"sqlite+aiosqlite:///{tmp_path / 'studio.db'}"
    monkeypatch.setenv("STUDIO_DB_URL", db_url)
    monkeypatch.setenv("STUDIO_BLOB_DIR", str(tmp_path / "blobs"))
    ticket_id = _seed(db_url, repo)

    # The host has no gitleaks/semgrep/bandit; the machine gate is proven by its own
    # suite (D-1.10/D-1.13), so the CLI e2e gates on the acceptance tests alone.
    monkeypatch.setattr(
        "studio_orchestrator.pipeline.checkset_for",
        lambda _root: CheckSet(
            name="e2e",
            specs=[
                CheckSpec(
                    kind=CheckKind.ACCEPTANCE,
                    name="pytest-acceptance",
                    command="python -m pytest tests/acceptance -q --no-header",
                    timeout_s=120.0,
                )
            ],
        ),
    )

    answers = tmp_path / "answers.json"
    answers.write_text(
        json.dumps(
            {
                "architect": json.dumps(SPEC),
                "qa_pre": json.dumps(BATCH),
                "builder": json.dumps(PATCH),
                "reviewer": json.dumps(VERDICT),
                "scribe": json.dumps(PACKET),
            }
        )
    )

    runner = CliRunner()
    start = time.monotonic()
    result = runner.invoke(
        app,
        [
            "run",
            "--ticket",
            ticket_id,
            "--worktree",
            str(repo),
            "--answers",
            str(answers),
            "--auto-approve",
        ],
    )
    elapsed = time.monotonic() - start

    assert result.exit_code == 0, result.output
    assert "HUMAN_REVIEW" in result.output
    assert "architect" in result.output and "scribe" in result.output
    assert elapsed < 10.0, f"offline pipeline took {elapsed:.1f}s"
    assert "return a + b" in (repo / "src" / "app.py").read_text()

    async def _persisted_evidence() -> tuple[int, bool, bool]:
        database = Database(db_url)
        try:
            async with database.session() as session:
                check_count = await session.scalar(select(func.count()).select_from(CheckResult))
                review = await session.scalar(select(Review))
                scribe = await session.scalar(select(StageRun).where(StageRun.role == "scribe"))
                packet_persisted = False
                if scribe is not None and scribe.response_blob:
                    blobs = BlobStore(tmp_path / "blobs")
                    packet = parse_packet(await blobs.get_text(session, scribe.response_blob))
                    packet_persisted = packet.title == "Fix add() to sum its arguments"
                return int(check_count or 0), review is not None, packet_persisted
        finally:
            await database.close()

    check_count, review_exists, packet_persisted = asyncio.run(_persisted_evidence())
    assert check_count > 0
    assert review_exists
    assert packet_persisted
