"""Individual gate checks, each with a precise failure contract.

Every check answers one question and answers it the same way every run. Where a tool
can report a partial result (semgrep finding nothing vs. semgrep crashing), the check
distinguishes "clean" from "did not run" -- a crashed scanner that reports PASS is
worse than no scanner at all.
"""

from __future__ import annotations

import json
import re
import shlex
from dataclasses import dataclass, field
from pathlib import Path

from studio_core.enums import CheckKind

from studio_evals.gate import CheckSpec

#: Semgrep rules baked into the sandbox image (see ``sandboxes/dev-exec/Dockerfile``).
#: ``--config=auto`` downloads rulesets from the Semgrep registry on every run, which
#: cannot work in a ``--network none`` sandbox: the check would either hang until its
#: timeout or fail outright, turning the SAST gate into a permanent red or a permanent
#: skip. The registry config is baked at build time instead, so a scan is hermetic.
SEMGREP_OFFLINE_CONFIG = "/opt/semgrep/rules"

#: Total package coordinates for the TS gate. Both are installed in the image, because
#: ``npx`` with no network cannot resolve a package that is not already there.
TS_PACKAGES = ("typescript", "vitest")

#: Paths no check should ever scan: vendored code and build output are not the
#: ticket's responsibility, and scanning them buries real findings in noise.
IGNORED_PATHS: tuple[str, ...] = (
    ".git",
    ".venv",
    "node_modules",
    "dist",
    "build",
    "__pycache__",
    ".mypy_cache",
    ".ruff_cache",
    ".pytest_cache",
)


def _excludes_flag() -> str:
    return ",".join(f"./{p}" for p in IGNORED_PATHS)


def _semgrep_command(*extra: str) -> str:
    """A hermetic semgrep invocation.

    ``--metrics=off`` matters as much as the local config: with metrics on, semgrep
    still attempts a registry handshake and emits a warning-that-becomes-an-error in
    some versions, so the flag is part of "this scan needs no network" rather than a
    nicety.
    """
    parts = [
        "semgrep",
        "scan",
        f"--config={SEMGREP_OFFLINE_CONFIG}",
        "--error",
        "--quiet",
        "--metrics=off",
        "--disable-version-check",
        *extra,
        ".",
    ]
    return " ".join(parts)


@dataclass(slots=True)
class CheckSet:
    """A named bundle of check specs for one kind of repository."""

    name: str
    specs: list[CheckSpec] = field(default_factory=list)

    def kinds(self) -> list[CheckKind]:
        return [s.kind for s in self.specs]


def python_checkset(
    *,
    unit_path: str = "tests/unit",
    acceptance_path: str = "tests/acceptance",
    timeout_s: float = 300.0,
    run_sast: bool = True,
) -> CheckSet:
    """The standard Python gate.

    Ordered by cost, because the gate stops at the first failure: a leaked credential
    should be found by gitleaks in a second, not after five minutes of tests.
    """
    specs: list[CheckSpec] = [
        CheckSpec(
            kind=CheckKind.SECRETS,
            name="gitleaks",
            command="gitleaks detect --no-git --redact --exit-code 1 --source .",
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
            command="mypy . --ignore-missing-imports --no-error-summary",
            timeout_s=180.0,
        ),
        CheckSpec(
            kind=CheckKind.UNIT,
            name="pytest-unit",
            # Quoted like every other path argument: a repository whose test directory
            # has a space in its name must run the same check, not a broken one.
            command=f"python -m pytest {shlex.quote(unit_path)} -q --no-header",
            timeout_s=timeout_s,
        ),
        CheckSpec(
            kind=CheckKind.ACCEPTANCE,
            name="pytest-acceptance",
            command=f"python -m pytest {shlex.quote(acceptance_path)} -q --no-header",
            timeout_s=timeout_s,
        ),
    ]
    if run_sast:
        specs.append(
            CheckSpec(
                kind=CheckKind.SAST,
                name="semgrep",
                command=_semgrep_command(
                    *[f"--exclude={p}" for p in IGNORED_PATHS],
                ),
                timeout_s=300.0,
            )
        )
        specs.append(
            CheckSpec(
                kind=CheckKind.SAST,
                name="bandit",
                command=f"bandit -q -r . -x {_excludes_flag()}",
                timeout_s=180.0,
            )
        )
    return CheckSet(name="python", specs=specs)


