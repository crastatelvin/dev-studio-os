"""Machine Gate Adapter (D-1.10).

The canonical check definitions live in :mod:`studio_evals.checks` and are executed
through :class:`studio_evals.gate.Gate` inside the configured sandbox runner. This
module exposes the small synchronous-style result shape used by older callers, while
delegating so the gate cannot drift between the orchestrator and the CLI.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from studio_core.errors import StudioError
from studio_core.hashing import error_hash

from studio_integrity.tamper_detector import TamperScanResult, scan_directory


class GateRunnerError(StudioError):
    code = "studio.gate_runner"


@dataclass(frozen=True, slots=True)
class GateCheck:
    name: str
    passed: bool
    output: str = ""
    duration_ms: float = 0.0
    error_hash: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "passed": self.passed,
            "output": self.output[:2000],
            "duration_ms": self.duration_ms,
            "error_hash": self.error_hash,
        }


@dataclass(frozen=True, slots=True)
class GateResult:
    checks: list[GateCheck] = field(default_factory=list)
    passed: bool = False
    error_hash: str | None = None
    logs: str = ""

    @property
    def ok(self) -> bool:
        return self.passed

    def to_dict(self) -> dict[str, Any]:
        return {
            "passed": self.passed,
            "checks": [c.to_dict() for c in self.checks],
            "error_hash": self.error_hash,
        }


async def run_gate(
    cwd: str | Path,
    *,
    runner: Any | None = None,
    settings: Any | None = None,
    timeout: float = 300.0,  # noqa: ASYNC109 - historical keyword name kept for callers
    tamper_result: TamperScanResult | None = None,
) -> GateResult:
    """Run the repository's canonical checkset through the sandbox gate."""
    # Lazy imports keep studio-integrity free of a hard import cycle at package load:
    # studio-evals depends on studio-orchestrator, which depends on this package.
    from studio_core.config import load_settings
    from studio_evals.checks import checkset_for
    from studio_evals.gate import DockerRunner, Gate

    root = await asyncio.to_thread(lambda: Path(cwd).resolve())
    cfg = settings or load_settings()
    active_runner = runner or DockerRunner(config=cfg.sandbox, worktree=root)
    checkset = checkset_for(root, timeout_s=timeout)
    results = await Gate(runner=active_runner, worktree=root, specs=checkset.specs).run()

    tamper = tamper_result or scan_directory(root)
    tamper_passed = tamper.clean
    tamper_output = (
        "tamper: clean"
        if tamper_passed
        else "tamper findings: "
        + "; ".join(f"{f.file}:{f.line} {f.category}" for f in tamper.errors)
    )

    checks = [
        GateCheck(
            name=r.name,
            passed=r.status.value == "pass",
            output=r.output,
            duration_ms=int(r.duration_s * 1000),
            error_hash=None
            if r.status.value == "pass"
            else error_hash(r.output or f"{r.name}: exit {r.exit_code}"),
        )
        for r in results
    ]
    checks.append(
        GateCheck(
            name="tamper_scan",
            passed=tamper_passed,
            output=tamper_output,
            error_hash=None if tamper_passed else error_hash(tamper_output),
        )
    )
    passed = all(c.passed for c in checks)
    logs = "\n".join(f"[{c.name}] {'PASS' if c.passed else 'FAIL'}: {c.output}" for c in checks)
    failure_hash = next((c.error_hash for c in checks if not c.passed and c.error_hash), None)
    return GateResult(checks=checks, passed=passed, error_hash=failure_hash, logs=logs)


__all__ = ["GateCheck", "GateResult", "GateRunnerError", "run_gate"]
