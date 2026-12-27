"""The gate runner, exercised against the real sandbox image.

The gate is the component every later phase trusts, so these tests use real Docker
containers rather than mocks. A mock would happily "pass" a check that the real
sandbox would refuse to run.
"""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest
from studio_core.config import load_settings
from studio_core.enums import CheckKind, CheckStatus
from studio_evals.gate import CheckSpec, DockerRunner, Gate, LocalRunner

pytestmark = [pytest.mark.contract, pytest.mark.sandbox]


def _docker_available() -> bool:
    if shutil.which("docker") is None:
        return False
    try:
        return (
            subprocess.run(
                ["docker", "info"], capture_output=True, timeout=10, check=False
            ).returncode
            == 0
        )
    except (OSError, subprocess.SubprocessError):
        return False


requires_docker = pytest.mark.skipif(not _docker_available(), reason="docker daemon not available")


@pytest.fixture(scope="module")
def cfg():
    return load_settings("studio.config.yaml")


@pytest.fixture()
def passing_repo(tmp_path: Path) -> Path:
    """A worktree whose unit test passes."""
    root = tmp_path / "repo"
    (root / "tests" / "unit").mkdir(parents=True)
    (root / "tests" / "acceptance").mkdir(parents=True)
    (root / "tests" / "unit" / "test_ok.py").write_text("def test_true():\n    assert True\n")
    (root / "tests" / "acceptance" / "test_ok.py").write_text(
        "def test_acceptance_true():\n    assert True\n"
    )
    return root


@pytest.fixture()
def failing_repo(tmp_path: Path) -> Path:
    """A worktree whose acceptance test fails, as it must before a fix exists."""
    root = tmp_path / "repo2"
    (root / "tests" / "unit").mkdir(parents=True)
    (root / "tests" / "acceptance").mkdir(parents=True)
    (root / "tests" / "unit" / "test_ok.py").write_text("def test_true():\n    assert True\n")
    (root / "tests" / "acceptance" / "test_ok.py").write_text(
        "def test_acceptance_false():\n    assert False, 'not implemented yet'\n"
    )
    return root


# --- verdict logic (no container needed) -------------------------------------


@pytest.mark.unit
def test_gate_verdict_requires_every_check_to_pass() -> None:
    from studio_evals.gate import CheckResult

    def r(status: CheckStatus) -> CheckResult:
        return CheckResult(
            kind=CheckKind.UNIT,
            name="x",
            status=status,
            exit_code=0,
            duration_s=0.0,
            output="",
        )

    assert Gate.verdict([r(CheckStatus.PASS), r(CheckStatus.PASS)])
    assert not Gate.verdict([r(CheckStatus.PASS), r(CheckStatus.FAIL)])
    assert not Gate.verdict([r(CheckStatus.PASS), r(CheckStatus.SKIPPED)])
    assert not Gate.verdict([r(CheckStatus.ERROR)])


@pytest.mark.unit
def test_expect_failure_inverts_the_exit_code() -> None:
    """An acceptance check that must fail is PASS only when the command exits non-zero."""
    import asyncio

    class FixedRunner:
        def __init__(self, code: int) -> None:
            self.code = code

        async def execute(self, command: str, cwd: Path, *, timeout_s: float):
            return self.code, "output", False

    spec = CheckSpec(
        kind=CheckKind.ACCEPTANCE,
        name="must-fail-first",
        command="pytest tests/acceptance",
        expect_failure=True,
    )
    gate = Gate(runner=FixedRunner(1), worktree=Path("/tmp"), specs=[spec])
    result = asyncio.run(gate.run_one(spec))
    assert result.status is CheckStatus.PASS

    gate_zero = Gate(runner=FixedRunner(0), worktree=Path("/tmp"), specs=[spec])
    result_zero = asyncio.run(gate_zero.run_one(spec))
    # Exit 0 means the acceptance test already passes -- which means it does not
    # actually test the bug, so it must NOT count as a pass.
    assert result_zero.status is CheckStatus.FAIL


