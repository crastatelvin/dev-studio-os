"""The machine gate: the only thing that can move a ticket out of CHECKING.

Every check runs inside the hardened sandbox with the worktree mounted read-write at
``/work`` and no network. The runner is deliberately dumb: it shells out, captures
output, and reports. It never decides whether a failure is "acceptable" -- that
judgement belongs to the state machine and the human gate.
"""

from __future__ import annotations

import asyncio
import base64
import json
import tempfile
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Protocol

from studio_core.config import SandboxConfig
from studio_core.enums import CheckKind, CheckStatus
from studio_core.errors import SandboxError
from studio_core.hashing import blob_sha256
from studio_core.tracing import span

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

    def _argv(self, command: str, *, worktree: Path | None = None) -> list[str]:
        mount = (worktree or self.worktree).resolve()
        argv = ["docker", "run"]
        if self.config.driver == "runsc":
            # Tier 1: Docker delegates syscall handling to gVisor's runsc runtime.
            # The rest of the containment flags remain identical to the Docker tier.
            argv.extend(["--runtime", "runsc"])
        argv.extend(
            [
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
                f"{mount}:{self.container_workdir}:rw",
                "-w",
                self.container_workdir,
                "-e",
                "HOME=/tmp",
                "-e",
                "PYTHONDONTWRITEBYTECODE=1",
            ]
        )
        for sealed_dir in ("tests/acceptance", "tests/golden"):
            sealed = mount / sealed_dir
            if sealed.is_dir():
                argv.extend(
                    [
                        "-v",
                        f"{sealed}:{self.container_workdir}/{sealed_dir}:ro",
                    ]
                )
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
        argv = self._argv(command, worktree=cwd)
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
class FirecrackerRunner:
    """Tier 2: boot or restore a Firecracker microVM with no network interface.

    The VM configuration deliberately omits ``network-interfaces``: DS-04 holds at the
    driver boundary too, not only in the container args. When ``firecracker_snapshot``
    is configured the VM restores that snapshot instead of cold-booting, which is how
    warm dependency caches come back in milliseconds.
    """

    config: SandboxConfig
    worktree: Path
    container_workdir: str = "/work"

    def _vm_config(self, command: str) -> dict[str, Any]:
        kernel = self.config.firecracker_kernel
        rootfs = self.config.firecracker_rootfs
        if not kernel or not rootfs:
            raise SandboxError(
                "firecracker sandbox requires firecracker_kernel and firecracker_rootfs"
            )
        return {
            "boot-source": {
                "kernel_image_path": str(Path(kernel).resolve()),
                "boot_args": (
                    "console=ttyS0 reboot=k panic=1 pci=off init=/usr/bin/studio-exec "
                    "studio.command_encoding=b64 "
                    f"studio.command_b64={base64.b64encode(command.encode()).decode()}"
                ),
            },
            "drives": [
                {
                    "drive_id": "rootfs",
                    "path_on_host": str(Path(rootfs).resolve()),
                    "is_root_device": True,
                    "is_read_only": False,
                },
                {
                    "drive_id": "worktree",
                    "path_on_host": str(self.worktree.resolve()),
                    "is_root_device": False,
                    "is_read_only": False,
                },
            ],
            "machine-config": {
                "vcpu_count": max(1, int(self.config.cpus)),
                "mem_size_mib": self.config.memory_mb,
                "smt": False,
            },
            # No network-interfaces on purpose: a microVM with a NIC is an egress hole.
        }

    def _argv(self, command: str) -> list[str]:
        config_path = Path(tempfile.mkdtemp(prefix="studio-firecracker-")) / "vm-config.json"
        config_path.write_text(json.dumps(self._vm_config(command)), encoding="utf-8")
        argv = [
            self.config.firecracker_binary,
            "--no-api",
            "--config-file",
            str(config_path),
        ]
        if self.config.firecracker_snapshot:
            argv.extend(
                ["--restore-from-snapshot", str(Path(self.config.firecracker_snapshot).resolve())]
            )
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


def make_sandbox_runner(
    config: SandboxConfig,
    worktree: Path,
    *,
    extra_mounts: tuple[tuple[Path, str], ...] = (),
) -> Runner:
    """Build the configured sandbox driver. The caller never chooses a raw argv."""
    if config.driver in ("docker", "runsc"):
        return DockerRunner(config=config, worktree=worktree, extra_mounts=extra_mounts)
    if config.driver == "firecracker":
        return FirecrackerRunner(config=config, worktree=worktree)
    raise SandboxError(f"sandbox driver {config.driver!r} has no runner implementation")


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
        with span(
            "gate_check",
            {"gate.check_count": len(self.specs), "studio.worktree": str(self.worktree)},
        ):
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

    This must not carry its own copy of the check list. It previously did, and the two
    copies had already drifted -- this one quoted its paths and emitted ``-v`` to
    gitleaks, the other did neither -- so a ticket's gate depended on which function
    the caller happened to import. :func:`studio_evals.checks.python_checkset` is the
    definition; this is the list-of-specs view of it, kept because callers want specs.
    """
    from studio_evals.checks import python_checkset

    return python_checkset(
        unit_path=unit_path,
        acceptance_path=acceptance_path,
        timeout_s=timeout_s,
    ).specs
