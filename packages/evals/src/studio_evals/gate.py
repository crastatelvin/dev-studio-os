"""The machine gate: the only thing that can move a ticket out of CHECKING.

Every check runs inside the hardened sandbox with the worktree mounted read-write at
``/work`` and no network. The runner is deliberately dumb: it shells out, captures
output, and reports. It never decides whether a failure is "acceptable" -- that
judgement belongs to the state machine and the human gate.
"""

from __future__ import annotations

import asyncio
import shlex
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Protocol

from studio_core.config import SandboxConfig
from studio_core.enums import CheckKind, CheckStatus
from studio_core.hashing import blob_sha256

#: Hard cap on captured output per check. A failing test suite can emit megabytes;
#: storing it all would bloat the database and the prompt that later reads it.
MAX_OUTPUT_BYTES = 32_000


@dataclass(frozen=True, slots=True)
class CheckSpec:
    """One check: what to run and how to interpret its exit code."""

    kind: CheckKind
    name: str
    command: str
    timeout_s: float = 300.0
    #: When True, a non-zero exit is reported as PASS with ``expect_failure`` set.
    #: Used for acceptance tests that must FAIL before the work is done.
    expect_failure: bool = False


@dataclass(slots=True)
class CheckResult:
    """The outcome of one check, ready to persist."""

    kind: CheckKind
    name: str
    status: CheckStatus
    exit_code: int
    duration_s: float
    output: str
    command: str = ""
    output_sha256: str = ""
    timed_out: bool = False

    @property
    def passed(self) -> bool:
        return self.status is CheckStatus.PASS

    def truncated_output(self, limit: int = MAX_OUTPUT_BYTES) -> str:
        if len(self.output) <= limit:
            return self.output
        keep = limit // 2
        return (
            self.output[:keep]
            + f"\n\n... [{len(self.output) - limit} bytes elided] ...\n\n"
            + self.output[-keep:]
        )


def _clamp(text: str, limit: int = MAX_OUTPUT_BYTES) -> str:
    if len(text) <= limit:
        return text
    keep = limit // 2
    return text[:keep] + "\n... [elided] ...\n" + text[-keep:]


class Runner(Protocol):
    """Executes one command in an isolated environment and returns its output."""

    async def execute(self, command: str, cwd: Path, *, timeout_s: float) -> tuple[int, str, bool]:
        """Return ``(exit_code, combined_output, timed_out)``."""
        ...


@dataclass(slots=True)
class DockerRunner:
    """Runs a command inside the sandbox image with the worktree bind-mounted.

    Security-relevant flags are hard-coded, not configurable per ticket:
    ``--network none`` (DS-04), a non-root uid, a read-only root filesystem with an
    explicit writable ``/tmp``, and a dropped capability set. A ticket cannot ask for
    more privilege, because there is no code path that accepts such a request.
    """

    config: SandboxConfig
    worktree: Path
    extra_mounts: tuple[tuple[Path, str], ...] = ()
    container_workdir: str = "/work"

    def _argv(self, command: str) -> list[str]:
        argv = [
            "docker",
            "run",
            "--rm",
            "--network",
            self.config.network,
            "--memory",
            f"{self.config.memory_mb}m",
            "--cpus",
            str(self.config.cpus),
            "--pids-limit",
            str(self.config.pids_limit),
            "--cap-drop",
            "ALL",
            "--security-opt",
            "no-new-privileges",
            "--read-only",
            "--tmpfs",
            # Not a host temp file: this is a docker argument describing an in-memory
            # mount that already carries nosuid+nodev. S108 is a false positive here.
            "/tmp:rw,nosuid,nodev,size=512m",  # noqa: S108
            # The worktree is the only writable host path.
            "-v",
            f"{self.worktree.resolve()}:{self.container_workdir}:rw",
            "-w",
            self.container_workdir,
            "-e",
            "HOME=/tmp",
            "-e",
            "PYTHONDONTWRITEBYTECODE=1",
        ]
        for host, container in self.extra_mounts:
            argv.extend(["-v", f"{host.resolve()}:{container}:ro"])
        if self.config.seccomp_profile:
            # Docker resolves a relative seccomp path against the *daemon's* working
            # directory, not the caller's, so a relative path silently fails to load.
            # Resolve absolutely and fail closed: a requested profile that is missing
            # must stop the run, never quietly downgrade to Docker's default.
            profile = Path(self.config.seccomp_profile).resolve()
            if not profile.exists():
                raise FileNotFoundError(
                    f"configured seccomp profile not found: {profile}; refusing to run "
                    "the gate without the sandbox hardening it was configured for"
                )
            argv.extend(["--security-opt", f"seccomp={profile}"])
        argv.extend([self.config.image, "-lc", command])
        return argv

    async def execute(self, command: str, cwd: Path, *, timeout_s: float) -> tuple[int, str, bool]:
        argv = self._argv(command)
        proc = await asyncio.create_subprocess_exec(
            *argv,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.STDOUT,
        )
        try:
            out, _ = await asyncio.wait_for(proc.communicate(), timeout=timeout_s)
        except TimeoutError:
            proc.kill()
            await proc.wait()
            return 124, f"command exceeded timeout of {timeout_s}s: {command}", True
        return proc.returncode or 0, out.decode("utf-8", errors="replace"), False


