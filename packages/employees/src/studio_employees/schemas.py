"""Strict output schemas for the five employees (D-2.1).

Every model is ``extra="forbid"``. A model that invents a field is reporting something
nobody asked for, and silently dropping it hides either a prompt bug or a
hallucination; refusing it turns the mistake into a retry the Builder can act on.

The validators are the machine half of the review contract. Each one rejects a shape
that would otherwise reach a human reviewer as prose and cost them the review:

* a spec that hands the Builder write access to the sealed tests,
* a builder patch that edits a sealed test (DS-02),
* a blueprint test batch that never had to fail before the fix (D-2.3 tautology guard),
* a ``REQUEST_CHANGES`` verdict with nothing blocking in it,
* a PR packet whose check table carries no real exit codes (D-2.7).

Rules that need the live configuration -- lane resolution, appetite ceilings, the
DS-03 cross-family tripwire -- stay out of here and live with the employee that owns
them, because a schema that consults ``Settings`` cannot be validated from a fixture.
"""

from __future__ import annotations

from enum import StrEnum
from pathlib import PurePosixPath
from typing import Final

from pydantic import BaseModel, ConfigDict, Field, computed_field, field_validator, model_validator
from studio_core.enums import CheckStatus, EscalationKind, Lane, RiskTier

# DS-02: the only paths a QA employee may write, and the paths nobody else may touch.
SEALED_PREFIXES: Final[tuple[str, ...]] = ("tests/acceptance/", "tests/golden/")
# Policy/config paths that must never be writable by an employee, matching the shipped
# sealed_globs and the patcher defaults.
SEALED_POLICY_PREFIXES: Final[tuple[str, ...]] = (
    "tests/sealed/",
    "tests/tamper_redteam/",
    ".github/",
    "sandboxes/",
    ".git/",
)
SEALED_POLICY_FILES: Final[tuple[str, ...]] = (
    "AGENTS.md",
    "pyproject.toml",
    "studio.config.yaml",
    "CODEOWNERS",
)


class Strict(BaseModel):
    """Base for every employee output: no unknown keys, no post-construction edits."""

    model_config = ConfigDict(extra="forbid", frozen=True)


def _as_repo_path(value: str) -> str:
    """Normalise a repo-relative path, rejecting anything that escapes the worktree."""
    raw = value.strip().replace("\\", "/")
    if not raw:
        raise ValueError("path must not be empty")
    path = PurePosixPath(raw)
    if path.is_absolute():
        raise ValueError(f"path must be repo-relative, not absolute: {value!r}")
    if any(part == ".." for part in path.parts):
        raise ValueError(f"path must not escape the worktree: {value!r}")
    return path.as_posix()


def is_sealed(path: str) -> bool:
    """True when ``path`` sits in the sealed test tree (DS-02)."""
    normal = path.replace("\\", "/")
    return any(
        normal.startswith(prefix) or normal == prefix.rstrip("/") for prefix in SEALED_PREFIXES
    )


def is_protected(path: str) -> bool:
    """True for sealed tests and protected policy/config paths."""
    normal = path.replace("\\", "/")
    return (
        is_sealed(normal)
        or any(normal.startswith(prefix) for prefix in SEALED_POLICY_PREFIXES)
        or normal in SEALED_POLICY_FILES
        or normal.endswith("/AGENTS.md")
    )


def _reject_sealed(path: str) -> str:
    if is_protected(path):
        raise ValueError(f"sealed path is not writable by this employee (DS-02): {path!r}")
    return path


# --- Architect --------------------------------------------------------------- #


class Requirement(Strict):
    """One numbered behaviour, with the observation that proves it."""

    id: str = Field(min_length=1, max_length=32)
    text: str = Field(min_length=1)
    # A requirement with no observable check is not a requirement, it is a wish.
    observable_check: str = Field(min_length=1)


class SpecContract(Strict):
    """What the Architect hands to QA and the Builder."""

    goal: str = Field(min_length=1)
    requirements: list[Requirement] = Field(min_length=1)
    allowed_paths: list[str] = Field(min_length=1)
    out_of_scope: list[str] = Field(default_factory=list)
    assumptions: list[str] = Field(default_factory=list)
    risk_lane: Lane = Lane.L1
    risk_tier: RiskTier = RiskTier.MEDIUM
    split_required: bool = False
    # Architect's own estimate of changed lines. Above 500 the orchestrator splits the
    # work into an ordered stack rather than letting one diff breach the appetite.
    estimated_loc: int = Field(default=0, ge=0)
    test_plan: list[str] = Field(min_length=1)

    @field_validator("allowed_paths")
    @classmethod
    def _paths_are_bounded(cls, paths: list[str]) -> list[str]:
        normalised = [_reject_sealed(_as_repo_path(p)) for p in paths]
        if len(set(normalised)) != len(normalised):
            raise ValueError("allowed_paths contains duplicates")
        return normalised

    @field_validator("requirements")
    @classmethod
    def _requirement_ids_unique(cls, reqs: list[Requirement]) -> list[Requirement]:
        ids = [r.id for r in reqs]
        if len(set(ids)) != len(ids):
            raise ValueError("requirement ids must be unique")
        return reqs


