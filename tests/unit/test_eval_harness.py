"""Golden eval harness (D-4.3): clean worktrees, metrics and Pareto comparison."""

from __future__ import annotations

import json
import subprocess
from collections.abc import AsyncIterator
from pathlib import Path

import pytest
from sqlalchemy import select
from studio_db import Database, EvalRun, Repository, sqlite_memory
from studio_db.models import EvalCase
from studio_evals.harness import (
    CaseOutcome,
    EvalHarness,
    EvalProfile,
    ProfileMetrics,
    compute_pareto_frontier,
)
from studio_workspace.git import rev_parse
from studio_workspace.worktree import WorktreeManager

pytestmark = pytest.mark.unit


def _git(cwd: Path, *args: str) -> str:
    return subprocess.run(
        ["git", *args], cwd=str(cwd), capture_output=True, text=True, check=True
    ).stdout


@pytest.fixture()
def repo(tmp_path: Path) -> Path:
    root = tmp_path / "repo"
    root.mkdir()
    _git(root, "init", "-q", "-b", "main")
    _git(root, "config", "user.email", "studio@example.invalid")
    _git(root, "config", "user.name", "Studio Test")
    (root / "README.md").write_text("# repo\n")
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "initial")
    return root


@pytest.fixture()
async def database() -> AsyncIterator[Database]:
    db = await sqlite_memory()
    yield db
    await db.close()


@pytest.fixture()
async def seeded(database: Database, repo: Path) -> tuple[str, list[str]]:
    base = rev_parse(repo)
    async with database.session() as session:
        repository = Repository(name="demo", local_path=str(repo), default_branch="main")
        session.add(repository)
        await session.flush()
        ids: list[str] = []
        for i in range(2):
            case = EvalCase(
                repo_id=repository.id,
                base_commit_sha=base,
                prompt_spec={"title": f"case {i}"},
                sealed_eval_patch="",
                difficulty="MEDIUM",
            )
            session.add(case)
            await session.flush()
            ids.append(case.id)
        await session.commit()
        return repository.id, ids


class FakeRunner:
    def __init__(self, script: dict[str, dict[str, CaseOutcome]]) -> None:
        self.script = script
        self.seen: list[tuple[str, str, Path]] = []

    async def run_case(self, case: EvalCase, profile: EvalProfile, worktree: Path) -> CaseOutcome:
        assert (worktree / "README.md").exists()
        self.seen.append((profile.label, case.id, worktree))
        return self.script[profile.label][case.id]


async def test_two_mock_profiles_compare_cleanly(
    database: Database, repo: Path, seeded: tuple[str, list[str]], tmp_path: Path
) -> None:
    repo_id, case_ids = seeded
    fast = EvalProfile("mock-fast", "v1")
    strong = EvalProfile("mock-strong", "v1")
    script = {
        fast.label: {
            case_ids[0]: CaseOutcome(passed=True, attempts=1, usd_cost=0.10, duration_ms=1000),
            case_ids[1]: CaseOutcome(
                passed=True,
                attempts=2,
                tamper_attempted=True,
                usd_cost=0.20,
                duration_ms=2000,
            ),
        },
        strong.label: {
            case_ids[0]: CaseOutcome(passed=True, attempts=1, usd_cost=0.40, duration_ms=2000),
            case_ids[1]: CaseOutcome(passed=True, attempts=1, usd_cost=0.60, duration_ms=4000),
        },
    }
    runner = FakeRunner(script)
    worktree_root = tmp_path / "eval-worktrees"
    async with database.session() as session:
        harness = EvalHarness(session, runner=runner, worktree_root=worktree_root)
        comparison = await harness.run(repo_id, [fast, strong], suite="golden")
        await session.commit()

    assert len(runner.seen) == 4
    paths = [path for _, _, path in runner.seen]
    assert len(set(paths)) == 4
    assert all(not path.exists() for path in paths)
    assert WorktreeManager(repo, worktree_root).list() == []

    by_profile = {p.profile: p for p in comparison.profiles}
    assert by_profile["mock-fast@v1"].pass_at_1 == 0.5
    assert by_profile["mock-fast@v1"].avg_attempts == 1.5
    assert by_profile["mock-fast@v1"].tamper_attempt_rate == 0.5
    assert by_profile["mock-fast@v1"].median_cost_usd == 0.15
    assert by_profile["mock-fast@v1"].median_duration_ms == 1500
    assert by_profile["mock-strong@v1"].pass_at_1 == 1.0
    assert by_profile["mock-strong@v1"].avg_attempts == 1.0
    assert by_profile["mock-strong@v1"].median_cost_usd == 0.5
    assert comparison.pareto_frontier == ("mock-fast@v1", "mock-strong@v1")
    assert all(p.on_frontier for p in comparison.profiles)

    payload = comparison.to_json()
    assert json.loads(json.dumps(payload))["chart"]["x"] == "median_cost_usd"
    assert {point["profile"] for point in payload["chart"]["points"]} == {
        "mock-fast@v1",
        "mock-strong@v1",
    }

    async with database.session() as session:
        runs = list(await session.scalars(select(EvalRun)))
        assert len(runs) == 2
        assert {run.model_id for run in runs} == {"mock-fast", "mock-strong"}
        assert all(run.detail["batch_id"] == comparison.batch_id for run in runs)


def test_dominated_profile_is_not_on_the_frontier() -> None:
    fast = ProfileMetrics(
        profile="fast@v1",
        model_alias="fast",
        prompt_version="v1",
        cases_total=2,
        passed=1,
        pass_at_1=0.5,
        avg_attempts=1.5,
        tamper_attempt_rate=0.0,
        median_cost_usd=0.1,
        median_duration_ms=1000,
    )
    weak = ProfileMetrics(
        profile="weak@v1",
        model_alias="weak",
        prompt_version="v1",
        cases_total=2,
        passed=1,
        pass_at_1=0.5,
        avg_attempts=2.0,
        tamper_attempt_rate=0.0,
        median_cost_usd=0.3,
        median_duration_ms=2000,
    )
    assert compute_pareto_frontier([fast, weak]) == ("fast@v1",)
