"""Fixed-argv subprocess execution.

The studio shells out to tooling (`ruff`, `mypy`, `pytest`, `bandit`, `gitleaks`,
`pyright`) whose argv it builds itself. That is deliberately *not* a shell: no
``shell=True``, no interpolation of repository content into a command string, and no
caller-supplied executable. A linter cannot see that distinction -- ``S603`` flags any
``subprocess`` call -- so the reasoning lives here once, in a function whose docstring
is the security argument, instead of being re-argued at every call site.

What this wrapper guarantees, and what callers therefore do not have to:

* ``argv`` is executed without a shell, so shell metacharacters in an argument are
  passed through literally rather than interpreted.
* ``argv[0]`` must be a bare program name, not a path or a command string. Callers
  pick a tool by name; a path would let whoever controls the config choose the binary.
* ``cwd`` is always explicit, so a tool never inherits the orchestrator's directory.
* A missing binary and a timeout come back as data, not exceptions. A gate that
  crashes because `bandit` is not installed reports "not installed", which is a
  result a reviewer can act on; a traceback is not.
"""

from __future__ import annotations

import subprocess
from dataclasses import dataclass
from pathlib import Path

__all__ = ["FixedArgvResult", "run_fixed_argv"]


@dataclass(frozen=True, slots=True)
class FixedArgvResult:
    """Outcome of one fixed-argv run, including the failures that are not exceptions."""

    exit_code: int
    stdout: str
    stderr: str
    timed_out: bool = False
    missing_binary: bool = False

    @property
    def combined_output(self) -> str:
        """stdout then stderr, the order a reader expects in a gate log."""
        return (self.stdout or "") + (self.stderr or "")

    @property
    def ok(self) -> bool:
        return self.exit_code == 0 and not self.timed_out and not self.missing_binary


def run_fixed_argv(
    argv: list[str],
    *,
    cwd: str | Path,
    timeout: float = 120.0,
) -> FixedArgvResult:
    """Run ``argv`` with no shell, in ``cwd``, and return its outcome.

    Raises ``ValueError`` for an empty argv or a non-command ``argv[0]``: both mean the
    caller built the command wrong, and silently running something else is worse than
    failing.
    """
    if not argv:
        raise ValueError("argv must not be empty")
    program = argv[0]
    if not program or "/" in program or "\\" in program or " " in program:
        raise ValueError(
            f"argv[0] must be a bare program name, got {program!r}; "
            "callers select a tool by name so config cannot choose the binary"
        )
    try:
        # noqa: S603 -- fixed argv built by this codebase, never a shell string; the
        # validation above is what makes that true, and it is why this is the only
        # place allowed to call subprocess.
        proc = subprocess.run(  # noqa: S603
            argv,
            cwd=str(cwd),
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
    except subprocess.TimeoutExpired:
        return FixedArgvResult(exit_code=-1, stdout="", stderr="", timed_out=True)
    except FileNotFoundError as exc:
        return FixedArgvResult(exit_code=-1, stdout="", stderr=str(exc), missing_binary=True)
    return FixedArgvResult(
        exit_code=proc.returncode,
        stdout=proc.stdout or "",
        stderr=proc.stderr or "",
    )