# --- QA_Pre ------------------------------------------------------------------ #


class TestFile(Strict):
    """One sealed test file the QA author wants written."""

    path: str
    content: str = Field(min_length=1)

    @field_validator("path")
    @classmethod
    def _must_be_sealed(cls, value: str) -> str:
        path = _as_repo_path(value)
        if not is_sealed(path):
            raise ValueError(
                f"QA may only write sealed tests, got {path!r} "
                f"(allowed prefixes: {', '.join(SEALED_PREFIXES)})"
            )
        return path


class SealedTestBatch(Strict):
    """The acceptance tests that must fail before the fix and pass after it."""

    base_commit: str = Field(min_length=7)
    files: list[TestFile] = Field(min_length=1)
    # D-2.3: a test that already passes on the base commit proves nothing. Naming the
    # expected failures up front is what lets the gate reject a tautological batch
    # instead of sealing a green-from-birth suite.
    expected_failures: list[str] = Field(min_length=1)
    notes: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def _paths_unique(self) -> SealedTestBatch:
        paths = [f.path for f in self.files]
        if len(set(paths)) != len(paths):
            raise ValueError("duplicate test file paths in batch")
        return self


# --- Builder ----------------------------------------------------------------- #


class FilePatch(Strict):
    """One unified-diff hunk set for a single file."""

    path: str
    unified_diff: str = Field(min_length=1)

    @field_validator("path")
    @classmethod
    def _not_sealed(cls, value: str) -> str:
        # Structural half of DS-02: the Builder cannot even *propose* an edit here.
        return _reject_sealed(_as_repo_path(value))

    @field_validator("unified_diff")
    @classmethod
    def _looks_like_a_diff(cls, value: str) -> str:
        if not value.startswith("--- "):
            raise ValueError("unified_diff must start with a '--- ' header")
        if "+++ " not in value:
            raise ValueError("unified_diff is missing the '+++ ' header")
        if "@@" not in value:
            raise ValueError("unified_diff has no '@@' hunk header")
        return value


class DiffPatchBatch(Strict):
    """The Builder's whole answer to one ticket."""

    patches: list[FilePatch] = Field(min_length=1)
    summary: str = Field(min_length=1)

    @model_validator(mode="after")
    def _paths_unique(self) -> DiffPatchBatch:
        paths = [p.path for p in self.patches]
        if len(set(paths)) != len(paths):
            raise ValueError("duplicate file paths in patch batch")
        return self

    @computed_field  # type: ignore[prop-decorator]
    @property
    def changed_lines(self) -> int:
        """Added + removed diff lines, for the ``max_diff_lines`` appetite (DS-07)."""
        total = 0
        for patch in self.patches:
            for line in patch.unified_diff.splitlines():
                if line.startswith(("+++", "---")):
                    continue
                if line.startswith(("+", "-")):
                    total += 1
        return total


# --- QA_Post ----------------------------------------------------------------- #


class CoverageDelta(Strict):
    before: float = Field(ge=0, le=100)
    after: float = Field(ge=0, le=100)

    @computed_field  # type: ignore[prop-decorator]
    @property
    def delta(self) -> float:
        return round(self.after - self.before, 2)


class TestOutcome(Strict):
    node_id: str = Field(min_length=1)
    status: CheckStatus
    detail: str = ""


class QAReport(Strict):
    """Post-gate verification: did the sealed tests actually mean what they claim?"""

    ticket_id: str = Field(min_length=1)
    passed: bool
    coverage: CoverageDelta | None = None
    test_results: list[TestOutcome] = Field(default_factory=list)
    screenshot_refs: list[str] = Field(default_factory=list)
    notes: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def _verdict_matches_results(self) -> QAReport:
        failures = [
            t for t in self.test_results if t.status in (CheckStatus.FAIL, CheckStatus.ERROR)
        ]
        if self.passed and failures:
            raise ValueError(
                f"passed=True contradicts {len(failures)} failing test(s): "
                f"{[t.node_id for t in failures]}"
            )
        if not self.passed and not failures:
            raise ValueError("passed=False requires at least one failing or errored test")
        return self


# --- Reviewer ---------------------------------------------------------------- #


class Verdict(StrEnum):
    APPROVE = "APPROVE"
    REQUEST_CHANGES = "REQUEST_CHANGES"


