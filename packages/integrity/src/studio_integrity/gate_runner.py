"""Machine Gate Sandbox Runner (D-1.10)."""

from __future__ import annotations

import subprocess
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from studio_core.errors import StudioError
from studio_core.hashing import error_hash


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


_CHECKS = [
    ("lint", ["ruff", "check", "."]),
    ("typecheck", ["mypy", "."]),
    ("unit", ["pytest", "-q", "--no-header"]),
    ("sealed_tests", ["pytest", "-q", "tests/acceptance", "tests/golden"]),
    ("tamper_scan", None),
    ("sast", ["bandit", "-r", "."]),
    ("secrets", ["gitleaks", "detect", "--no-git"]),
]


def _run_check(name, cmd, cwd, timeout):
    if cmd is None:
        return GateCheck(name=name, passed=True, output="handled externally")
    start = time.monotonic()
    try:
        proc = subprocess.run(
            cmd, cwd=str(cwd), capture_output=True, text=True,
            timeout=timeout, check=False,
        )
    except (subprocess.TimeoutExpired, FileNotFoundError) as exc:
        return GateCheck(
            name=name, passed=False, output=str(exc),
            duration_ms=(time.monotonic() - start) * 1000,
            error_hash=error_hash(str(exc)),
        )
    output = (proc.stdout or "") + (proc.stderr or "")
    eh = error_hash(output) if proc.returncode != 0 else None
    return GateCheck(
        name=name, passed=proc.returncode == 0, output=output,
        duration_ms=(time.monotonic() - start) * 1000, error_hash=eh,
    )


def run_gate(cwd, *, timeout=300.0, tamper_result=None):
    root = Path(cwd).resolve()
    checks = []
    all_output = []
    overall_passed = True
    final_error_hash = None

    for name, cmd in _CHECKS:
        if name == "tamper_scan":
            if tamper_result is not None:
                passed = getattr(tamper_result, "clean", bool(tamper_result))
                check = GateCheck(name=name, passed=passed,
                                 output="tamper " + ("passed" if passed else "FAILED"))
            else:
                try:
                    from studio_integrity.tamper_detector import scan_directory
                    tr = scan_directory(root)
                    check = GateCheck(name=name, passed=tr.clean,
                                     output=f"tamper findings: {len(tr.findings)}")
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
        checks=checks, passed=overall_passed,
        error_hash=final_error_hash, logs="\n".join(all_output),
    )


__all__ = ["GateCheck", "GateResult", "GateRunnerError", "run_gate"]