@dataclass(slots=True)
class LocalRunner:
    """Runs a command directly on the host.

    Only for tests and for repos with no Docker available; the gate records which
    runner was used so a review can never be fooled into thinking an unsandboxed run
    was an isolated one.
    """

    cwd_root: Path | None = None

    async def execute(self, command: str, cwd: Path, *, timeout_s: float) -> tuple[int, str, bool]:
        proc = await asyncio.create_subprocess_exec(
            "/bin/bash",
            "-lc",
            command,
            cwd=str(cwd),
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.STDOUT,
        )
        try:
            out, _ = await asyncio.wait_for(proc.communicate(), timeout=timeout_s)
        except TimeoutError:
            proc.kill()
            await proc.wait()
            return 124, f"command exceeded timeout of {timeout_s}s: {command}", True
        return proc.returncode or 0, out.decode("utf-8", errors="replace"), False


@dataclass(slots=True)
class Gate:
    """Runs an ordered list of checks and aggregates the verdict."""

    runner: Runner
    worktree: Path
    specs: list[CheckSpec] = field(default_factory=list)
    #: Stop after the first failure. The gate is ordered cheapest-first, so a lint
    #: failure should not pay for a full acceptance run.
    stop_on_first_failure: bool = True

    async def run_one(self, spec: CheckSpec) -> CheckResult:
        started = time.perf_counter()
        try:
            code, output, timed_out = await self.runner.execute(
                spec.command, self.worktree, timeout_s=spec.timeout_s
            )
        except FileNotFoundError as exc:
            duration = time.perf_counter() - started
            return CheckResult(
                kind=spec.kind,
                name=spec.name,
                status=CheckStatus.ERROR,
                exit_code=-1,
                duration_s=duration,
                output=f"runner unavailable: {exc}",
                command=spec.command,
            )
        except OSError as exc:
            duration = time.perf_counter() - started
            return CheckResult(
                kind=spec.kind,
                name=spec.name,
                status=CheckStatus.ERROR,
                exit_code=-1,
                duration_s=duration,
                output=f"runner error: {exc}",
                command=spec.command,
            )
        duration = time.perf_counter() - started
        output = _clamp(output)

        if timed_out:
            status = CheckStatus.ERROR
        elif spec.expect_failure:
            # Acceptance tests are authored to fail before the fix exists.
            status = CheckStatus.PASS if code != 0 else CheckStatus.FAIL
        else:
            status = CheckStatus.PASS if code == 0 else CheckStatus.FAIL

        return CheckResult(
            kind=spec.kind,
            name=spec.name,
            status=status,
            exit_code=code,
            duration_s=duration,
            output=output,
            command=spec.command,
            output_sha256=blob_sha256(output.encode("utf-8")),
            timed_out=timed_out,
        )

    async def run(self) -> list[CheckResult]:
        results: list[CheckResult] = []
        for spec in self.specs:
            result = await self.run_one(spec)
            results.append(result)
            if self.stop_on_first_failure and not result.passed:
                # Mark the remainder as skipped rather than silently omitting them.
                for rest in self.specs[len(results) :]:
                    results.append(
                        CheckResult(
                            kind=rest.kind,
                            name=rest.name,
                            status=CheckStatus.SKIPPED,
                            exit_code=0,
                            duration_s=0.0,
                            output="skipped: an earlier check failed",
                            command=rest.command,
                        )
                    )
                break
        return results

    @staticmethod
    def verdict(results: list[CheckResult]) -> bool:
        """True only when no check failed, errored, or was skipped."""
        return all(r.status is CheckStatus.PASS for r in results)


def default_python_specs(
    *,
    acceptance_path: str = "tests/acceptance",
    unit_path: str = "tests/unit",
    timeout_s: float = 300.0,
) -> list[CheckSpec]:
    """The standard Python gate, cheapest check first.

    Ordering is a cost decision: lint costs about a second, acceptance tests can cost
    minutes, so a broken import should never be discovered by the slowest check.
    """
    return [
        CheckSpec(
            kind=CheckKind.SECRETS,
            name="gitleaks",
            command="gitleaks detect --no-git --redact --source . -v",
            timeout_s=120.0,
        ),
        CheckSpec(
            kind=CheckKind.LINT,
            name="ruff",
            command="ruff check . && ruff format --check .",
            timeout_s=120.0,
        ),
        CheckSpec(
            kind=CheckKind.TYPECHECK,
            name="mypy",
            command="mypy . --ignore-missing-imports",
            timeout_s=180.0,
        ),
        CheckSpec(
            kind=CheckKind.UNIT,
            name="pytest-unit",
            command=f"python -m pytest {shlex.quote(unit_path)} -q --no-header",
            timeout_s=timeout_s,
        ),
        CheckSpec(
            kind=CheckKind.ACCEPTANCE,
            name="pytest-acceptance",
            command=(
                f"python -m pytest {shlex.quote(acceptance_path)} -q --no-header -p no:randomly"
            ),
            timeout_s=timeout_s,
        ),
        CheckSpec(
            kind=CheckKind.SAST,
            name="bandit",
            command="bandit -q -r . -x tests,./.venv",
            timeout_s=180.0,
        ),
    ]
