"""LSP Diagnostics Bridge — scoped type-checker runner with structured JSON output.

Runs mypy or pyright inside a worktree and parses the output into structured
{file, line, col, code, message} slices so the Builder sees pinpoint errors
instead of raw log dumps.
"""

from __future__ import annotations

import json
import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from studio_core.errors import StudioError


class LspError(StudioError):
    code = "studio.lsp"


@dataclass(frozen=True, slots=True)
class Diagnostic:
    """A single pinpointed diagnostic."""

    file: str
    line: int
    col: int
    code: str
    message: str
    severity: str = "error"


@dataclass(frozen=True, slots=True)
class DiagnosticsResult:
    """Structured diagnostics from a type-checker run."""

    tool: str
    diagnostics: list[Diagnostic] = field(default_factory=list)
    raw_output: str = ""
    exit_code: int = 0
    timed_out: bool = False

    @property
    def ok(self) -> bool:
        return len(self.diagnostics) == 0 and self.exit_code == 0

    def to_json(self) -> str:
        return json.dumps(
            {
                "tool": self.tool,
                "ok": self.ok,
                "diagnostics": [
                    {
                        "file": d.file,
                        "line": d.line,
                        "col": d.col,
                        "code": d.code,
                        "message": d.message,
                        "severity": d.severity,
                    }
                    for d in self.diagnostics
                ],
            },
            indent=2,
        )


def _run_mypy(cwd: Path, files: list[str] | None, timeout: float) -> DiagnosticsResult:
    """Run mypy and parse its output into structured diagnostics."""
    argv = ["mypy", "--no-error-summary", "--show-column-numbers"]
    if files:
        argv.extend(files)
    else:
        argv.append(".")
    try:
        proc = subprocess.run(
            argv,
            cwd=str(cwd),
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
    except subprocess.TimeoutExpired:
        return DiagnosticsResult(tool="mypy", timed_out=True, exit_code=-1)

    diagnostics: list[Diagnostic] = []
    for line in (proc.stdout + proc.stderr).splitlines():
        parts = line.split(":", 3)
        if len(parts) < 3:
            continue
        file_part = parts[0].strip()
        if not file_part or file_part.startswith(" "):
            continue
        try:
            line_no = int(parts[1].strip())
        except ValueError:
            continue
        col = 0
        msg_part = parts[2].strip() if len(parts) >= 3 else ""
        if msg_part and msg_part[0].isdigit():
            try:
                col = int(msg_part)
            except ValueError:
                col = 0
            rest = parts[3] if len(parts) >= 4 else ""
        else:
            rest = (parts[2] + (":" + parts[3] if len(parts) >= 4 else "")).strip()
        severity = "error"
        code = ""
        message = rest
        if ":" in rest:
            sev_candidate, _, rest2 = rest.partition(":")
            sev_candidate = sev_candidate.strip().lower()
            if sev_candidate in ("error", "warning", "note"):
                severity = sev_candidate
                message = rest2.strip()
        if message.endswith("]") and "[" in message:
            idx = message.rfind("[")
            code = message[idx + 1 : -1].strip()
            message = message[:idx].strip()
        diagnostics.append(
            Diagnostic(
                file=file_part,
                line=line_no,
                col=col,
                code=code,
                message=message,
                severity=severity,
            )
        )

    return DiagnosticsResult(
        tool="mypy",
        diagnostics=diagnostics,
        raw_output=proc.stdout + proc.stderr,
        exit_code=proc.returncode,
    )


def _run_pyright(cwd: Path, files: list[str] | None, timeout: float) -> DiagnosticsResult:
    """Run pyright and parse its JSON output."""
    argv = ["pyright", "--outputjson"]
    if files:
        argv.extend(files)
    else:
        argv.append(".")
    try:
        proc = subprocess.run(
            argv,
            cwd=str(cwd),
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
    except (subprocess.TimeoutExpired, FileNotFoundError):
        return DiagnosticsResult(tool="pyright", timed_out=True, exit_code=-1)

    diagnostics: list[Diagnostic] = []
    try:
        data = json.loads(proc.stdout)
    except json.JSONDecodeError:
        return DiagnosticsResult(
            tool="pyright",
            diagnostics=[],
            raw_output=proc.stdout + proc.stderr,
            exit_code=proc.returncode,
        )

    for d in data.get("generalDiagnostics", []):
        rng = d.get("range", {}).get("start", {})
        diagnostics.append(
            Diagnostic(
                file=d.get("file", ""),
                line=rng.get("line", 0) + 1,
                col=rng.get("character", 0) + 1,
                code=d.get("rule", ""),
                message=d.get("message", ""),
                severity=d.get("severity", "error"),
            )
        )

    return DiagnosticsResult(
        tool="pyright",
        diagnostics=diagnostics,
        raw_output=proc.stdout + proc.stderr,
        exit_code=proc.returncode,
    )


def run_diagnostics(
    cwd: Path,
    *,
    tool: str = "mypy",
    files: list[str] | None = None,
    timeout: float = 120.0,
) -> DiagnosticsResult:
    """Run a type-checker and return structured diagnostics.

    ``tool`` is ``"mypy"`` or ``"pyright"``.  ``files`` limits the scope;
    ``None`` checks the whole tree.
    """
    cwd = Path(cwd).resolve()
    if tool == "pyright":
        return _run_pyright(cwd, files, timeout)
    return _run_mypy(cwd, files, timeout)


def inject_type_error_fixture(tmp_path: Path) -> Path:
    """Create a small fixture with an intentional type error for testing."""
    src = tmp_path / "broken.py"
    src.write_text("def foo(x: int) -> str:\n    return x + 1\n")
    return src


__all__ = [
    "Diagnostic",
    "DiagnosticsResult",
    "LspError",
    "inject_type_error_fixture",
    "run_diagnostics",
]
PY