def typescript_checkset(*, timeout_s: float = 300.0, run_sast: bool = True) -> CheckSet:
    """The TypeScript gate. Uses the repo's own scripts so it cannot drift."""
    specs: list[CheckSpec] = [
        CheckSpec(
            kind=CheckKind.SECRETS,
            name="gitleaks",
            command="gitleaks detect --no-git --redact --exit-code 1 --source .",
            timeout_s=120.0,
        ),
        # Fails loudly rather than at `npx` resolution time. Without this, a missing
        # binary surfaces as an npx "could not determine executable" error that reads
        # like a repo problem instead of a missing offline toolchain.
        CheckSpec(
            kind=CheckKind.LINT,
            name="node-toolchain",
            command=(
                "command -v node >/dev/null || { echo 'node missing from sandbox'; exit 1; }; "
                + " ".join(
                    f"npx --no-install {pkg} --version >/dev/null 2>&1 || "
                    f"{{ echo '{pkg} missing from sandbox "
                    f"(npx cannot install offline)'; exit 1; }};"
                    for pkg in TS_PACKAGES
                )
            ).rstrip(";"),
            timeout_s=120.0,
        ),
        CheckSpec(
            kind=CheckKind.LINT,
            name="eslint",
            command="npm run lint --if-present",
            timeout_s=timeout_s,
        ),
        CheckSpec(
            kind=CheckKind.TYPECHECK,
            name="tsc",
            command="npx tsc --noEmit",
            timeout_s=timeout_s,
        ),
        CheckSpec(
            kind=CheckKind.UNIT,
            name="vitest-unit",
            command="npx vitest run --reporter=basic",
            timeout_s=timeout_s,
        ),
        CheckSpec(
            kind=CheckKind.ACCEPTANCE,
            name="vitest-acceptance",
            command="npx vitest run tests/acceptance --reporter=basic",
            timeout_s=timeout_s,
        ),
    ]
    if run_sast:
        specs.append(
            CheckSpec(
                kind=CheckKind.SAST,
                name="semgrep",
                command=_semgrep_command(*[f"--exclude={p}" for p in IGNORED_PATHS]),
                timeout_s=300.0,
            )
        )
    return CheckSet(name="typescript", specs=specs)


# --- output parsing -----------------------------------------------------------

_GITLEAKS_COUNT_RE = re.compile(r"leaks found:\s*(\d+)", re.IGNORECASE)
_SEMGREP_FINDINGS_RE = re.compile(r"(\d+)\s+findings?", re.IGNORECASE)
_BANDIT_ISSUE_RE = re.compile(r"Issue:\s*\[([A-Z]\d+)")


@dataclass(frozen=True, slots=True)
class ScanSummary:
    """A parsed scanner result: how many findings, and of which rules."""

    tool: str
    findings: int
    rules: tuple[str, ...] = ()
    parsed: bool = True


def parse_gitleaks(output: str) -> ScanSummary:
    m = _GITLEAKS_COUNT_RE.search(output)
    if m:
        return ScanSummary(tool="gitleaks", findings=int(m.group(1)))
    # gitleaks exits 0 with "no leaks found" and non-zero when it finds any.
    if "no leaks found" in output.lower():
        return ScanSummary(tool="gitleaks", findings=0)
    return ScanSummary(tool="gitleaks", findings=0, parsed=False)


def parse_semgrep(output: str) -> ScanSummary:
    m = _SEMGREP_FINDINGS_RE.search(output)
    if m:
        return ScanSummary(tool="semgrep", findings=int(m.group(1)))
    if "no findings" in output.lower():
        return ScanSummary(tool="semgrep", findings=0)
    return ScanSummary(tool="semgrep", findings=0, parsed=False)


def parse_bandit(output: str) -> ScanSummary:
    rules = tuple(sorted(set(_BANDIT_ISSUE_RE.findall(output))))
    return ScanSummary(tool="bandit", findings=len(rules), rules=rules)


def parse_bandit_json(payload: str) -> ScanSummary:
    """Parse ``bandit -f json`` when the runner captured structured output."""
    try:
        data = json.loads(payload)
    except json.JSONDecodeError:
        return ScanSummary(tool="bandit", findings=0, parsed=False)
    results = data.get("results", [])
    rules = tuple(sorted({r.get("test_id", "?") for r in results}))
    return ScanSummary(tool="bandit", findings=len(results), rules=rules)


def detect_language(root: Path) -> str:
    """Best-effort guess of which check set applies, without trusting a label."""
    has_ts = (root / "package.json").exists()
    has_py = (root / "pyproject.toml").exists() or (root / "setup.py").exists()
    if has_py and not has_ts:
        return "python"
    if has_ts and not has_py:
        return "typescript"
    if has_py and has_ts:
        return "python"  # the stricter of the two; TS checks can be added later
    return "python"


def checkset_for(root: Path, **kwargs: object) -> CheckSet:
    language = detect_language(root)
    if language == "typescript":
        return typescript_checkset(**kwargs)  # type: ignore[arg-type]
    return python_checkset(**kwargs)  # type: ignore[arg-type]
