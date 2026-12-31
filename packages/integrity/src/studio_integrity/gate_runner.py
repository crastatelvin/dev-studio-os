"""Machine Gate Sandbox Runner (D-1.10)."""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from studio_core.errors import StudioError
from studio_core.hashing import error_hash
from studio_core.subprocess_runner import run_fixed_argv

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


# ``cmd`` is ``None`` for checks the runner handles in-process rather than by
# spawning a binary (the tamper scan needs the parsed result, not an exit code).
_CHECKS: list[tuple[str, list[str] | None]] = [
    ("lint", ["ruff", "check", "."]),
    ("typecheck", ["mypy", "."]),
    ("unit", ["pytest", "-q", "--no-header"]),
    ("sealed_tests", ["pytest", "-q", "tests/acceptance", "tests/golden"]),
    ("tamper_scan", None),
    ("sast", ["bandit", "-r", "."]),
    ("secrets", ["gitleaks", "detect", "--no-git"]),
]


def _run_check(name: str, cmd: list[str] | None, cwd: Path, timeout: float) -> GateCheck:
    if cmd is None:
        return GateCheck(name=name, passed=True, output="handled externally")
    start = time.monotonic()
    result = run_fixed_argv(cmd, cwd=cwd, timeout=timeout)
    output = result.combined_output
    # A timeout or an absent tool is a gate failure with a real error hash, not a
    # clean "nothing ran" -- otherwise deleting a linter from the image would look
    # exactly like passing it.
    eh = error_hash(output or f"{name}: exit {result.exit_code}") if not result.ok else None
    return GateCheck(
        name=name,
        passed=result.ok,
        output=output,
        duration_ms=(time.monotonic() - start) * 1000,
        error_hash=eh,
    )


def run_gate(
    cwd: str | Path,
    *,
    timeout: float = 300.0,
    tamper_result: TamperScanResult | None = None,
) -> GateResult:
    root = Path(cwd).resolve()
    checks: list[GateCheck] = []
    all_output: list[str] = []
    overall_passed = True
    final_error_hash: str | None = None

    for name, cmd in _CHECKS:
        if name == "tamper_scan":
            if tamper_result is not None:
                passed = getattr(tamper_result, "clean", bool(tamper_result))
                check = GateCheck(
                    name=name, passed=passed, output="tamper " + ("passed" if passed else "FAILED")
                )
            else:
                try:
                    tr = scan_directory(root)
                    check = GateCheck(
                        name=name, passed=tr.clean, output=f"tamper findings: {len(tr.findings)}"
                    )
                except Exception as exc:
                    check = GateCheck(name=name, passed=False, output=str(exc))
            checks.append(check)
            all_output.append(f"[{name}] {'PASS' if check.passed else 'FAIL'}: {check.output}")
            if not check.passed:
                overall_passed = False
                if check.error_hash:
                    final_error_hash = check.error_hash
            continue

        check = _run_check(name, cmd, root, timeout)
        checks.append(check)
        all_output.append(f"[{name}] {'PASS' if check.passed else 'FAIL'}")
        if not check.passed:
            overall_passed = False
            if check.error_hash:
                final_error_hash = check.error_hash
            if name in ("sealed_tests", "unit"):
                break

    return GateResult(
        checks=checks,
        passed=overall_passed,
        error_hash=final_error_hash,
        logs="\n".join(all_output),
    )


__all__ = ["GateCheck", "GateResult", "GateRunnerError", "run_gate"]