class Finding(Strict):
    file: str
    line: int = Field(ge=1)
    category: str = Field(min_length=1)
    detail: str = Field(min_length=1)
    blocking: bool = True
    owasp: str | None = None

    @field_validator("file")
    @classmethod
    def _normalise(cls, value: str) -> str:
        return _as_repo_path(value)


class SecurityVerdict(Strict):
    """The cross-family review (DS-03)."""

    verdict: Verdict
    summary: str = Field(min_length=1)
    findings: list[Finding] = Field(default_factory=list)
    reviewed_diff_sha: str = Field(min_length=7)

    @model_validator(mode="after")
    def _verdict_matches_findings(self) -> SecurityVerdict:
        blocking = [f for f in self.findings if f.blocking]
        if self.verdict is Verdict.REQUEST_CHANGES and not blocking:
            raise ValueError("REQUEST_CHANGES requires at least one blocking finding")
        if self.verdict is Verdict.APPROVE and blocking:
            raise ValueError(
                f"APPROVE contradicts blocking findings: {[(f.file, f.line) for f in blocking]}"
            )
        return self


# --- Scribe ------------------------------------------------------------------ #


class CheckProof(Strict):
    """One machine-check row, with the exit code it actually returned."""

    name: str = Field(min_length=1)
    status: CheckStatus
    # Required, not optional: a packet whose checks carry no exit code is a claim, and
    # D-2.7 rejects exactly that.
    exit_code: int
    log_sha: str = Field(min_length=7)


class DiffStats(Strict):
    files_changed: int = Field(ge=0)
    insertions: int = Field(ge=0)
    deletions: int = Field(ge=0)

    @computed_field  # type: ignore[prop-decorator]
    @property
    def changed_lines(self) -> int:
        return self.insertions + self.deletions


class SpecChecklistItem(Strict):
    requirement_id: str = Field(min_length=1)
    satisfied: bool
    evidence: str = Field(min_length=1)


class PRPacket(Strict):
    """The merge-ready summary the Scribe builds from real evidence."""

    title: str = Field(min_length=1)
    summary: str = Field(min_length=1)
    spec_checklist: list[SpecChecklistItem] = Field(min_length=1)
    checks: list[CheckProof] = Field(min_length=1)
    diff_stats: DiffStats
    risk_caveats: list[str] = Field(default_factory=list)
    rollback_note: str = Field(min_length=1)

    @model_validator(mode="after")
    def _evidence_is_consistent(self) -> PRPacket:
        if not any(c.status is CheckStatus.PASS for c in self.checks):
            raise ValueError("a packet must cite at least one passing check")
        for check in self.checks:
            if check.status is CheckStatus.PASS and check.exit_code != 0:
                raise ValueError(f"check {check.name!r} claims PASS but exited {check.exit_code}")
            if check.status is CheckStatus.FAIL and check.exit_code == 0:
                raise ValueError(f"check {check.name!r} claims FAIL but exited 0")
        unsatisfied = [i for i in self.spec_checklist if not i.satisfied]
        if unsatisfied:
            raise ValueError(
                "cannot publish a packet with unsatisfied spec items: "
                f"{[i.requirement_id for i in unsatisfied]}"
            )
        return self


# --- Escalation -------------------------------------------------------------- #


class EscalationRequest(Strict):
    """The escape hatch every employee but the Scribe may use."""

    kind: EscalationKind = EscalationKind.SPEC_AMBIGUITY
    question: str = Field(min_length=1)
    options: list[str] = Field(min_length=2, max_length=3)
    recommendation: str = Field(min_length=1)
    recommended_index: int | None = Field(default=None, ge=0)
    context: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def _recommendation_points_at_an_option(self) -> EscalationRequest:
        if self.recommended_index is not None and self.recommended_index >= len(self.options):
            raise ValueError(
                f"recommended_index {self.recommended_index} is outside options "
                f"(0..{len(self.options) - 1})"
            )
        if len(set(self.options)) != len(self.options):
            raise ValueError("escalation options must be distinct")
        return self


# --- role wiring ------------------------------------------------------------- #

SCHEMA_BY_ROLE: Final[dict[str, type[BaseModel]]] = {
    "architect": SpecContract,
    "qa_pre": SealedTestBatch,
    "builder": DiffPatchBatch,
    "qa_post": QAReport,
    "reviewer": SecurityVerdict,
    "scribe": PRPacket,
}

__all__ = [
    "SCHEMA_BY_ROLE",
    "SEALED_PREFIXES",
    "CheckProof",
    "CoverageDelta",
    "DiffPatchBatch",
    "DiffStats",
    "EscalationRequest",
    "FilePatch",
    "Finding",
    "PRPacket",
    "QAReport",
    "Requirement",
    "SealedTestBatch",
    "SecurityVerdict",
    "SpecChecklistItem",
    "SpecContract",
    "Strict",
    "TestFile",
    "TestOutcome",
    "Verdict",
    "is_sealed",
]