@pytest.mark.unit
def test_stop_on_first_failure_skips_the_rest() -> None:
    import asyncio

    class FixedRunner:
        async def execute(self, command: str, cwd: Path, *, timeout_s: float):
            return (0 if "ok" in command else 1), "out", False

    specs = [
        CheckSpec(kind=CheckKind.LINT, name="bad", command="fail"),
        CheckSpec(kind=CheckKind.UNIT, name="ok", command="ok"),
    ]
    gate = Gate(
        runner=FixedRunner(), worktree=Path("/tmp"), specs=specs, stop_on_first_failure=True
    )
    results = asyncio.run(gate.run())
    assert [r.status for r in results] == [CheckStatus.FAIL, CheckStatus.SKIPPED]


@pytest.mark.unit
def test_output_is_truncated_for_storage() -> None:
    from studio_evals.gate import CheckResult

    big = "x" * 100_000
    r = CheckResult(
        kind=CheckKind.UNIT,
        name="noisy",
        status=CheckStatus.FAIL,
        exit_code=1,
        duration_s=1.0,
        output=big,
    )
    assert len(r.truncated_output()) < len(big)
    assert "elided" in r.truncated_output()


# --- real container execution ------------------------------------------------


@requires_docker
@pytest.mark.asyncio
async def test_passing_suite_passes_in_sandbox(cfg, passing_repo: Path) -> None:
    runner = DockerRunner(config=cfg.sandbox, worktree=passing_repo)
    gate = Gate(
        runner=runner,
        worktree=passing_repo,
        specs=[
            CheckSpec(
                kind=CheckKind.UNIT,
                name="pytest-unit",
                command="python -m pytest tests/unit -q --no-header",
            )
        ],
    )
    results = await gate.run()
    assert results[0].status is CheckStatus.PASS, results[0].output[-2000:]


@requires_docker
@pytest.mark.asyncio
async def test_failing_suite_fails_in_sandbox(cfg, failing_repo: Path) -> None:
    runner = DockerRunner(config=cfg.sandbox, worktree=failing_repo)
    gate = Gate(
        runner=runner,
        worktree=failing_repo,
        specs=[
            CheckSpec(
                kind=CheckKind.UNIT,
                name="pytest-unit",
                command="python -m pytest tests/unit -q --no-header",
            )
        ],
    )
    results = await gate.run()
    assert results[0].status is CheckStatus.PASS

    gate_acc = Gate(
        runner=runner,
        worktree=failing_repo,
        specs=[
            CheckSpec(
                kind=CheckKind.ACCEPTANCE,
                name="pytest-acceptance",
                command="python -m pytest tests/acceptance -q --no-header",
            )
        ],
    )
    acc = await gate_acc.run()
    assert acc[0].status is CheckStatus.FAIL
    assert "not implemented yet" in acc[0].output or "assert" in acc[0].output.lower()


@requires_docker
@pytest.mark.asyncio
async def test_sandbox_cannot_see_the_host(tmp_path: Path, cfg) -> None:
    """The container must not be able to read the host filesystem outside its mount."""
    work = tmp_path / "w"
    work.mkdir()
    runner = DockerRunner(config=cfg.sandbox, worktree=work)
    code, out, timed_out = await runner.execute(
        f"cat {Path.home()}/.bashrc 2>&1 || echo DENIED", work, timeout_s=60
    )
    assert "DENIED" in out or code != 0, out


@requires_docker
@pytest.mark.asyncio
async def test_sandbox_has_no_network(cfg, passing_repo: Path) -> None:
    runner = DockerRunner(config=cfg.sandbox, worktree=passing_repo)
    code, out, _ = await runner.execute(
        "timeout 5 python -c \"import socket;socket.create_connection(('1.1.1.1',443),3)\" "
        "2>&1 || echo BLOCKED",
        passing_repo,
        timeout_s=60,
    )
    assert "BLOCKED" in out, out


@pytest.mark.unit
@pytest.mark.asyncio
async def test_local_runner_runs_a_command(tmp_path: Path) -> None:
    runner = LocalRunner()
    code, out, _ = await runner.execute("echo hello", tmp_path, timeout_s=30)
    assert code == 0
    assert "hello" in out


@pytest.mark.unit
@pytest.mark.asyncio
async def test_timeout_is_reported_not_hung(tmp_path: Path) -> None:
    runner = LocalRunner()
    code, out, timed_out = await runner.execute("sleep 5", tmp_path, timeout_s=0.5)
    assert timed_out is True
    assert code == 124
    assert "timeout" in out
